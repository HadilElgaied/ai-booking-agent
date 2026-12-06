"""Logique du webhook, indépendante du framework web (donc testable sans serveur)."""
import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from .agent import Agent
from .db import DB, utcnow

log = logging.getLogger("service")
NON_TEXT_REPLY = "Je ne peux lire que les messages texte pour le moment. Pouvez-vous m'écrire votre demande ?"


def mask(phone: str) -> str:
    return phone[:4] + "*" * max(len(phone) - 6, 0) + phone[-2:] if len(phone) > 6 else "***"


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """Signature HMAC-SHA256 du corps brut, format Meta : `sha256=<hex>`. Comparaison en temps constant."""
    if not secret:
        return True  # signature désactivée (dev) ; en production, définir APP_SECRET
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


@dataclass
class Incoming:
    msg_id: str
    phone: str
    text: str | None  # None : message non textuel
    name: str = ""


def parse_whatsapp(payload: dict) -> list[Incoming]:
    """Extrait les messages du format WhatsApp Cloud API (entry[].changes[].value.messages[])."""
    out = []
    for entry in payload.get("entry", []) or []:
        for ch in entry.get("changes", []) or []:
            v = ch.get("value", {}) or {}
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in v.get("contacts", []) or []}
            for m in v.get("messages", []) or []:
                if not m.get("id") or not m.get("from"):
                    continue
                text = (m.get("text") or {}).get("body") if m.get("type") == "text" else None
                out.append(Incoming(m["id"], m["from"], text, names.get(m["from"], "")))
    return out


class Service:
    def __init__(self, db: DB, agent: Agent, sender, app_secret: str = "", verify_token: str = "", rate_limit: int = 20):
        self.db, self.agent, self.sender = db, agent, sender
        self.app_secret, self.verify_token, self.rate_limit = app_secret, verify_token, rate_limit
        self._hits: dict[str, deque] = defaultdict(deque)

    def verify_handshake(self, mode, token, challenge):
        """GET /webhook : handshake d'abonnement Meta."""
        if mode == "subscribe" and token and hmac.compare_digest(token, self.verify_token):
            return challenge
        return None

    def _rate_limited(self, phone: str) -> bool:
        q, now = self._hits[phone], time.monotonic()
        while q and now - q[0] > 600:
            q.popleft()
        if len(q) >= self.rate_limit:
            return True
        q.append(now)
        return False

    def handle_message(self, phone: str, text: str) -> dict:
        res = self.agent.reply(phone, text)
        if res["text"]:
            self._deliver(phone, res["text"], res["escalated"], res["reason"])
        return res

    def _deliver(self, phone, text, escalated, reason):
        cur = self.db.execute("INSERT INTO outbox(phone,text,escalated,created_at) VALUES(?,?,?,?)", (phone, text, int(escalated), utcnow()))
        try:
            self.sender.send(phone, text, escalated, reason)
            self.db.execute("UPDATE outbox SET sent=1 WHERE id=?", (cur.lastrowid,))
        except Exception as e:  # l'échec d'envoi ne doit jamais faire échouer le webhook (Meta réessaierait en boucle)
            log.error("Envoi échoué vers %s : %s", mask(phone), e)

    def handle_webhook(self, body: bytes, signature: str | None) -> tuple[int, dict]:
        if not verify_signature(self.app_secret, body, signature):
            return 401, {"error": "signature invalide"}
        try:
            payload = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return 400, {"error": "JSON invalide"}
        processed = 0
        for msg in parse_whatsapp(payload):
            # idempotence : Meta peut livrer deux fois le même message
            if self.db.execute("INSERT OR IGNORE INTO processed(msg_id,created_at) VALUES(?,?)", (msg.msg_id, utcnow())).rowcount == 0:
                continue
            if self._rate_limited(msg.phone):
                log.warning("Limite de débit atteinte pour %s", mask(msg.phone))
                continue
            if msg.name:
                self.db.execute("INSERT OR IGNORE INTO contacts(phone,name,created_at) VALUES(?,?,?)", (msg.phone, "", utcnow()))
            if msg.text is None:
                self._deliver(msg.phone, NON_TEXT_REPLY, False, "")
            else:
                self.handle_message(msg.phone, msg.text)
            processed += 1
        return 200, {"processed": processed}
