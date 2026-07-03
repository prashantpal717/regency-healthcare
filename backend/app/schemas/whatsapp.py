"""Pydantic transport contracts for the Meta WhatsApp Cloud API webhook.

Phase 1 scope only: enough structure to safely pull the fields the webhook
foundation actually consumes — inbound message text/type/sender, and
outbound delivery-status updates — out of Meta's deeply-nested
``entry[].changes[].value`` webhook shape.

Every model uses ``extra="ignore"``: Meta's webhook payload is external,
versioned independently of this codebase, and not validated strictly — a new
field or sub-object we don't parse yet must never 422 the webhook (Meta
disables a webhook subscription after repeated non-2xx responses).

Reference: https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Permissive(BaseModel):
    """Base for every Meta-payload model: ignore unknown fields, never 422."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class WhatsAppTextBody(_Permissive):
    body: str = ""


class WhatsAppButtonReply(_Permissive):
    """Reused, deliberately loose, across three different Meta payload shapes.

    ``id``/``title`` populate for an ad-hoc Interactive Reply/List Button tap
    (``message.interactive.button_reply`` / ``.list_reply``). ``text``
    populates instead for a Quick-Reply-button tap on an approved Template
    message (``message.button``) — the shape Phase 3's no-show check uses,
    since template buttons (unlike ad-hoc Interactive messages) work outside
    Meta's 24h customer-service session window.
    """

    id: str = ""
    title: str = ""
    text: str = ""


class WhatsAppInteractive(_Permissive):
    type: str = ""
    button_reply: WhatsAppButtonReply | None = None
    list_reply: WhatsAppButtonReply | None = None


class WhatsAppInboundMessage(_Permissive):
    """One element of ``value.messages[]`` — an inbound message from a contact."""

    id: str
    from_: str = Field(alias="from")
    timestamp: str = ""
    type: str = "unknown"
    text: WhatsAppTextBody | None = None
    button: WhatsAppButtonReply | None = None
    interactive: WhatsAppInteractive | None = None

    def extract_text(self) -> str | None:
        """Best-effort human-readable text, whatever the message sub-type.

        Phase 1 just needs something to log; Phase 3/4 (no-show Yes/No
        buttons, Aria conversational adapter) reuse this so they don't
        re-derive the same text/button/interactive fallback chain.
        """
        if self.text is not None and self.text.body:
            return self.text.body
        if self.button is not None:
            if self.button.text:
                return self.button.text
            if self.button.title:
                return self.button.title
        if self.interactive is not None:
            reply = self.interactive.button_reply or self.interactive.list_reply
            if reply is not None and reply.title:
                return reply.title
        return None


class WhatsAppStatusError(_Permissive):
    code: int | None = None
    title: str | None = None


class WhatsAppStatus(_Permissive):
    """One element of ``value.statuses[]`` — an outbound delivery-status update."""

    id: str
    status: str
    timestamp: str = ""
    recipient_id: str = ""
    errors: list[WhatsAppStatusError] = Field(default_factory=list)


class WhatsAppProfile(_Permissive):
    """Meta ``contacts[].profile`` — carries the sender's WhatsApp display name.

    Used by the booking flow to pre-fill the patient name with zero typing.
    """

    name: str = ""


class WhatsAppContact(_Permissive):
    wa_id: str = ""
    profile: WhatsAppProfile | None = None


class WhatsAppValue(_Permissive):
    messaging_product: str = "whatsapp"
    contacts: list[WhatsAppContact] = Field(default_factory=list)
    messages: list[WhatsAppInboundMessage] = Field(default_factory=list)
    statuses: list[WhatsAppStatus] = Field(default_factory=list)


class WhatsAppChange(_Permissive):
    value: WhatsAppValue
    field: str = ""


class WhatsAppEntry(_Permissive):
    id: str = ""
    changes: list[WhatsAppChange] = Field(default_factory=list)


class WhatsAppWebhookPayload(_Permissive):
    """Top-level body of every ``POST /api/whatsapp/webhook`` call."""

    object: str = ""
    entry: list[WhatsAppEntry] = Field(default_factory=list)
