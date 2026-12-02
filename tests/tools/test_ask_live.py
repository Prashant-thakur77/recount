"""The live Ask Recount evidence run never writes a transcript without a real key."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.api.test_ask import GOOD_ANSWER, FakeClient, _message, _text, _tool
from tools import ask_live


def test_without_a_key_nothing_is_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(ask_live, "OUT", tmp_path / "live")
    assert ask_live.main() == 2
    assert not (tmp_path / "live").exists()


def test_a_run_saves_each_transcript(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only")
    monkeypatch.setattr(ask_live, "OUT", tmp_path / "live")
    turns = [
        t for _ in ask_live.QUESTIONS for t in (_message(_tool()), _message(_text(GOOD_ANSWER)))
    ]
    monkeypatch.setattr(ask_live, "get_client", lambda: FakeClient(*turns))
    assert ask_live.main() == 0
    saved = sorted((tmp_path / "live").glob("q*.json"))
    assert [p.name for p in saved] == ["q1.json", "q2.json", "q3.json"]
    record = json.loads(saved[0].read_text("utf-8"))
    assert record["response"]["status"] == "answered"
    assert [entry["role"] for entry in record["transcript"]] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
