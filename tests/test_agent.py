from app.agent import Agent, FALLBACK
from app.llm import LLMError
from tests.conftest import PHONE


def chat(agent, *msgs):
    return [agent.reply(PHONE, m) for m in msgs]


def test_full_booking_conversation(agent, db):
    r = chat(agent, "Bonjour, je voudrais un rendez-vous demain", "Je m'appelle Hadil El Gaied", "14:00 s'il vous plaît")
    assert [t["name"] for t in r[0]["tool_calls"]] == ["check_availability"]
    assert "08/12/2026" in r[0]["text"]
    assert [t["name"] for t in r[1]["tool_calls"]] == ["save_contact"]
    assert [t["name"] for t in r[2]["tool_calls"]] == ["book_appointment"]
    assert "confirmé" in r[2]["text"]
    assert db.one("SELECT slot_start FROM appointments")["slot_start"] == "2026-12-08T14:00"
    assert db.one("SELECT name FROM contacts")["name"] == "Hadil El Gaied"


def test_asks_name_before_booking(agent, db):
    r = chat(agent, "rdv mardi", "10:00")
    assert r[1]["tool_calls"] == [] and "nom" in r[1]["text"].lower()
    assert db.one("SELECT COUNT(*) n FROM appointments")["n"] == 0


def test_escalation_hands_over_to_human(agent):
    r = chat(agent, "Je veux faire une réclamation", "Allô ?")
    assert r[0]["escalated"] and "conseiller" in r[0]["text"]
    assert r[1]["text"] is None          # le bot se tait, l'humain répond


def test_llm_failure_falls_back_and_escalates(db, clock):
    class Boom:
        name = "boom"
        def complete(self, *a, **k): raise LLMError("HTTP 500")
    a = Agent(db, Boom(), "prompt", now_fn=clock)
    r = a.reply(PHONE, "bonjour")
    assert r["text"] == FALLBACK and r["escalated"]


def test_tool_loop_is_bounded(db, clock):
    class Loop:
        name = "loop"
        def complete(self, *a, **k):
            b = {"type": "tool_use", "id": "x", "name": "list_my_appointments", "input": {}}
            return {"text": "", "tool_calls": [{"id": "x", "name": "list_my_appointments", "input": {}}], "assistant_content": [b]}
    r = Agent(db, Loop(), "prompt", now_fn=clock, max_steps=3).reply(PHONE, "salut")
    assert r["text"] == FALLBACK and r["escalated"]


def test_system_prompt_gets_real_date_and_contact(agent):
    s = agent._system(PHONE)
    assert "Date du jour : 2026-12-07 (lundi)" in s and "nom inconnu" in s


def test_long_message_truncated(agent, db):
    agent.reply(PHONE, "a" * 5000)
    assert len(db.one("SELECT content FROM messages WHERE role='user'")["content"]) == 1000
