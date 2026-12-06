"""Canaux de sortie : comment la réponse de l'agent part vers le client."""
import logging

from .llm import http_post_json

log = logging.getLogger("sender")


class OutboxSender:
    """Mode démo : la réponse reste dans la table `outbox` (consultable via /admin)."""
    def send(self, to: str, text: str, escalated: bool = False, reason: str = "") -> None:
        return None


class WebhookSender:
    """Envoie {to,text,escalated,reason} à un workflow n8n / Make (webhook), qui s'occupe de WhatsApp, e-mail, etc."""
    def __init__(self, url: str, transport=http_post_json):
        self.url, self.transport = url, transport

    def send(self, to: str, text: str, escalated: bool = False, reason: str = "") -> None:
        self.transport(self.url, {}, {"to": to, "text": text, "escalated": escalated, "reason": reason}, 10, 1)


class WhatsAppCloudSender:
    """Envoi direct via l'API WhatsApp Cloud (Meta)."""
    def __init__(self, token: str, phone_number_id: str, transport=http_post_json):
        self.token, self.pid, self.transport = token, phone_number_id, transport

    def send(self, to: str, text: str, escalated: bool = False, reason: str = "") -> None:
        self.transport(f"https://graph.facebook.com/v20.0/{self.pid}/messages",
                       {"Authorization": f"Bearer {self.token}"},
                       {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}, 10, 1)


def make_sender(cfg):
    if cfg.sender == "webhook" and cfg.n8n_outbound_url:
        return WebhookSender(cfg.n8n_outbound_url)
    if cfg.sender == "whatsapp" and cfg.whatsapp_token and cfg.whatsapp_phone_number_id:
        return WhatsAppCloudSender(cfg.whatsapp_token, cfg.whatsapp_phone_number_id)
    return OutboxSender()
