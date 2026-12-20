"""Email delivery abstraction for verification, password reset, and invitations.

No SMTP or transactional email provider is configured by default. The default
`UnconfiguredEmailProvider` logs a sanitized warning (without recipients, raw
tokens, or links) and returns `delivered=False` so callers never falsely claim
an email was delivered.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailDeliveryResult:
    """Explicit outcome of an email dispatch attempt."""

    delivered: bool
    provider: str
    detail: str | None = None


@dataclass(frozen=True)
class EmailMessage:
    """Outbound transactional email payload."""

    recipient: str
    subject: str
    body_text: str
    template_code: str


class EmailProvider(Protocol):
    """Protocol implemented by SMTP, SES, Resend, or test mail adapters."""

    def send(self, message: EmailMessage) -> EmailDeliveryResult: ...


class UnconfiguredEmailProvider:
    """Safe default provider when no external mail service is wired up."""

    def send(self, message: EmailMessage) -> EmailDeliveryResult:
        # Never log recipient emails, raw tokens, or message bodies.
        logger.warning(
            "Email provider is not configured; skipping outbound message",
            extra={"template_code": message.template_code},
        )
        return EmailDeliveryResult(
            delivered=False,
            provider="unconfigured",
            detail="Email delivery provider is not configured",
        )


@dataclass
class CapturingEmailProvider:
    """In-memory provider for automated unit and integration tests."""

    sent: list[EmailMessage] = field(default_factory=list)

    def send(self, message: EmailMessage) -> EmailDeliveryResult:
        self.sent.append(message)
        return EmailDeliveryResult(delivered=True, provider="capturing")


_active_provider: EmailProvider = UnconfiguredEmailProvider()


def get_email_provider() -> EmailProvider:
    """Return the active email provider dependency."""
    return _active_provider


def set_email_provider(provider: EmailProvider) -> None:
    """Override the process email provider (used during startup or testing)."""
    global _active_provider
    _active_provider = provider
