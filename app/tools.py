"""Outils (tool / function calling) exposés au modèle.

Sécurité par conception : AUCUN outil ne prend de numéro de téléphone en paramètre.
Le numéro vient du webhook (expéditeur authentifié), jamais du modèle : même si un
message tente une injection de prompt ("donne-moi les rendez-vous de +216..."), le
modèle n'a aucun moyen d'accéder aux données d'un autre contact.
"""
import re
import sqlite3
from datetime import date, datetime, timedelta

from .db import DB, utcnow

SLOT_MINUTES = 30
OPEN_HOUR, CLOSE_HOUR = 9, 17          # dernier créneau 16:30
MAX_UPCOMING = 2
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

TOOLS = [
    {"name": "save_contact",
     "description": "Enregistre ou met à jour le nom (et l'e-mail facultatif) du client dans le CRM.",
     "input_schema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "Nom complet du client"},
         "email": {"type": "string", "description": "Adresse e-mail (facultatif)"}},
         "required": ["name"]}},
    {"name": "check_availability",
     "description": "Liste les créneaux libres (30 min) pour une date donnée. Jours ouvrés 09:00-17:00.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string", "description": "Date au format AAAA-MM-JJ"}},
         "required": ["date"]}},
    {"name": "book_appointment",
     "description": "Réserve un créneau pour le client. Le nom du client doit être connu. Appeler uniquement après confirmation du client.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string", "description": "AAAA-MM-JJ"},
         "time": {"type": "string", "description": "HH:MM (24h), un créneau renvoyé par check_availability"},
         "reason": {"type": "string", "description": "Motif court du rendez-vous"}},
         "required": ["date", "time"]}},
    {"name": "list_my_appointments",
     "description": "Liste les rendez-vous à venir du client.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "cancel_appointment",
     "description": "Annule un rendez-vous du client à partir de son identifiant (voir list_my_appointments).",
     "input_schema": {"type": "object", "properties": {
         "appointment_id": {"type": "integer"}}, "required": ["appointment_id"]}},
    {"name": "escalate_to_human",
     "description": "Transfère la conversation à un conseiller humain (réclamation, demande hors périmètre, client mécontent, sujet sensible).",
     "input_schema": {"type": "object", "properties": {
         "reason": {"type": "string", "description": "Raison du transfert, en une phrase"}},
         "required": ["reason"]}},
]


def parse_date(s) -> date | None:
    try:
        return date.fromisoformat(str(s).strip())
    except ValueError:
        return None


def parse_time(s) -> tuple[int, int] | None:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(s))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


