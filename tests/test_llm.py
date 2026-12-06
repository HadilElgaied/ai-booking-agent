import json
import pytest
from app.llm import AnthropicLLM, OpenAILLM, LLMError, make_llm
from app.config import Config
from app.tools import TOOLS

MSGS = [
    {"role": "user", "content": "rdv demain"},
    {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "check_availability", "input": {"date": "2026-12-08"}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": '{"slots": ["09:00"]}'}]},
]


def test_anthropic_request_and_parse():
    seen = {}
    def transport(url, headers, body):
        seen.update(url=url, headers=headers, body=body)
        return {"content": [{"type": "text", "text": "Voici"}, {"type": "tool_use", "id": "a", "name": "list_my_appointments", "input": {}}]}
    out = AnthropicLLM("k", "m", transport).complete("SYS", MSGS, TOOLS)
    assert seen["headers"]["x-api-key"] == "k" and seen["body"]["system"] == "SYS" and seen["body"]["tools"] == TOOLS
    assert out["text"] == "Voici" and out["tool_calls"] == [{"id": "a", "name": "list_my_appointments", "input": {}}]


def test_openai_message_conversion():
    m = OpenAILLM.to_openai_messages("SYS", MSGS)
    assert m[0] == {"role": "system", "content": "SYS"}
    assert m[2]["tool_calls"][0]["function"]["name"] == "check_availability"
    assert json.loads(m[2]["tool_calls"][0]["function"]["arguments"]) == {"date": "2026-12-08"}
    assert m[3] == {"role": "tool", "tool_call_id": "t1", "content": '{"slots": ["09:00"]}'}


def test_openai_parse_tool_calls_and_bad_json_args():
    def transport(url, headers, body):
        assert body["tools"][0]["type"] == "function"
        return {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "check_availability", "arguments": '{"date":"2026-12-08"}'}},
            {"id": "c2", "type": "function", "function": {"name": "save_contact", "arguments": "{pas du json"}}]}}]}
    out = OpenAILLM("k", "m", transport).complete("S", MSGS[:1], TOOLS)
    assert out["tool_calls"][0]["input"] == {"date": "2026-12-08"} and out["tool_calls"][1]["input"] == {}
    assert out["assistant_content"][0]["type"] == "tool_use"


def test_unexpected_responses_raise():
    with pytest.raises(LLMError):
        AnthropicLLM("k", "m", lambda *a: {"error": "x"}).complete("S", MSGS[:1], TOOLS)
    with pytest.raises(LLMError):
        OpenAILLM("k", "m", lambda *a: {}).complete("S", MSGS[:1], TOOLS)


def test_missing_key_and_factory():
    with pytest.raises(LLMError):
        make_llm(Config(llm_provider="anthropic"))
    assert make_llm(Config()).name == "mock"
