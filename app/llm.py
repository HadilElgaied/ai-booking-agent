"""Clients LLM interchangeables derrière une même interface.

Format interne des messages = blocs "à la Anthropic" :
  {"role": "user"|"assistant", "content": str | [ {type: text|tool_use|tool_result, ...} ]}
`complete()` renvoie : {"text": str, "tool_calls": [{id,name,input}], "assistant_content": [blocs]}.
Le transport HTTP est injectable (tests sans réseau, pas de clé API nécessaire).
"""
import json
import time
import urllib.error
import urllib.request

from .config import Config


class LLMError(Exception):
    pass


def http_post_json(url: str, headers: dict, body: dict, timeout: int = 30, retries: int = 2) -> dict:
    data = json.dumps(body).encode()
    req_headers = {"Content-Type": "application/json", **headers}
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last = LLMError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}")
            if e.code not in (429, 500, 502, 503, 529):
                raise last
        except (urllib.error.URLError, TimeoutError) as e:
            last = LLMError(f"Réseau : {e}")
        time.sleep(0.5 * (2 ** attempt))
    raise last


class AnthropicLLM:
    name = "anthropic"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, model: str, transport=http_post_json):
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY manquante.")
        self.api_key, self.model, self.transport = api_key, model, transport

    def complete(self, system: str, messages: list, tools: list) -> dict:
        body = {"model": self.model, "max_tokens": 800, "system": system, "messages": messages, "tools": tools}
        r = self.transport(self.URL, {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}, body)
        blocks = r.get("content")
        if not isinstance(blocks, list):
            raise LLMError(f"Réponse inattendue : {str(r)[:200]}")
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        calls = [{"id": b["id"], "name": b["name"], "input": b.get("input") or {}} for b in blocks if b.get("type") == "tool_use"]
        return {"text": text, "tool_calls": calls, "assistant_content": blocks}


class OpenAILLM:
    name = "openai"
    URL = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str, model: str, transport=http_post_json):
        if not api_key:
            raise LLMError("OPENAI_API_KEY manquante.")
        self.api_key, self.model, self.transport = api_key, model, transport

    @staticmethod
    def to_openai_messages(system: str, messages: list) -> list:
        out = [{"role": "system", "content": system}]
        for m in messages:
            c = m["content"]
            if isinstance(c, str):
                out.append({"role": m["role"], "content": c})
            elif m["role"] == "assistant":
                text = "".join(b.get("text", "") for b in c if b["type"] == "text")
                calls = [{"id": b["id"], "type": "function",
                          "function": {"name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)}}
                         for b in c if b["type"] == "tool_use"]
                msg = {"role": "assistant", "content": text or None}
                if calls:
                    msg["tool_calls"] = calls
                out.append(msg)
            else:  # user : résultats d'outils et/ou texte
                for b in c:
                    if b["type"] == "tool_result":
                        out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]})
                    elif b["type"] == "text":
                        out.append({"role": "user", "content": b["text"]})
        return out

    def complete(self, system: str, messages: list, tools: list) -> dict:
        body = {"model": self.model, "messages": self.to_openai_messages(system, messages),
                "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]}
        r = self.transport(self.URL, {"Authorization": f"Bearer {self.api_key}"}, body)
        try:
            msg = r["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"Réponse inattendue : {str(r)[:200]}")
        calls, blocks = [], []
        text = (msg.get("content") or "").strip()
        if text:
            blocks.append({"type": "text", "text": text})
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append({"id": tc["id"], "name": tc["function"]["name"], "input": args})
            blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"], "input": args})
        return {"text": text, "tool_calls": calls, "assistant_content": blocks}


def make_llm(cfg: Config):
    if cfg.llm_provider == "anthropic":
        return AnthropicLLM(cfg.anthropic_api_key, cfg.anthropic_model)
    if cfg.llm_provider == "openai":
        return OpenAILLM(cfg.openai_api_key, cfg.openai_model)
    from .mock_llm import MockLLM
    return MockLLM()
