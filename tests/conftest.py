import pytest
from datetime import datetime
from app.config import TUNIS
from app.db import DB
from app.agent import Agent
from app.mock_llm import MockLLM

PHONE = "+21655123456"


@pytest.fixture
def clock():
    # lundi 7 décembre 2026, 10:00 (heure de Tunis)
    return lambda: datetime(2026, 12, 7, 10, 0, tzinfo=TUNIS)


@pytest.fixture
def db():
    return DB(":memory:")


@pytest.fixture
def agent(db, clock):
    return Agent(db, MockLLM(), open("prompts/system_fr.md", encoding="utf-8").read(), now_fn=clock)
