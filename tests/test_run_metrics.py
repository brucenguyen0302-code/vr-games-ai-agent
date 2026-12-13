"""Per-run measurements: tokens, model calls, tool calls, latency and why
the run stopped. Read straight from the ADK event stream, so no model call
is needed to test it. Fake events here have the same fields ADK 2.5 sets.
"""

from types import SimpleNamespace

from agents.common.run_metrics import MetricsRecorder, summarize


def _usage(prompt: int, output: int, thoughts: int = 0, cached: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        prompt_token_count=prompt,
        candidates_token_count=output,
        thoughts_token_count=thoughts,
        cached_content_token_count=cached,
        total_token_count=prompt + output + thoughts,
    )


def _event(*parts, usage=None, finish=None, error_code=None, partial=False, author="sales_agent", version=None):
    return SimpleNamespace(
        author=author,
        partial=partial,
        usage_metadata=usage,
        finish_reason=SimpleNamespace(name=finish) if finish else None,
        error_code=error_code,
        model_version=version,
        content=SimpleNamespace(parts=list(parts)) if parts else None,
    )


def _text(t: str):
    return SimpleNamespace(text=t, function_call=None, function_response=None)


def _call(name: str, call_id: str):
    return SimpleNamespace(text=None, function_call=SimpleNamespace(name=name, id=call_id), function_response=None)


def _result(name: str, call_id: str, response: dict):
    return SimpleNamespace(
        text=None, function_call=None, function_response=SimpleNamespace(name=name, id=call_id, response=response)
    )


class FakeClock:
    def __init__(self, *ticks: float) -> None:
        self._ticks = list(ticks)

    def __call__(self) -> float:
        return self._ticks.pop(0)


def _pricing_turn() -> list:
    return [
        _event(_call("get_pricing", "c1"), usage=_usage(1200, 20, thoughts=5), finish="STOP", version="m-1"),
        _event(_result("get_pricing", "c1", {"content": [{"type": "text", "text": '{"pricing": []}'}]})),
        _event(_text("$50 for two."), usage=_usage(1400, 30), finish="STOP", version="m-1"),
    ]


def test_counts_tokens_calls_and_latency_for_one_turn() -> None:
    rec = MetricsRecorder(clock=FakeClock(10.0, 12.5))
    rec.start_turn()
    for e in _pricing_turn():
        rec.observe(e)
    rec.end_turn()

    m = rec.finish()

    assert m.llm_calls == 2
    assert (m.prompt_tokens, m.output_tokens, m.thought_tokens) == (2600, 50, 5)
    assert m.total_tokens == 2655
    assert (m.tool_calls, m.tool_errors) == (1, 0)
    assert m.turn_latencies_s == (2.5,)
    assert m.latency_s == 2.5
    assert m.stop_reason == "STOP"
    assert m.model_versions == ("m-1",)


def test_partial_events_are_not_counted_twice() -> None:
    rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
    rec.start_turn()
    rec.observe(_event(_text("$50"), usage=_usage(100, 5), partial=True))
    rec.observe(_event(_text("$50 for two."), usage=_usage(100, 10), finish="STOP"))
    rec.end_turn()

    m = rec.finish()

    assert m.llm_calls == 1
    assert m.output_tokens == 10


def test_tool_errors_and_transfers_are_counted() -> None:
    rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
    rec.start_turn()
    rec.observe(_event(_call("transfer_to_agent", "t1"), usage=_usage(500, 8), finish="STOP", author="orchestrator"))
    rec.observe(_event(_result("transfer_to_agent", "t1", {"result": None}), author="orchestrator"))
    rec.observe(_event(_call("create_booking", "c1"), usage=_usage(900, 15), finish="STOP"))
    rec.observe(_event(_result("create_booking", "c1", {"error": "too many people"})))
    rec.observe(_event(_text("Sorry, that is over capacity."), usage=_usage(1000, 12), finish="STOP"))
    rec.end_turn()

    m = rec.finish()

    assert (m.tool_calls, m.tool_errors, m.transfers) == (1, 1, 1)


def test_stop_reason_shows_a_cut_off_reply() -> None:
    rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
    rec.start_turn()
    rec.observe(_event(_text("The prices are"), usage=_usage(100, 8192), finish="MAX_TOKENS"))
    rec.end_turn()

    assert rec.finish().stop_reason == "MAX_TOKENS"


def test_stop_reason_shows_a_turn_that_ended_on_a_tool_call() -> None:
    """No final text: the user got nothing back, even with no exception."""
    rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
    rec.start_turn()
    rec.observe(_event(_call("get_pricing", "c1"), usage=_usage(100, 8), finish="STOP"))
    rec.observe(_event(_result("get_pricing", "c1", {"pricing": []})))
    rec.end_turn()

    assert rec.finish().stop_reason == "no_final_text"


