"""Boucle d'agent : message entrant -> LLM -> (outils)* -> réponse."""
import json
import logging

from .config import now_tunis
from .db import DB, utcnow
from .llm import LLMError
from .tools import TOOLS, ToolRunner

log = logging.getLogger("agent")
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
FALLBACK = "Désolé, un souci technique est survenu. Un conseiller va vous recontacter très vite."
HISTORY_LIMIT = 12
MAX_USER_CHARS = 1000


class Agent:
    def __init__(self, db: DB, llm, system_prompt: str, now_fn=now_tunis, max_steps: int = 5):
        self.db, self.llm, self.system_prompt, self.now_fn, self.max_steps = db, llm, system_prompt, now_fn, max_steps

    # ---- contexte injecté dans le prompt système (date réelle : le modèle ne la connaît pas)
    def _system(self, phone: str) -> str:
        now = self.now_fn()
        c = self.db.one("SELECT name FROM contacts WHERE phone=?", (phone,))
        contact = f"Contact : {c['name']}" if c and c["name"] else "Contact : nom inconnu"
        return (f"{self.system_prompt}\n\n## Contexte\n"
                f"Date du jour : {now.date().isoformat()} ({JOURS[now.weekday()]}), heure {now:%H:%M} (Africa/Tunis).\n{contact}")

    def _history(self, phone: str) -> list:
        rows = self.db.query("SELECT role, content FROM messages WHERE phone=? ORDER BY id DESC LIMIT ?", (phone, HISTORY_LIMIT))
        msgs: list = []
        for r in reversed(rows):
            if msgs and msgs[-1]["role"] == r["role"]:
                msgs[-1]["content"] += "\n" + r["content"]
            else:
                msgs.append({"role": r["role"], "content": r["content"]})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    def _store(self, phone: str, role: str, content: str):
        self.db.execute("INSERT INTO messages(phone,role,content,created_at) VALUES(?,?,?,?)", (phone, role, content, utcnow()))

    def reply(self, phone: str, text: str) -> dict:
        """Retourne {text|None, escalated, reason, tool_calls}. text=None : un humain a la main."""
        text = (text or "").strip()[:MAX_USER_CHARS]
        self._store(phone, "user", text)
        conv = self.db.one("SELECT status FROM conversations WHERE phone=?", (phone,))
        if conv and conv["status"] == "human":
            return {"text": None, "escalated": False, "reason": "", "tool_calls": []}

        runner = ToolRunner(self.db, phone, self.now_fn)
        messages = self._history(phone)
        system, trace, final = self._system(phone), [], None
        try:
            for _ in range(self.max_steps):
                out = self.llm.complete(system, messages, TOOLS)
                if not out["tool_calls"]:
                    final = out["text"] or FALLBACK
                    break
                messages.append({"role": "assistant", "content": out["assistant_content"]})
                results = []
                for call in out["tool_calls"]:
                    res = runner.run(call["name"], call["input"])
                    trace.append({"name": call["name"], "input": call["input"], "result": res})
                    results.append({"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(res, ensure_ascii=False)})
                messages.append({"role": "user", "content": results})
            else:
                raise LLMError("Trop d'appels d'outils consécutifs.")
        except LLMError as e:
            log.error("LLM en échec : %s", e)
            runner.run("escalate_to_human", {"reason": f"Erreur technique : {e}"})
            final = FALLBACK
        self._store(phone, "assistant", final)
        return {"text": final, "escalated": runner.escalated, "reason": runner.escalation_reason, "tool_calls": trace}
