# AI Booking Agent — agent IA WhatsApp de prise de rendez-vous

Un agent conversationnel qui reçoit des messages **WhatsApp** (webhook), comprend la demande avec un **LLM**
(Claude / OpenAI, *tool calling*), agit sur un **mini-CRM** (contacts, rendez-vous), et peut **passer la main à un humain**
via un workflow **n8n** (WhatsApp, e-mail d'alerte).

```mermaid
flowchart LR
  C[Client WhatsApp] -->|message| M[API WhatsApp Cloud]
  M -->|POST /webhook + signature HMAC| A[FastAPI]
  A --> S[Service : signature, idempotence, rate-limit]
  S --> G[Agent : boucle LLM + outils]
  G <-->|tool calling| L[(LLM : Claude / OpenAI / mock)]
  G --> T[Outils : CRM, créneaux, RDV, escalade]
  T --> D[(SQLite)]
  S -->|réponse| N[n8n webhook]
  N -->|WhatsApp| C
  N -->|si escalade| E[E-mail à l'équipe]
```

## Ce que le projet démontre (compétences demandées pour un poste « AI Integration & Prompt Engineer »)
| Compétence | Où |
|---|---|
| Python, REST, JSON, Webhooks, HTTP | `app/main.py`, `app/service.py` (handshake Meta, signature `X-Hub-Signature-256`, idempotence) |
| Prompt engineering | `prompts/system_fr.md`, `PROMPTS.md` (rôle, ton, règles d'outils, périmètre, anti-injection) |
| Function / Tool calling | `app/tools.py` (6 outils, schémas JSON), `app/agent.py` (boucle bornée) |
| Multi-fournisseurs LLM | `app/llm.py` : Anthropic et OpenAI derrière la même interface, transport injectable |
| Intégration CRM / calendrier | `app/tools.py` + SQLite (contacts, créneaux, contrainte d'unicité anti double-réservation) |
| n8n / automatisation | `n8n/workflow_outbound.json` (envoi WhatsApp + alerte e-mail si escalade) |
| Évaluation d'un agent | `evals/` : scénarios + métriques outils/réponses, comparables entre prompts/modèles |
| Tests, Git, Docker, CI, Postman | `tests/` (34), `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `docs/*.postman_collection.json` |

## Démarrage rapide (sans clé API, sans dépendance)
```bash
python -m app.cli -v        # chat en terminal avec le faux modèle ; -v affiche les appels d'outils
python -m pytest -q          # tests (le test HTTP exige fastapi + httpx : pip install -r requirements-dev.txt)
python -m evals.run          # évaluation des scénarios
```
Exemple :
```
Vous > Je voudrais un rendez-vous demain
   ↳ check_availability({"date": "2026-12-07"}) -> {"slots": ["09:00", ...]}
Bot  > Créneaux libres le lundi 07/12/2026 : 09:00, 09:30, ... Lequel vous convient ?
```

## Lancer l'API
```bash
cp .env.example .env
docker compose up -d --build            # API sur http://localhost:8000
# ou sans Docker :  pip install -r requirements.txt && uvicorn app.main:get_app --factory
curl -X POST localhost:8000/simulate -H 'Content-Type: application/json' \
     -d '{"phone":"+21655123456","text":"Je voudrais un rendez-vous demain"}'
```
- **Vrai modèle :** `LLM_PROVIDER=anthropic` + `ANTHROPIC_API_KEY` (ou `openai` + `OPENAI_API_KEY`), puis `python -m evals.run` pour mesurer.
- **n8n :** `docker compose --profile n8n up -d`, importer `n8n/workflow_outbound.json`, activer le workflow, puis `SENDER=webhook`.
- **WhatsApp réel :** compte Meta Business, URL du webhook `https://votre-domaine/webhook`, `VERIFY_TOKEN` et `APP_SECRET` dans `.env`.

## Décisions de conception
- **Le téléphone n'est jamais un paramètre d'outil** : il vient du webhook authentifié, pas du modèle → pas d'accès aux données d'un autre client, même en cas d'injection de prompt.
- **La date du jour est injectée dans le prompt** (le modèle ne la connaît pas) → « demain », « lundi » deviennent fiables.
- **Les règles métier vivent dans le code, pas dans le prompt** : nom requis avant réservation, 2 RDV max, pas de créneau passé, index unique contre la double réservation. Le prompt guide, le code garantit.
- **Boucle d'outils bornée** (5 tours) et **repli sur un humain** si le LLM échoue.
- **Idempotence** (Meta peut livrer deux fois), **limite de débit** par numéro, **numéros masqués dans les logs**, échec d'envoi sans effet sur la réponse 200 du webhook.
- Le webhook ne dépend pas de FastAPI : la logique (`service.py`) est testable sans serveur.

## Limites connues
Démo : un seul calendrier, pas de fuseaux multiples, mémoire de conversation = 12 derniers messages, SQLite (pour de la prod : PostgreSQL), pas de file d'attente (pour du volume : traitement asynchrone). Non testé avec un vrai compte WhatsApp ni une vraie clé LLM.

## ملخص بالعربية
وكيل ذكاء اصطناعي يستقبل رسائل واتساب عبر webhook، يفهم الطلب بنموذج لغوي (Claude/OpenAI) مع استدعاء الأدوات، يحجز المواعيد ويحدّث قاعدة عملاء صغيرة، ويحوّل المحادثة إلى موظف عند الحاجة عبر n8n. فيه اختبارات وتقييم وDocker.