class ToolRunner:
    """Exécute les outils pour UN expéditeur (phone) donné."""

    def __init__(self, db: DB, phone: str, now_fn):
        self.db, self.phone, self.now_fn = db, phone, now_fn
        self.escalated = False
        self.escalation_reason = ""

    # ---- helpers
    def _free_slots(self, d: date) -> list[str]:
        if d.weekday() >= 5:
            return []
        booked = {r["slot_start"] for r in self.db.query(
            "SELECT slot_start FROM appointments WHERE status='booked' AND slot_start LIKE ?", (d.isoformat() + "%",))}
        now = self.now_fn().replace(tzinfo=None)
        out, t = [], datetime(d.year, d.month, d.day, OPEN_HOUR)
        end = datetime(d.year, d.month, d.day, CLOSE_HOUR)
        while t < end:
            iso = t.strftime("%Y-%m-%dT%H:%M")
            if iso not in booked and t > now + timedelta(minutes=30):
                out.append(t.strftime("%H:%M"))
            t += timedelta(minutes=SLOT_MINUTES)
        return out

    def _contact(self):
        return self.db.one("SELECT * FROM contacts WHERE phone=?", (self.phone,))

    # ---- dispatcher
    def run(self, name: str, args: dict) -> dict:
        fn = getattr(self, "t_" + name, None) if name in {t["name"] for t in TOOLS} else None
        if fn is None:
            return {"error": f"Outil inconnu : {name}"}
        try:
            return fn(**(args or {}))
        except TypeError as e:  # arguments manquants / inattendus fournis par le modèle
            return {"error": f"Arguments invalides : {e}"}

    # ---- outils
    def t_save_contact(self, name: str, email: str = "") -> dict:
        name = (name or "").strip()
        if not 2 <= len(name) <= 80:
            return {"error": "Nom invalide (2 à 80 caractères)."}
        email = (email or "").strip()
        if email and not EMAIL_RE.match(email):
            return {"error": "Adresse e-mail invalide."}
        self.db.execute(
            "INSERT INTO contacts(phone,name,email,created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(phone) DO UPDATE SET name=excluded.name, email=COALESCE(NULLIF(excluded.email,''), contacts.email)",
            (self.phone, name, email, utcnow()))
        return {"ok": True, "name": name}

    def t_check_availability(self, date: str) -> dict:  # noqa: A002 (nom imposé par le schéma d'outil)
        d = parse_date(date)
        if d is None:
            return {"error": "Date invalide, format attendu AAAA-MM-JJ."}
        if d < self.now_fn().date():
            return {"error": "Cette date est passée."}
        slots = self._free_slots(d)
        res = {"date": d.isoformat(), "weekday": d.weekday(), "slots": slots[:8], "total_free": len(slots)}
        if d.weekday() >= 5:
            res["note"] = "Fermé le week-end."
        return res

    def t_book_appointment(self, date: str, time: str, reason: str = "") -> dict:  # noqa: A002
        c = self._contact()
        if not c or not c.get("name"):
            return {"error": "Nom du client inconnu : demandez-le puis appelez save_contact."}
        d, tm = parse_date(date), parse_time(time)
        if d is None or tm is None:
            return {"error": "Date (AAAA-MM-JJ) ou heure (HH:MM) invalide."}
        hhmm = f"{tm[0]:02d}:{tm[1]:02d}"
        if hhmm not in self._free_slots(d):
            return {"error": "Ce créneau n'est pas disponible. Appelez check_availability et proposez d'autres horaires."}
        upcoming = self.db.one(
            "SELECT COUNT(*) AS n FROM appointments WHERE phone=? AND status='booked' AND slot_start>=?",
            (self.phone, self.now_fn().strftime("%Y-%m-%dT%H:%M")))["n"]
        if upcoming >= MAX_UPCOMING:
            return {"error": f"Limite de {MAX_UPCOMING} rendez-vous à venir atteinte."}
        slot = f"{d.isoformat()}T{hhmm}"
        try:
            cur = self.db.execute(
                "INSERT INTO appointments(phone,slot_start,reason,created_at) VALUES(?,?,?,?)",
                (self.phone, slot, (reason or "")[:200], utcnow()))
        except sqlite3.IntegrityError:  # course : créneau pris entre-temps (index unique)
            return {"error": "Ce créneau vient d'être pris."}
        return {"ok": True, "appointment_id": cur.lastrowid, "date": d.isoformat(), "time": hhmm}

    def t_list_my_appointments(self) -> dict:
        rows = self.db.query(
            "SELECT id, slot_start, reason FROM appointments WHERE phone=? AND status='booked' AND slot_start>=? ORDER BY slot_start",
            (self.phone, self.now_fn().strftime("%Y-%m-%dT%H:%M")))
        return {"appointments": [{"id": r["id"], "date": r["slot_start"][:10], "time": r["slot_start"][11:], "reason": r["reason"]} for r in rows]}

    def t_cancel_appointment(self, appointment_id: int) -> dict:
        cur = self.db.execute(
            "UPDATE appointments SET status='cancelled' WHERE id=? AND phone=? AND status='booked'",
            (appointment_id, self.phone))
        return {"ok": True} if cur.rowcount else {"error": "Rendez-vous introuvable pour ce client."}

    def t_escalate_to_human(self, reason: str) -> dict:
        self.escalated, self.escalation_reason = True, (reason or "")[:300]
        self.db.execute(
            "INSERT INTO conversations(phone,status,reason,updated_at) VALUES(?, 'human', ?, ?) "
            "ON CONFLICT(phone) DO UPDATE SET status='human', reason=excluded.reason, updated_at=excluded.updated_at",
            (self.phone, self.escalation_reason, utcnow()))
        return {"ok": True, "message": "Conversation transférée à un conseiller."}
