import asyncio
from types import SimpleNamespace

import pytest

from app import llm_feedback
from app.models import Expectations, SlideTranscript, Tone, WordTimestamp


class _FakeMessages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class _FakeClient:
    """Stands in for anthropic.Anthropic — no network."""

    def __init__(self, response):
        self.messages = _FakeMessages(response)
        self.closed = False

    def close(self):
        self.closed = True


def _response(stop_reason, text=None):
    content = [SimpleNamespace(type="thinking", thinking="", signature="sig")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(stop_reason=stop_reason, stop_details=None, content=content)


def _make_transcript():
    words = [
        WordTimestamp(word=w, start=float(i), end=i + 0.5)
        for i, w in enumerate("I sort of kind of think maybe we could ship".split())
    ]
    return {
        "slide_0": SlideTranscript(
            slide_index=0, start_time=0.0, end_time=10.0,
            words=words, text=" ".join(w.word for w in words),
        ),
    }


def _expectations():
    return Expectations(tone=Tone.professional, expected_duration_minutes=1, context="test")


# --- _call_claude / _call_claude_messages ---

def test_call_claude_normal_reply():
    client = _FakeClient(_response("end_turn", '{"flags": [], "observations": []}'))

    raw = llm_feedback._call_claude(client, "system text", "user text")

    assert raw == '{"flags": [], "observations": []}'
    (call,) = client.messages.calls
    assert call["model"] == llm_feedback.CLAUDE_MODEL
    assert call["system"] == "system text"
    assert call["messages"] == [{"role": "user", "content": "user text"}]
    assert call["max_tokens"] == 16000
    assert "temperature" not in call


def test_call_claude_refusal_raises():
    client = _FakeClient(_response("refusal"))

    with pytest.raises(RuntimeError, match="refusal"):
        llm_feedback._call_claude(client, "system text", "user text")


def test_call_claude_truncated_reply_raises():
    client = _FakeClient(_response("max_tokens", '{"flags": [{"type": "HEDGE'))

    with pytest.raises(RuntimeError, match="max_tokens"):
        llm_feedback._call_claude(client, "system text", "user text")


def test_get_claude_client_missing_api_key(monkeypatch):
    monkeypatch.setattr(llm_feedback, "ANTHROPIC_API_KEY", "")

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY is not set"):
        llm_feedback._get_claude_client()


# --- public interface, wired to the fake client ---

def test_generate_llm_feedback_keeps_grounded_flag_and_drops_invented_quote(monkeypatch):
    reply = (
        '{"flags": ['
        '{"type": "HEDGE_STACK", "text": "sort of kind of think maybe", "detail": "four hedges"},'
        '{"type": "FALSE_START", "text": "words never spoken", "detail": "invented"}'
        '], "observations": []}'
    )
    client = _FakeClient(_response("end_turn", reply))
    monkeypatch.setattr(llm_feedback, "_get_claude_client", lambda: client)

    feedback, observations = asyncio.run(
        llm_feedback.generate_llm_feedback(_make_transcript(), _expectations(), "", {})
    )

    assert [f.text for f in feedback["slide_0"].feedback] == ["sort of kind of think maybe"]
    assert observations["slide_0"].observations == []
    assert client.closed


def test_generate_llm_feedback_refusal_propagates(monkeypatch):
    client = _FakeClient(_response("refusal"))
    monkeypatch.setattr(llm_feedback, "_get_claude_client", lambda: client)

    with pytest.raises(RuntimeError, match="refusal"):
        asyncio.run(
            llm_feedback.generate_llm_feedback(_make_transcript(), _expectations(), "", {})
        )

    assert len(client.messages.calls) == 1
    assert client.closed