def test_stop_reason_shows_an_exception() -> None:
    class ResourceExhausted(Exception):
        pass

    rec = MetricsRecorder(clock=FakeClock(0.0, 3.0))
    rec.start_turn()
    rec.observe(_event(_call("get_pricing", "c1"), usage=_usage(100, 8), finish="STOP"))
    rec.end_turn()

    m = rec.finish(error=ResourceExhausted("429"))

    assert m.stop_reason == "error:ResourceExhausted"
    assert m.latency_s == 3.0


def test_stop_reason_shows_a_model_error_code() -> None:
    rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
    rec.start_turn()
    rec.observe(_event(_text(""), usage=_usage(100, 0), finish="SAFETY", error_code="SAFETY"))
    rec.end_turn()

    assert rec.finish().stop_reason == "SAFETY"


def test_latency_adds_up_over_turns() -> None:
    rec = MetricsRecorder(clock=FakeClock(0.0, 2.0, 5.0, 6.5))
    for _ in range(2):
        rec.start_turn()
        rec.observe(_event(_text("ok"), usage=_usage(10, 2), finish="STOP"))
        rec.end_turn()

    m = rec.finish()

    assert m.turn_latencies_s == (2.0, 1.5)
    assert m.latency_s == 3.5
    assert m.llm_calls == 2


def test_summary_reports_median_and_spread_over_runs() -> None:
    runs = []
    for latency, tokens, passed in [(2.0, 1000, True), (4.0, 3000, True), (3.0, 2000, False)]:
        rec = MetricsRecorder(clock=FakeClock(0.0, latency))
        rec.start_turn()
        rec.observe(_event(_text("ok"), usage=_usage(tokens - 10, 10), finish="STOP"))
        rec.end_turn()
        runs.append({"passed": passed, "metrics": rec.finish().to_dict()})

    s = summarize(runs)

    assert s["runs"] == 3
    assert s["passed"] == 2
    assert s["latency_s"] == {"min": 2.0, "median": 3.0, "max": 4.0}
    assert s["total_tokens"] == {"min": 1000, "median": 2000, "max": 3000}
    assert s["stop_reasons"] == {"STOP": 3}


def test_demo_summary_table_shows_min_median_max() -> None:
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "scripts" / "demo_scenarios.py"
    spec = importlib.util.spec_from_file_location("demo_scenarios_under_test", path)
    demo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = demo  # dataclasses need the module registered
    spec.loader.exec_module(demo)

    def record(latency: float, tokens: int, retried: bool = False) -> dict:
        rec = MetricsRecorder(clock=FakeClock(0.0, latency))
        rec.start_turn()
        rec.observe(_event(_text("ok"), usage=_usage(tokens - 10, 10), finish="STOP"))
        rec.end_turn()
        return {"scenario": "sales_pricing", "passed": True, "retried_after_429": retried,
                "metrics": rec.finish().to_dict()}

    table = demo._render_summary([record(2.0, 1000), record(3.5, 1500, retried=True), record(4.0, 1200)], "now")

    assert "| `sales_pricing` | 3 | 3 | 2 / 3.5 / 4 | 1000 / 1200 / 1500 | 1 / 1 / 1 | 0 / 0 / 0 | STOP x3 |" in table
    assert "1 run(s) hit a temporary model API error (429 or 503)" in table


def _load_demo():
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "scripts" / "demo_scenarios.py"
    spec = importlib.util.spec_from_file_location("demo_scenarios_retry_test", path)
    demo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = demo
    spec.loader.exec_module(demo)
    return demo


def test_demo_retries_a_busy_model_as_well_as_a_rate_limit() -> None:
    """A live run failed on Gemini's 503 UNAVAILABLE ("high demand"). Like a
    429, it says nothing about the agent: retry it once."""
    from google.genai import errors

    demo = _load_demo()
    busy = errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    limited = errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    bad_request = errors.ClientError(400, {"error": {"code": 400, "message": "bad", "status": "INVALID_ARGUMENT"}})

    assert demo._retryable_api_error(busy) == "503 UNAVAILABLE"
    assert demo._retryable_api_error(limited) == "429 RESOURCE_EXHAUSTED"
    assert demo._retryable_api_error(bad_request) is None
    assert demo._retryable_api_error(ValueError("boom")) is None


def test_demo_summary_gives_an_overall_pass_rate() -> None:
    demo = _load_demo()

    def record(key: str, passed: bool) -> dict:
        rec = MetricsRecorder(clock=FakeClock(0.0, 1.0))
        rec.start_turn()
        rec.observe(_event(_text("ok"), usage=_usage(90, 10), finish="STOP"))
        rec.end_turn()
        return {"scenario": key, "passed": passed, "metrics": rec.finish().to_dict()}

    records = [record("a", True), record("a", True), record("b", False), record("b", True)]

    assert "**Overall:** 3 of 4 runs passed (75%) across 2 scenarios." in demo._render_summary(records, "now")
