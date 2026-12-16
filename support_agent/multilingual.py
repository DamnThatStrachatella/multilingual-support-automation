"""One record per article. Russian lexical pivot, multilingual vectors and rank fusion."""

import csv
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .domain import RetrievedDoc
from .hybrid import Extract, cosine, grams

ROOT = Path(__file__).parent


def table(name):
    with (ROOT / name).open(encoding="utf-8-sig") as f:
        return {r.pop("lang"): r for r in csv.DictReader(f, delimiter="\t")}


def norm(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )


def tokens(text):
    return re.findall(
        r"[^\W_]+(?:[-_][^\W_]+)*", norm(text).replace("mot de passe", "mot_de_passe")
    )


LANG = table("locales.tsv")
ANS = table("translations.tsv")
PIVOT = {k: norm(v.split()[0]) for k, v in LANG["ru"].items() if k not in ("trouble", "review")}
GLOSS = {
    lang: {norm(w): PIVOT[k] for k, v in row.items() if k in PIVOT for w in v.split()}
    for lang, row in LANG.items()
}


def typo(a, b):
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        ix = [i for i in range(len(a)) if a[i] != b[i]]
        if len(ix) == 1:
            return True
        return len(ix) == 2 and ix[1] == ix[0] + 1 and a[ix[0]] == b[ix[1]] and b[ix[0]] == a[ix[1]]
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def translate(token, lang):
    glossary = GLOSS[lang]
    if token in glossary:
        return glossary[token]
    if not token.isalpha():
        return token
    for w, pivot in glossary.items():
        if len(w) >= 4 and (
            (token.startswith(w) and (lang == "tr" or len(token) - len(w) <= 2))
            or (lang in ("ru", "lv") and token.startswith(w[:-1]) and len(token) >= len(w) - 1)
        ):
            return pivot
    possible = {v for k, v in glossary.items() if typo(k, token)}
    return possible.pop() if len(possible) == 1 else token


def detect(text):
    if re.search("[а-яё]", text, re.I):
        return "ru"
    scores = Counter()
    for lang, gloss in GLOSS.items():
        for word in tokens(text):
            if word in gloss or word != translate(word, lang):
                scores[lang] += (
                    1 / sum(word in g for g in GLOSS.values()) if word in gloss else 0.45
                )
    if not scores:
        return None
    best = scores.most_common(2)
    if len(best) > 1 and best[0][1] == best[1][1]:
        return None
    return best[0][0]


def weighted(counter, idf):
    return {k: (1 + math.log(v)) * idf.get(k, 1) for k, v in counter.items()}


