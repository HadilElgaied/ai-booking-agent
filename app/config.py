"""Configuration lue depuis les variables d'environnement (voir .env.example)."""
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

TUNIS = timezone(timedelta(hours=1))  # Africa/Tunis : UTC+1 toute l'année


def now_tunis() -> datetime:
    return datetime.now(TUNIS)


@dataclass
class Config:
    llm_provider: str = "mock"            # mock | anthropic | openai
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    db_path: str = "data/agent.db"
    app_secret: str = ""                  # secret de signature du webhook (WhatsApp : "App Secret")
    verify_token: str = "change-me"       # handshake GET /webhook
    admin_token: str = ""                 # protège /admin/* (vide = désactivé)
    enable_simulate: bool = False         # active POST /simulate (dev uniquement)
    sender: str = "outbox"                # outbox | webhook | whatsapp
    n8n_outbound_url: str = ""
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    rate_limit_per_10min: int = 20
    system_prompt_path: str = "prompts/system_fr.md"

    @classmethod
    def from_env(cls) -> "Config":
        e = os.environ.get
        return cls(
            llm_provider=e("LLM_PROVIDER", "mock").lower(),
            anthropic_api_key=e("ANTHROPIC_API_KEY", ""),
            anthropic_model=e("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
            openai_api_key=e("OPENAI_API_KEY", ""),
            openai_model=e("OPENAI_MODEL", "gpt-4o-mini"),
            db_path=e("DB_PATH", "data/agent.db"),
            app_secret=e("APP_SECRET", ""),
            verify_token=e("VERIFY_TOKEN", "change-me"),
            admin_token=e("ADMIN_TOKEN", ""),
            enable_simulate=e("ENABLE_SIMULATE", "false").lower() == "true",
            sender=e("SENDER", "outbox").lower(),
            n8n_outbound_url=e("N8N_OUTBOUND_URL", ""),
            whatsapp_token=e("WHATSAPP_TOKEN", ""),
            whatsapp_phone_number_id=e("WHATSAPP_PHONE_NUMBER_ID", ""),
            rate_limit_per_10min=int(e("RATE_LIMIT_PER_10MIN", "20")),
            system_prompt_path=e("SYSTEM_PROMPT_PATH", "prompts/system_fr.md"),
        )
