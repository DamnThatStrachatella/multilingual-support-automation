"""Offline hybrid retrieval. All texts are synthetic. Optional local dense encoder."""

import json
import math
import re
from collections import Counter
from pathlib import Path

from .domain import RetrievedDoc

STOP = set(
    [
        "how",
        "where",
        "is",
        "my",
        "the",
        "do",
        "i",
        "can",
        "to",
        "a",
        "an",
        "for",
        "of",
        "in",
        "on",
        "please",
        "you",
        "me",
        "want",
        "get",
        "как",
        "где",
        "по",
        "при",
        "мне",
        "мой",
        "я",
        "не",
        "могу",
        "на",
        "в",
        "и",
        "для",
        "у",
        "с",
        "о",
        "из",
        "это",
        "что",
        "хочу",
        "можно",
        "ли",
    ]
)
ALIASES = {
    "move": ["перенес", "перенос", "передвин", "сдвин", "resched", "move", "shift"],
    "booking": ["запис", "брон", "booking", "appointment", "reservation"],
    "cancel": ["отмен", "аннулир", "cancel"],
    "receipt": ["квитанц", "чек", "invoice", "receipt"],
    "refund": ["возврат", "вернуть", "верните", "refund"],
    "rental": ["прокат", "аренд", "rent"],
    "period": ["срок", "заканчива", "окончан", "истек", "end", "expi"],
    "password": ["парол", "password", "passcode"],
    "history": ["истори", "history", "past"],
    "purchase": ["покуп", "заказ", "order", "purchase"],
    "access": ["ограничен", "блокир", "замороз", "restriction", "suspension"],
    "button": ["кноп", "button"],
}


def words(text):
    return [w for w in re.findall(r"[^\W_]+", text.lower().replace("ё", "е")) if w not in STOP]


def concept(word):
    return next(
        (key for key, prefixes in ALIASES.items() if word.startswith(tuple(prefixes))), word
    )


def grams(tokens):
    return Counter(
        t[i : i + 3] for word in tokens for t in ["^" + word + "$"] for i in range(len(t) - 2)
    )


def cosine(a, b):
    norm = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return sum(v * b.get(k, 0) for k, v in a.items()) / norm if norm else 0.0


def language_of(text):
    if re.search("[а-яё]", text, re.I):
        return "ru"
    return "en" if re.search("[a-z]", text, re.I) else None


class Hybrid:
    def __init__(self, path=None, encoder=None):
        self.encoder = encoder
        self.rows = {}
        for line in (
            (Path(path) if path else Path(__file__).with_name("knowledge.jsonl"))
            .read_text(encoding="utf-8-sig")
            .splitlines()
        ):
            item = json.loads(line)
            for lang in ("ru", "en"):
                title, tags, body = item[lang]
                text = f"{title} {tags}"
                tokens = words(text)
                vector = encoder(text) if encoder else grams(tokens)
                key = lang, item["id"]
                if key in self.rows:
                    raise ValueError("duplicate article")
                self.rows[key] = (title, body, tokens, vector)

    def retrieve(self, query, language, top_k):
        lang = language or language_of(query)
        records = {k[1]: v for k, v in self.rows.items() if k[0] == lang}
        q = words(query)
        if not records or not q:
            return [], False
        vec = self.encoder(query) if self.encoder else grams(q)
        concepts = {concept(w) for w in q}
        avg = sum(len(r[2]) for r in records.values()) / len(records)
        candidates = {}
        for expanded in (False, True):

            def transform(tokens, expanded=expanded):
                return [concept(w) for w in tokens] if expanded else tokens

            terms = {key: Counter(transform(row[2])) for key, row in records.items()}
            for key, (title, body, tokens, vector) in records.items():
                score = 0.0
                for word in set(transform(q)):
                    df = sum(word in counts for counts in terms.values())
                    tf = terms[key][word]
                    score += (
                        math.log(1 + (len(records) - df + 0.5) / (df + 0.5))
                        * tf
                        * 2.2
                        / (tf + 1.2 * (0.25 + 0.75 * len(tokens) / avg))
                    )
                match = concepts & {concept(w) for w in tokens}
                sim = max(0.0, cosine(vec, vector))
                if not match and sim < 0.35:
                    continue
                lexical = 1 - math.exp(-score / 2)
                rank = 0.56 * lexical + 0.44 * sim
                if key not in candidates or candidates[key].similarity < rank:
                    candidates[key] = RetrievedDoc(
                        key,
                        body,
                        rank,
                        metadata=dict(
                            title=title,
                            language=lang,
                            matches=sorted(match),
                            bm25=round(score, 4),
                            cosine=round(sim, 4),
                        ),
                    )
            ranked = sorted(candidates.values(), key=lambda d: -d.similarity)
            if expanded or (ranked and ranked[0].similarity >= 0.7):
                return ranked[:top_k], expanded

    def search(self, query, top_k):
        return self.retrieve(query, None, top_k)[0]

    def rerank(self, question, docs):
        for d in docs:
            matches = set(d.metadata["matches"])
            distinctive = matches & (set(ALIASES) - {"purchase", "booking", "button", "period"})
            coverage = len(matches) / max(1, len(set(map(concept, words(question)))))
            d.rerank_score = min(
                0.99, 0.48 * d.similarity + 0.28 * coverage + (0.45 if distinctive else 0.08)
            )
        return sorted(docs, key=lambda d: -d.rerank_score)

    def assess(self, text, docs):
        """Conservative intent rules, not a trained classifier."""
        if not docs:
            return "review"
        if not set(docs[0].metadata["matches"]) & set(ALIASES):
            return "review"
        if re.search(
            r"две записи|дважды|дубликат|списал|не приш|не получил|ошибк|разбан|разблок|размороз|заблок|верните|two bookings|twice|charged|missing|error|unfreeze|unblock|didn.t receive",
            text,
            re.I,
        ):
            return "review"
        if re.search(r"не могу перен|can.t (move|reschedule)", text, re.I) and not re.search(
            "кноп|button", text, re.I
        ):
            return "clarify"
        if len(docs) > 1 and docs[0].rerank_score - docs[1].rerank_score < 0.08:
            return "clarify"
        return "answer"


class Extract:
    extractive = True

    def answer(self, question, contexts, language):
        return contexts[0].content

    def clarify(self, question, language, reason):
        if re.search("перен|move|resched", question, re.I):
            return (
                "Не нашли кнопку или появилась ошибка после выбора времени?"
                if language == "ru"
                else "Is the button missing, or did an error appear after choosing a time?"
            )
        return (
            "Уточните, что вы хотели сделать?"
            if language == "ru"
            else "What were you trying to do?"
        )


def local_encoder(path):
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        str(Path(path).resolve(strict=True)), local_files_only=True, trust_remote_code=False
    )
    return lambda text: dict(enumerate(map(float, model.encode(text, normalize_embeddings=True))))