class Combined:
    def __init__(self, path=None, mode="combined", encoder=None, neural_reranker=None):
        if mode not in ("bm25", "vector", "combined"):
            raise ValueError(mode)
        self.mode, self.encoder, self.neural = mode, encoder, neural_reranker
        self.rows = {}
        for line in (
            (Path(path) if path else ROOT / "knowledge.jsonl")
            .read_text(encoding="utf-8-sig")
            .splitlines()
        ):
            item = json.loads(line)
            key = item["id"]
            if key in self.rows:
                raise ValueError("duplicate id")
            title, tags, body = item["ru"]
            labels = {lang: r[key] for lang, r in ANS.items() if key in r}
            labels.update({lang: item[lang][2] for lang in ("ru", "en") if lang in item})
            lexical = Counter(translate(w, "ru") for w in tokens(title + " " + tags + " " + body))
            lexical.update(translate(w, "en") for w in tokens(" ".join(item.get("en", [])[:2])))
            signatures = []
            for lang, gloss in GLOSS.items():
                # Project the same topic vocabulary into each locale.
                aliases = [w for w, v in gloss.items() if v in lexical]
                signatures.append(grams(aliases + tokens(" ".join(item.get(lang, [])[:2]))))
            self.rows[key] = (lexical, labels, signatures, title + " " + body)
        self.avg = sum(sum(r[0].values()) for r in self.rows.values()) / len(self.rows)
        self.df = Counter(w for row in self.rows.values() for w in row[0])
        df = Counter(k for _, _, sigs, _ in self.rows.values() for sig in sigs for k in sig)
        self.idf = {
            k: math.log((1 + len(self.rows) * len(LANG)) / (1 + v)) + 1 for k, v in df.items()
        }
        self.vec = {
            k: ([encoder(row[3])] if encoder else [weighted(s, self.idf) for s in row[2]])
            for k, row in self.rows.items()
        }

    def detect(self, text):
        return detect(text)

    def retrieve(self, query, language, top_k):
        lang = (language or detect(query) or "").lower().split("-")[0]
        if lang not in LANG:
            return [], False
        raw = tokens(query)
        pivot = {translate(w, lang) for w in raw}
        vec = (
            None
            if self.mode == "bm25"
            else (self.encoder(query) if self.encoder else weighted(grams(raw), self.idf))
        )
        scores = {}
        for key, (counts, labels, _, _) in self.rows.items():
            body = labels.get(lang)
            if not body:
                continue
            length = sum(counts.values())
            bm = (
                0.0
                if self.mode == "vector"
                else sum(
                    math.log(1 + (len(self.rows) - self.df[w] + 0.5) / (self.df[w] + 0.5))
                    * counts[w]
                    * 2.2
                    / (counts[w] + 1.2 * (0.25 + 0.75 * length / self.avg))
                    for w in pivot
                    if w in counts
                )
            )
            sim = 0.0 if vec is None else max(0.0, max(cosine(vec, v) for v in self.vec[key]))
            scores[key] = (bm, sim)
        ranks = Counter()
        for channel in {"bm25": [0], "vector": [1], "combined": [0, 1]}[self.mode]:
            order = sorted(scores, key=lambda k: -scores[k][channel])
            prev = None
            for i, k in enumerate(order, 1):
                score = scores[k][channel]
                if score <= (0 if channel == 0 else 0.19):
                    continue
                if score != prev:
                    rank = i
                ranks[k] += 1 / (12 + rank)
                prev = score
        docs = []
        for k, rrf in ranks.most_common(max(10, top_k)):
            bm, sim = scores[k]
            if self.mode == "bm25":
                sim = 0.0
            if self.mode == "vector":
                bm = 0.0
            strength = max(1 - math.exp(-bm / 1.6), min(1, sim * 1.65))
            rank_bonus = rrf * 13 / (2 if self.mode == "combined" else 1)
            score = min(0.99, 0.88 * strength + 0.12 * rank_bonus)
            docs.append(
                RetrievedDoc(
                    k,
                    self.rows[k][1][lang],
                    score,
                    metadata={
                        "language": lang,
                        "bm25": bm,
                        "vector": sim,
                        "rrf": rrf,
                        "terms": sorted(set(self.rows[k][0]) & pivot & set(PIVOT.values())),
                    },
                )
            )
        return docs[:top_k], pivot != set(raw)

    def search(self, query, top_k):
        return self.retrieve(query, None, top_k)[0]

    def rerank(self, query, docs):
        if self.neural:
            docs = self.neural.rerank(query, docs)
            for d in docs:
                if d.rerank_score is None or not 0 <= d.rerank_score <= 1:
                    raise ValueError("expected calibrated score")
            return sorted(docs, key=lambda d: -d.rerank_score)
        for doc in docs:
            boost = 0.0
            if self.mode != "vector":
                matches = doc.metadata["terms"]
                boost = 0.10 * min(2, max(0, len(matches) - 1))
                if (
                    PIVOT["purchase"] in matches
                    and len(matches) == 1
                    and any(
                        w in norm(query)
                        for w in ("истор", "histor", "past ", "bisher", "gecmis", "vestur", "прошл")
                    )
                ):
                    boost = 0.10 if "истор" in norm(self.rows[doc.id][3]) else -0.12
            # Preserve ranking evidence before the bounded routing score clips.
            # Otherwise two strong but unequal matches both become 0.99 and
            # manufacture ambiguity even when one has more specific terms.
            doc.metadata["ranking_score"] = max(0.0, doc.similarity + boost)
            doc.rerank_score = min(0.99, doc.metadata["ranking_score"])
        return sorted(docs, key=lambda d: -d.metadata["ranking_score"])

    def assess(self, text, docs):
        if not docs:
            return "review"
        if re.search(
            r"never (arrived|received)|did not arrive|not received|duplicate (charge|payment)|duplicad[oa]|no (me )?(llega|ha llegado)|pas recu|non recu|nicht erhalten|nao recebi|gelmedi|nesanemu|не поступ|не верну|не дош",
            norm(text),
        ):
            return "review"
        lang = docs[0].metadata["language"]
        q = norm(text)
        if any(norm(term) in q for locale in LANG.values() for term in locale["review"].split("|")):
            return "review"
        if not docs[0].metadata["terms"] and docs[0].metadata["vector"] < 0.4:
            return "review"
        if any(norm(term) in q for term in LANG[lang]["trouble"].split("|")) and not re.search(
            "кноп|button", q
        ):
            return "clarify"
        if len(docs) > 1:
            scores = [
                d.rerank_score if self.neural else d.metadata.get("ranking_score", d.rerank_score)
                for d in docs[:2]
            ]
            if scores[0] - scores[1] < 0.055:
                return "clarify"
        return "answer"


class LocalAnswer(Extract):
    def clarify(self, question, language, reason):
        if language in ANS:
            return ANS[language]["clarify"]
        return super().clarify(question, language, reason)
