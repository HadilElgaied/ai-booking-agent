"""Chat en terminal : teste l'agent sans WhatsApp ni serveur.  python -m app.cli [--phone +21620000000]"""
import argparse
import json

from .agent import Agent
from .config import Config
from .db import DB
from .llm import make_llm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phone", default="+21620000000")
    ap.add_argument("--db", default=":memory:")
    ap.add_argument("--verbose", "-v", action="store_true", help="affiche les appels d'outils")
    a = ap.parse_args()
    cfg = Config.from_env()
    with open(cfg.system_prompt_path, encoding="utf-8") as f:
        agent = Agent(DB(a.db), make_llm(cfg), f.read())
    print(f"[LLM : {agent.llm.name}]  Tapez 'quit' pour sortir.\n")
    while True:
        try:
            msg = input("Vous > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if msg.lower() in ("quit", "exit"):
            break
        if not msg:
            continue
        r = agent.reply(a.phone, msg)
        if a.verbose:
            for t in r["tool_calls"]:
                print(f"   ↳ {t['name']}({json.dumps(t['input'], ensure_ascii=False)}) -> {json.dumps(t['result'], ensure_ascii=False)}")
        print(f"Bot > {r['text'] or '(un conseiller humain a la main)'}\n")


if __name__ == "__main__":
    main()
