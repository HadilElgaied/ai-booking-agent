"""API FastAPI : fine couche HTTP au-dessus de `Service`."""
import hmac
import logging
import os

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .agent import Agent
from .config import Config
from .db import DB
from .llm import make_llm
from .senders import make_sender
from .service import Service

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))


class SimulateIn(BaseModel):
    phone: str = Field(min_length=6, max_length=20, pattern=r"^\+?\d+$")
    text: str = Field(min_length=1, max_length=1000)


def build_service(cfg: Config, llm=None, sender=None) -> Service:
    db = DB(cfg.db_path)
    with open(cfg.system_prompt_path, encoding="utf-8") as f:
        prompt = f.read()
    agent = Agent(db, llm or make_llm(cfg), prompt)
    return Service(db, agent, sender or make_sender(cfg), cfg.app_secret, cfg.verify_token, cfg.rate_limit_per_10min)


def create_app(cfg: Config | None = None, service: Service | None = None) -> FastAPI:
    cfg = cfg or Config.from_env()
    svc = service or build_service(cfg)
    app = FastAPI(title="AI Booking Agent", version="1.0.0")

    def admin(token: str | None):
        if not cfg.admin_token or not token or not hmac.compare_digest(token, cfg.admin_token):
            raise HTTPException(status_code=401, detail="Non autorisé")

    @app.get("/health")
    def health():
        return {"status": "ok", "llm": getattr(svc.agent.llm, "name", "?")}

    @app.get("/webhook")
    def webhook_verify(mode: str | None = Query(None, alias="hub.mode"),
                       token: str | None = Query(None, alias="hub.verify_token"),
                       challenge: str | None = Query(None, alias="hub.challenge")):
        res = svc.verify_handshake(mode, token, challenge)
        if res is None:
            raise HTTPException(status_code=403, detail="Vérification refusée")
        return PlainTextResponse(res)

    @app.post("/webhook")
    async def webhook(request: Request, x_hub_signature_256: str | None = Header(None)):
        body = await request.body()  # corps BRUT : la signature se calcule dessus
        status, data = svc.handle_webhook(body, x_hub_signature_256)
        return JSONResponse(data, status_code=status)

    if cfg.enable_simulate:
        @app.post("/simulate")
        def simulate(body: SimulateIn):
            """Dev : envoie un message comme s'il venait de WhatsApp et renvoie la réponse + les outils appelés."""
            return svc.handle_message(body.phone, body.text)

    @app.get("/admin/appointments")
    def appointments(x_admin_token: str | None = Header(None)):
        admin(x_admin_token)
        return svc.db.query("SELECT a.id, a.slot_start, a.reason, a.status, a.phone, c.name FROM appointments a "
                            "LEFT JOIN contacts c ON c.phone=a.phone ORDER BY a.slot_start")

    @app.get("/admin/escalations")
    def escalations(x_admin_token: str | None = Header(None)):
        admin(x_admin_token)
        return svc.db.query("SELECT phone, reason, updated_at FROM conversations WHERE status='human' ORDER BY updated_at DESC")

    return app


def get_app() -> FastAPI:  # uvicorn app.main:get_app --factory
    return create_app()
