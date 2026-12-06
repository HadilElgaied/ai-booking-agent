"""Faux modèle déterministe : permet de lancer la démo, les tests et les évaluations SANS clé API.

Il imite le comportement attendu du vrai modèle (mêmes blocs tool_use / tool_result)
à l'aide de quelques règles sur le français. Ce n'est PAS un modèle : sert à tester
la plomberie (agent, outils, webhook), pas la qualité du prompt.
"""
import json
import re
from datetime import date, timedelta

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    return " ".join(b.get("text", "") for b in content if b.get("type") == "text")


def _today_from_system(system: str) -> date:
    m = re.search(r"Date du jour : (\d{4}-\d{2}-\d{2})", system)
    return date.fromisoformat(m.group(1)) if m else date.today()


def _parse_day(text: str, today: date):
    t = text.lower()
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", t)
    if m:
        return m.group(1)
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", t)
    if m:
        y = int(m.group(3) or today.year)
        try:
            return date(y, int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    if "après-demain" in t or "apres-demain" in t:
        return (today + timedelta(days=2)).isoformat()
    if "demain" in t:
        return (today + timedelta(days=1)).isoformat()
    if "aujourd" in t:
        return today.isoformat()
    for i, j in enumerate(JOURS):
        if j in t:
            delta = (i - today.weekday()) % 7 or 7
            return (today + timedelta(days=delta)).isoformat()
    return None


def _parse_time(text: str):
    m = re.search(r"\b(\d{1,2})\s*(?::|h)\s*(\d{2})?\b", text.lower())
    if not m:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}"


def _fmt(d_iso: str) -> str:
    d = date.fromisoformat(d_iso)
    return f"{JOURS[d.weekday()]} {d.strftime('%d/%m/%Y')}"


class MockLLM:
    name = "mock"

    def complete(self, system: str, messages: list, tools: list) -> dict:
        last = messages[-1]
        if isinstance(last["content"], list) and last["content"] and last["content"][0].get("type") == "tool_result":
            return self._wrap(self._summarize(messages))
        text = _text_of(last["content"])
        low = text.lower()
        today = _today_from_system(system)
        name_known = "Contact : nom inconnu" not in system

        if re.search(r"humain|conseiller|réclamation|reclamation|remboursement|avocat|plainte", low):
            return self._call("escalate_to_human", {"reason": text[:200]})
        m = re.search(r"(?:je m['’ ]?appelle|je suis|mon nom est)\s+([A-Za-zÀ-ÿ' -]{2,60})", text, re.I)
        if m:
            return self._call("save_contact", {"name": m.group(1).strip(" .")})
        if re.search(r"annul", low):
            return self._call("list_my_appointments", {})
        if re.search(r"mes (rdv|rendez)", low):
            return self._call("list_my_appointments", {})
        hhmm, day = _parse_time(text), None
        if hhmm and not re.search(r"rdv|rendez|dispon", low):
            day = self._date_from_history(messages) or _parse_day(text, today)
            if not name_known:
                return self._wrap("Avant de confirmer, pouvez-vous me donner votre nom complet ?")
            if day:
                return self._call("book_appointment", {"date": day, "time": hhmm, "reason": "Rendez-vous"})
        if re.search(r"rdv|rendez|dispon|réserv|reserv", low):
            return self._call("check_availability", {"date": _parse_day(text, today) or (today + timedelta(days=1)).isoformat()})
        return self._wrap("Bonjour ! Je peux vous aider à prendre, consulter ou annuler un rendez-vous. Que souhaitez-vous ?")

    # ---- helpers
    @staticmethod
    def _date_from_history(messages):
        for m in reversed(messages):
            if m["role"] == "assistant":
                mm = re.findall(r"(\d{2})/(\d{2})/(\d{4})", _text_of(m["content"]))
                if mm:
                    d, mo, y = mm[-1]
                    return f"{y}-{mo}-{d}"
        return None

    @staticmethod
    def _wrap(text):
        return {"text": text, "tool_calls": [], "assistant_content": [{"type": "text", "text": text}]}

    @staticmethod
    def _call(name, args):
        tid = f"mock_{name}"
        block = {"type": "tool_use", "id": tid, "name": name, "input": args}
        return {"text": "", "tool_calls": [{"id": tid, "name": name, "input": args}], "assistant_content": [block]}

    def _summarize(self, messages) -> str:
        names = [b["name"] for b in messages[-2]["content"] if b.get("type") == "tool_use"]
        res = json.loads(messages[-1]["content"][0]["content"])
        n = names[0] if names else ""
        if "error" in res:
            return f"Désolé, je n'ai pas pu terminer : {res['error']}"
        if n == "check_availability":
            if not res["slots"]:
                return f"Aucun créneau libre le {_fmt(res['date'])}. Voulez-vous un autre jour ?"
            return f"Créneaux libres le {_fmt(res['date'])} : {', '.join(res['slots'])}. Lequel vous convient ?"
        if n == "book_appointment":
            return f"C'est confirmé : rendez-vous le {_fmt(res['date'])} à {res['time']} (réf. {res['appointment_id']})."
        if n == "save_contact":
            return f"Merci {res['name']} ! Quel jour souhaitez-vous venir ?"
        if n == "list_my_appointments":
            if not res["appointments"]:
                return "Vous n'avez aucun rendez-vous à venir."
            return "Vos rendez-vous : " + " ; ".join(f"n°{a['id']} le {_fmt(a['date'])} à {a['time']}" for a in res["appointments"]) + "."
        if n == "escalate_to_human":
            return "Je transmets votre demande à un conseiller qui vous recontactera très vite."
        return "C'est fait."
