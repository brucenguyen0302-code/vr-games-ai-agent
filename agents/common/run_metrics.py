"""Per-run measurements read from the ADK event stream.

For each run: how many model calls, how many tokens (prompt, output,
thinking, cached), how many tool calls and how many of them failed, how
long each turn took, and why the run stopped.

ADK 2.5 puts `usage_metadata` and `finish_reason` on every event that comes
from a model reply. Tool results and callback rewrites carry neither, so
counting events with `usage_metadata` counts model calls. Streaming
`partial` events are skipped: the final event of the same reply carries
the full count.

The clock is injectable so tests can check latency without sleeping.
"""

from __future__ import annotations

import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Callable, Iterable

from agents.common.claim_verifier import response_failed

TRANSFER_TOOL = "transfer_to_agent"


@dataclass(frozen=True)
class RunMetrics:
    llm_calls: int
    prompt_tokens: int
    output_tokens: int
    thought_tokens: int
    cached_tokens: int
    total_tokens: int
    tool_calls: int
    tool_errors: int
    transfers: int
    turn_latencies_s: tuple[float, ...]
    latency_s: float
    stop_reason: str
    model_versions: tuple[str, ...]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["turn_latencies_s"] = list(self.turn_latencies_s)
        d["model_versions"] = list(self.model_versions)
        return d


def _count(usage: object, field: str) -> int:
    return int(getattr(usage, field, None) or 0)


class MetricsRecorder:
    """Feed it every event of a run with observe(), wrapping each user turn
    in start_turn()/end_turn(), then call finish()."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._turn_started: float | None = None
        self._latencies: list[float] = []
        self._tokens = Counter()
        self._llm_calls = 0
        self._tool_calls = 0
        self._tool_errors = 0
        self._transfers = 0
        self._versions: list[str] = []
        self._last_model_event: object | None = None
        self._turn_text = ""

    def start_turn(self) -> None:
        self._turn_started = self._clock()
        self._turn_text = ""

    def end_turn(self) -> None:
        if self._turn_started is None:
            return
        self._latencies.append(round(self._clock() - self._turn_started, 3))
        self._turn_started = None

    def observe(self, event: object) -> None:
        if getattr(event, "partial", False):
            return
        usage = getattr(event, "usage_metadata", None)
        if usage is not None:
            self._record_model_reply(event, usage)
        content = getattr(event, "content", None)
        for part in (content.parts if content else None) or []:
            self._record_part(part)

    def _record_model_reply(self, event: object, usage: object) -> None:
        self._llm_calls += 1
        self._tokens["prompt"] += _count(usage, "prompt_token_count")
        self._tokens["output"] += _count(usage, "candidates_token_count")
        self._tokens["thought"] += _count(usage, "thoughts_token_count")
        self._tokens["cached"] += _count(usage, "cached_content_token_count")
        self._tokens["total"] += _count(usage, "total_token_count")
        version = getattr(event, "model_version", None)
        if version and version not in self._versions:
            self._versions.append(version)
        self._last_model_event = event

    def _record_part(self, part: object) -> None:
        fc = getattr(part, "function_call", None)
        fr = getattr(part, "function_response", None)
        if fc:
            if fc.name == TRANSFER_TOOL:
                self._transfers += 1
            else:
                self._tool_calls += 1
        elif fr:
            if fr.name != TRANSFER_TOOL and response_failed(fr.response):
                self._tool_errors += 1
        elif getattr(part, "text", None) and not getattr(part, "thought", False):
            self._turn_text = part.text

    def _stop_reason(self, error: BaseException | None) -> str:
        if error is not None:
            return f"error:{type(error).__name__}"
        last = self._last_model_event
        if last is not None:
            code = getattr(last, "error_code", None)
            finish = getattr(last, "finish_reason", None)
            reason = code or getattr(finish, "name", None) or (str(finish) if finish else None)
            if reason and reason != "STOP":
                return str(reason)
        if not self._turn_text.strip():
            return "no_final_text"
        return "STOP"

    def finish(self, error: BaseException | None = None) -> RunMetrics:
        self.end_turn()
        return RunMetrics(
            llm_calls=self._llm_calls,
            prompt_tokens=self._tokens["prompt"],
            output_tokens=self._tokens["output"],
            thought_tokens=self._tokens["thought"],
            cached_tokens=self._tokens["cached"],
            total_tokens=self._tokens["total"],
            tool_calls=self._tool_calls,
            tool_errors=self._tool_errors,
            transfers=self._transfers,
            turn_latencies_s=tuple(self._latencies),
            latency_s=round(sum(self._latencies), 3),
            stop_reason=self._stop_reason(error),
            model_versions=tuple(self._versions),
        )


_SPREAD_FIELDS = ("latency_s", "total_tokens", "prompt_tokens", "output_tokens", "llm_calls", "tool_calls")


def _spread(values: list[float]) -> dict:
    return {"min": min(values), "median": statistics.median(values), "max": max(values)}


def summarize(runs: Iterable[dict]) -> dict:
    """Roll up runs of one scenario. Each run is {"passed": bool, "metrics":
    RunMetrics.to_dict()}. Gives min / median / max, not a mean: with a
    handful of runs one slow retry would drag a mean far off."""
    runs = list(runs)
    if not runs:
        return {"runs": 0}
    summary: dict = {"runs": len(runs), "passed": sum(1 for r in runs if r["passed"])}
    for name in _SPREAD_FIELDS:
        summary[name] = _spread([r["metrics"][name] for r in runs])
    summary["stop_reasons"] = dict(Counter(r["metrics"]["stop_reason"] for r in runs))
    return summary
