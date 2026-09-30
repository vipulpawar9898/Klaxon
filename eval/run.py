"""Eval harness for core/triage.py.

Runs every fixture in eval/fixtures.py through the real triage pipeline
(core.triage.run_triage, on top of core.ai_router.AIModelRouter — whichever
provider key is configured in the environment, same as production) and
scores the result. Not a unit test: it makes real network calls to a real
model, costs real tokens, and its output varies run to run the way an LLM
does. Meant to be run by hand when core/triage.py's prompt, schema, or retry
logic changes, and later as a CI gate once it's proven stable enough to fail
a build on.

Usage:
    python3 -m eval.run
    python3 -m eval.run --limit 5      # just the first 5 fixtures, for a quick check
    python3 -m eval.run --threshold 0.6

Exit code is non-zero if the pass rate falls below --threshold (default 0.70).
"""

import argparse
import sys
import time

from dotenv import load_dotenv

# Must run before AIModelRouter is constructed: it reads provider API keys
# via os.getenv() at construction time, same reasoning as backend/deps.py.
load_dotenv()

from core.ai_router import AIModelRouter, AIModelUnavailable  # noqa: E402
from core.triage import Triage, TriageFailed, run_triage  # noqa: E402
from eval.fixtures import FIXTURES, Fixture  # noqa: E402

# Adjacent bands count as a match, not just an exact one: "high" scored as
# "critical" (or the reverse) is a defensible call an engineer could make too,
# and an eval that only accepts the exact label it wrote down is really
# testing agreement with one person's judgment, not triage quality.
BAND_ORDER = ["low", "medium", "high", "critical"]

DEFAULT_THRESHOLD = 0.70


class CallCounter:
    """Wraps an AIModelRouter to count how many times .complete() was called
    for one fixture — 2 means run_triage's repair-retry path fired."""

    def __init__(self, router: AIModelRouter):
        self._router = router
        self.calls = 0

    def complete(self, prompt: str, **kwargs) -> str:
        self.calls += 1
        return self._router.complete(prompt, **kwargs)

    def default_model(self):
        return self._router.default_model()


def build_prompt(fixture: Fixture) -> str:
    """Mirrors backend/routers/issues.py's explain_issue prompt, so the eval
    is scoring the prompt actually shipped, not a hand-tuned stand-in for it.
    """
    crumbs = "\n".join(f"  {c.get('category')}: {c.get('message')}" for c in fixture.breadcrumbs[-10:])
    return (
        f"A production JavaScript error fired repeatedly.\n\n"
        f"Stack trace:\n{fixture.stack_trace}\n\n"
        f"Breadcrumbs leading up to it:\n{crumbs or '  (none)'}\n\n"
        "Give the most likely root cause and the single change most likely to fix "
        "it, each in under 60 words. If the trace is insufficient, say what is "
        "missing in the root cause and lower the confidence."
    )


def band_distance(a: str, b: str) -> int:
    try:
        return abs(BAND_ORDER.index(a) - BAND_ORDER.index(b))
    except ValueError:
        return len(BAND_ORDER)  # an unrecognised label can never match


class Result:
    def __init__(self, fixture: Fixture):
        self.fixture = fixture
        self.verdict: Triage | None = None
        self.error: str | None = None
        self.latency_ms: float = 0.0
        self.retried: bool = False

    @property
    def got_band(self) -> str:
        return self.verdict.severity if self.verdict else "ERROR"

    @property
    def matched(self) -> bool:
        return self.verdict is not None and band_distance(self.fixture.expected_band, self.verdict.severity) <= 1

    @property
    def confidence(self) -> float | None:
        return self.verdict.confidence if self.verdict else None


def run_one(router: AIModelRouter, fixture: Fixture) -> Result:
    result = Result(fixture)
    counter = CallCounter(router)
    prompt = build_prompt(fixture)

    start = time.monotonic()
    try:
        result.verdict = run_triage(counter, prompt)
    except (AIModelUnavailable, TriageFailed) as e:
        result.error = str(e)
    result.latency_ms = (time.monotonic() - start) * 1000
    result.retried = counter.calls > 1
    return result


def print_table(results: list[Result]) -> None:
    headers = ["fixture", "expected", "got", "match", "confidence", "latency_ms"]
    rows = []
    for r in results:
        rows.append(
            [
                r.fixture.name,
                r.fixture.expected_band,
                r.got_band if not r.error else f"ERROR: {r.error[:40]}",
                "yes" if r.matched else "no",
                f"{r.confidence:.2f}" if r.confidence is not None else "-",
                f"{r.latency_ms:.0f}",
            ]
        )

    widths = [max(len(h), *(len(row[i]) for row in rows)) for i, h in enumerate(headers)] if rows else [len(h) for h in headers]

    def fmt_row(cells):
        return "  ".join(cell.ljust(w) for cell, w in zip(cells, widths))

    print(fmt_row(headers))
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print(fmt_row(row))


def print_summary(results: list[Result]) -> float:
    total = len(results)
    errored = [r for r in results if r.error]
    scored = [r for r in results if not r.error]
    matches = sum(1 for r in scored if r.matched)
    pass_rate = matches / total if total else 0.0
    avg_latency = sum(r.latency_ms for r in results) / total if total else 0.0
    retried = [r for r in results if r.retried]

    sparse = [r for r in scored if r.fixture.sparse]
    dense = [r for r in scored if not r.fixture.sparse]
    sparse_conf = sum(r.confidence for r in sparse) / len(sparse) if sparse else None
    dense_conf = sum(r.confidence for r in dense) / len(dense) if dense else None

    print()
    print(f"pass rate: {matches}/{total} ({pass_rate:.0%})  |  avg latency: {avg_latency:.0f}ms  |  errors: {len(errored)}")
    if retried:
        print(f"repair-retry path exercised on {len(retried)} fixture(s): {', '.join(r.fixture.name for r in retried)}")
    else:
        print("repair-retry path not exercised this run (retry only fires when the model's reply is malformed)")
    if sparse_conf is not None and dense_conf is not None:
        flag = "OK" if sparse_conf < dense_conf else "WARN: sparse fixtures scored no less confident than well-formed ones"
        print(f"sparse-fixture avg confidence: {sparse_conf:.2f}  |  well-formed avg confidence: {dense_conf:.2f}  [{flag}]")

    return pass_rate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="only run the first N fixtures")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="minimum pass rate to exit 0")
    args = parser.parse_args()

    router = AIModelRouter()
    if not router.available:
        print("No AI provider configured — set GEMINI_API_KEY, GROQ_API_KEY or MISTRAL_API_KEY.", file=sys.stderr)
        return 2

    model = router.default_model()
    print(f"provider: {model.value if model else '?'}  |  fixtures: {len(FIXTURES)}")
    print()

    fixtures = FIXTURES[: args.limit] if args.limit else FIXTURES
    results = [run_one(router, f) for f in fixtures]

    print_table(results)
    pass_rate = print_summary(results)

    return 0 if pass_rate >= args.threshold else 1


if __name__ == "__main__":
    sys.exit(main())
