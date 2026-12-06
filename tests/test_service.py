import hashlib
import hmac
import json
from app.agent import Agent
from app.service import Service, parse_whatsapp, verify_signature

SECRET = "s3cret"


def payload(msg_id="wamid.1", text="rdv demain", typ="text", phone="+21655123456"):
    m = {"from": phone, "id": msg_id, "type": typ}
    if typ == "text":
        m["text"] = {"body": text}
    return {"entry": [{"changes": [{"value": {"contacts": [{"wa_id": phone, "profile": {"name": "Hadil"}}], "messages": [m]}}]}]}


def sign(body: bytes, secret=SECRET):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class Rec:
    def __init__(self, fail=False): self.sent, self.fail = [], fail
    def send(self, to, text, escalated=False, reason=""):
        if self.fail: raise RuntimeError("n8n down")
        self.sent.append((to, text, escalated))


def svc(agent, db, sender=None, **kw):
    return Service(db, agent, sender or Rec(), app_secret=SECRET, verify_token="tok", **kw)


def post(s, p, sig=True):
    body = json.dumps(p).encode()
    return s.handle_webhook(body, sign(body) if sig is True else sig)


def test_signature_ok_bad_missing():
    b = b'{"a":1}'
    assert verify_signature(SECRET, b, sign(b))
    assert not verify_signature(SECRET, b, sign(b, "other"))
    assert not verify_signature(SECRET, b, None)
    assert not verify_signature(SECRET, b, "md5=abc")
    assert verify_signature("", b, None)  # dev : désactivée


def test_handshake(agent, db):
    s = svc(agent, db)
    assert s.verify_handshake("subscribe", "tok", "123") == "123"
    assert s.verify_handshake("subscribe", "bad", "123") is None
    assert s.verify_handshake("subscribe", None, "123") is None


def test_bad_signature_rejected_and_nothing_processed(agent, db):
    s = svc(agent, db)
    assert post(s, payload(), sig="sha256=00")[0] == 401
    assert db.one("SELECT COUNT(*) n FROM messages")["n"] == 0


def test_invalid_json(agent, db):
    assert svc(agent, db).handle_webhook(b"{oups", sign(b"{oups")) [0] == 400


def test_message_flows_to_agent_and_sender(agent, db):
    rec = Rec()
    status, data = post(svc(agent, db, rec), payload())
    assert status == 200 and data == {"processed": 1}
    assert rec.sent and "Créneaux libres" in rec.sent[0][1]
    assert db.one("SELECT sent FROM outbox")["sent"] == 1


def test_duplicate_delivery_is_ignored(agent, db):
    s = svc(agent, db, Rec())
    post(s, payload("wamid.X"))
    assert post(s, payload("wamid.X"))[1] == {"processed": 0}
    assert db.one("SELECT COUNT(*) n FROM messages WHERE role='user'")["n"] == 1


def test_non_text_message(agent, db):
    rec = Rec()
    post(svc(agent, db, rec), payload(typ="image"))
    assert "messages texte" in rec.sent[0][1]


def test_sender_failure_does_not_break_webhook(agent, db):
    status, _ = post(svc(agent, db, Rec(fail=True)), payload())
    assert status == 200 and db.one("SELECT sent FROM outbox")["sent"] == 0


def test_rate_limit(agent, db):
    s = svc(agent, db, Rec(), rate_limit=2)
    results = [post(s, payload(f"w{i}"))[1]["processed"] for i in range(4)]
    assert results == [1, 1, 0, 0]


def test_escalation_is_forwarded_with_flag(agent, db):
    rec = Rec()
    post(svc(agent, db, rec), payload(text="je veux un conseiller"))
    assert rec.sent[0][2] is True


def test_parse_ignores_status_updates():
    assert parse_whatsapp({"entry": [{"changes": [{"value": {"statuses": [{"id": "x"}]}}]}]}) == []
    assert parse_whatsapp({}) == []
