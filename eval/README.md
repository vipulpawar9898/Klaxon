# Triage eval

An eval harness for `core/triage.py` — runs a set of realistic crash
fixtures through the real triage pipeline (`core.triage.run_triage` on top
of `core.ai_router.AIModelRouter`, whichever provider key is configured)
and scores the result. Not a unit test: it makes real network calls to a
real model, costs real tokens, and its output varies run to run.

## What it does

For each fixture in `eval/fixtures.py`:

1. Builds the same prompt `backend/routers/issues.py`'s `explain_issue`
   builds, so the eval scores the prompt actually shipped.
2. Calls `run_triage()` exactly as production does — including its one
   repair-retry attempt on a malformed reply.
3. Scores the returned severity against the fixture's `expected_band`. A
   match is exact-or-adjacent (`medium` scored as `high` still counts): two
   reasonable engineers can disagree by one band, and an eval that only
   accepts its own author's exact label is really testing agreement with
   one person's judgment, not triage quality.
4. Records latency and whether the repair-retry path fired.

It prints a table (`fixture | expected | got | match | confidence |
latency_ms`), a pass-rate/latency summary, whether repair-retry was
exercised, and a comparison of average confidence on the deliberately
sparse/uninformative fixtures vs. the well-formed ones (sparse fixtures
should score *less* confident — if they don't, that's a sign the model or
prompt is overconfident on thin evidence).

Exit code is non-zero if the pass rate is below `--threshold` (default
0.70), so this is usable as a CI gate once it's proven stable enough to
fail a build on.

## Running it

Needs a real provider key — `GEMINI_API_KEY`, `GROQ_API_KEY` or
`MISTRAL_API_KEY` in the environment or `.env`, same as the app.

```bash
python3 -m eval.run                 # every fixture
python3 -m eval.run --limit 5       # just the first 5, for a quick check
python3 -m eval.run --threshold 0.6 # loosen the CI gate
```

## Adding a fixture

Append a `Fixture` to `FIXTURES` in `eval/fixtures.py`:

```python
Fixture(
    name="short_snake_case_name",
    stack_trace="...",       # a real-looking JS/TS trace, not a one-liner
    breadcrumbs=[{"category": "...", "message": "..."}],  # 0-5, realistic order
    expected_band="medium",  # low | medium | high | critical
    sparse=False,            # True if deliberately thin/ambiguous evidence
    notes="why this band",   # read by a human when the fixture fails
)
```

Keep `notes` honest — it's the first thing a reviewer reads when a fixture
starts failing after a prompt change, not documentation for its own sake.

## What's covered by `pytest` instead

`tests/test_eval_harness.py` unit-tests the scoring logic (`band_distance`,
match/pass-rate arithmetic, repair-retry detection) against a `FakeAI`
double — no network call, runs in the normal suite, every time. It's what
proves the harness's *logic* is correct; only running `eval/run.py` itself
proves the *model* is any good.
