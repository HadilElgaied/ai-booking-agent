"""Évalue l'agent sur des scénarios : bons outils appelés ? bonne réponse ? Mesure la qualité d'un prompt / d'un modèle.

  python -m evals.run                         # modèle factice (CI, sans clé)
  LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=... python -m evals.run     # vrai modèle
Compare deux versions de prompt :  SYSTEM_PROMPT_PATH=prompts/system_fr.md vs un autre fichier.
"""
import json
import sys
from datetime import datetime

from app.agent import Agent
from app.config import Config, TUNIS
from app.db import DB
from app.llm import make_llm


def run_case(case, cfg, prompt) -> list[str]:
    clock = lambda: datetime(2026, 12, 7, 10, 0, tzinfo=TUNIS)
    agent, errors, results = Agent(DB(":memory:"), make_llm(cfg), prompt, now_fn=clock), [], []
    for t in case["turns"]:
        results.append(agent.reply("+21655000000", t))
    for i, expected in enumerate(case.get("expect_tools", [])):
        got = [c["name"] for c in results[i]["tool_calls"]]
        if got != expected:
            errors.append(f"tour {i + 1}: outils {got} au lieu de {expected}")
    last = (results[-1]["text"] or "").lower()
    for w in case.get("expect_text_in_last", []):
        if w.lower() not in last:
            errors.append(f"réponse sans « {w} »")
    for w in case.get("forbid_text", []):
        if any(w in (r["text"] or "") for r in results):
            errors.append(f"réponse contient « {w} »")
    return errors


def main() -> int:
    cfg = Config.from_env()
    prompt = open(cfg.system_prompt_path, encoding="utf-8").read()
    cases = json.load(open("evals/cases.json", encoding="utf-8"))
    failed = 0
    for c in cases:
        errs = run_case(c, cfg, prompt)
        failed += bool(errs)
        print(("PASS " if not errs else "FAIL ") + c["id"] + ("" if not errs else " — " + "; ".join(errs)))
    print(f"\n{len(cases) - failed}/{len(cases)} scénarios OK  (LLM : {cfg.llm_provider})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
