"""T-173: a run's trace reaches what it calls, and joins whatever started it. A run is a trace of its
own (job.run); the calls its work makes to other services carry it (W3C traceparent), and when the
run was started with a TRACEPARENT (a backfill from the SDLC tool, a person's manual run) its span
links to that trace. These fail if telemetry.setup stops instrumenting httpx or the link is lost."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from valxel import events, telemetry
from valxel.audit import Auditor, MemorySink

from job import main as m
from job.config import parse
from job.runs import MemoryRunLog
from job.settings import Settings

CFG = parse('name: reminders\nschedule: "0 6 * * *"\ntimezone: UTC\n')
TRACE, PARENT = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
SPANS = InMemorySpanExporter()
telemetry.setup("reminders", exporter=SPANS)


@pytest.fixture
def downstream() -> Iterator[tuple[str, list[str]]]:
    """Another service, on localhost: the traceparent each call to it carried."""
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.headers.get("traceparent", ""))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/api", seen
    server.shutdown()


@pytest.fixture(autouse=True)
def at_six(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(m, "now", lambda: datetime(2026, 11, 16, 6, 1, tzinfo=UTC))
    monkeypatch.delenv("TRACEPARENT", raising=False)
    SPANS.clear()
    events.reset()


def _run(monkeypatch: pytest.MonkeyPatch, url: str) -> Any:
    def work(run: Any) -> int:
        httpx.get(url, timeout=5)
        return 1

    monkeypatch.setattr(m.work, "run", work)
    assert m.execute(CFG, Settings(), MemoryRunLog(), auditor=Auditor(MemorySink(), service="reminders")) == 0
    [span] = [s for s in SPANS.get_finished_spans() if s.name == "job.run"]
    return span


def test_the_runs_calls_carry_its_trace(monkeypatch: pytest.MonkeyPatch, downstream: tuple[str, list[str]]) -> None:
    url, seen = downstream
    span = _run(monkeypatch, url)
    [sent] = seen
    assert sent.split("-")[1] == f"{span.context.trace_id:032x}"
    assert not span.links  # started by its schedule: nothing to join


def test_a_run_started_with_a_trace_links_to_it(
    monkeypatch: pytest.MonkeyPatch, downstream: tuple[str, list[str]]
) -> None:
    url, seen = downstream
    monkeypatch.setenv("TRACEPARENT", f"00-{TRACE}-{PARENT}-01")
    span = _run(monkeypatch, url)
    [link] = span.links
    assert f"{link.context.trace_id:032x}" == TRACE and f"{link.context.span_id:016x}" == PARENT
    assert link.attributes == {"job.link": "started_by"}
    # Still a trace of its own, which its calls carry.
    assert f"{span.context.trace_id:032x}" != TRACE and seen[0].split("-")[1] != TRACE


@pytest.mark.parametrize("value", ["", "garbage", f"00-{'0' * 32}-{PARENT}-01"])
def test_no_or_a_broken_traceparent_links_nothing(value: str) -> None:
    assert telemetry.started_by({"TRACEPARENT": value}) == []
