"""Disable one guard in a disposable copy and require its regression to fail."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTANTS = (
    (
        "host",
        "if not self.valid_host():",
        "if False:",
        "tests.test_adversarial.AdversarialHTTPTests.test_get_host_header_is_rejected",
    ),
    (
        "origin",
        'if not self.valid_host() or self.headers.get("Origin") != self.server.origin:',
        "if False:",
        "tests.test_adversarial.AdversarialHTTPTests.test_origin_guard_is_not_optional",
    ),
    (
        "token",
        'if not hmac.compare_digest(supplied, self.server.token.encode("ascii")):',
        "if False:",
        "tests.test_adversarial.AdversarialHTTPTests.test_token_guard_is_not_optional",
    ),
)


def run_test(root, test):
    result = subprocess.run(
        [sys.executable, "-E", "-B", "-X", "utf8", "-m", "unittest", test, "-v"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    output = result.stdout + result.stderr
    return result.returncode, output


def main():
    results = []
    with tempfile.TemporaryDirectory(prefix="support-mutants-") as tmp:
        copy = Path(tmp) / "project"
        shutil.copytree(
            ROOT,
            copy,
            ignore=shutil.ignore_patterns(
                ".git", ".venv", "__pycache__", ".security", ".env", ".env.*", "*.db*", "*.sqlite*"
            ),
        )
        target = copy / "support_agent/dashboard.py"
        original = target.read_text(encoding="utf-8")
        for name, old, new, test in MUTANTS:
            control_code, control_output = run_test(copy, test)
            if control_code != 0 or "Ran 1 test" not in control_output:
                raise RuntimeError("baseline must run and pass exactly one regression")
            if original.count(old) != 1:
                raise RuntimeError("mutation anchor missing or ambiguous: " + name)
            target.write_text(original.replace(old, new), encoding="utf-8")
            try:
                code, output = run_test(copy, test)
            finally:
                target.write_text(original, encoding="utf-8")
            # A syntax/import/launch error is not proof the behavioral check caught the mutant.
            killed = (
                code != 0
                and "Ran 1 test" in output
                and "FAIL:" in output
                and "ERROR:" not in output
            )
            results.append({"mutation": name, "detected_by_behavioral_assertion": killed})
    print(
        json.dumps(
            {
                "scope": "three selected authorization guards, not whole-project mutation coverage",
                "results": results,
            }
        )
    )
    return 0 if all(row["detected_by_behavioral_assertion"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
