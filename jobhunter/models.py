"""Modelos de datos compartidos por los módulos de Job Hunter."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class JobOffer:
    """Una oferta de empleo o una empresa del mercado oculto.

    ``kind`` distingue entre una oferta concreta (``job``) y una empresa que
    merece una candidatura espontánea (``company``).
    """

    source: str
    title: str
    company: str
    url: str
    location: str = ""
    description: str = ""
    posted_at: str = ""
    remote: bool = False
    kind: str = "job"
    company_domain: str | None = None
    application_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_company(self) -> bool:
        return self.kind == "company"


@dataclass(slots=True)
class Contact:
    """Un email de contacto encontrado en una web corporativa."""

    email: str
    source_url: str
    score: int = 0
    page_type: str = ""


@dataclass(slots=True)
class SendResult:
    """Resultado de un intento de envío."""

    email: str
    status: str  # enviado | simulado | fallido | omitido
    success: bool
    message_id: str = ""
    error: str = ""

    @property
    def delivered(self) -> bool:
        return self.status == "enviado"


@dataclass(slots=True)
class RunStats:
    """Contadores de una ejecución."""

    offers_found: int = 0
    targets_found: int = 0
    companies_analyzed: int = 0
    contacts_found: int = 0
    sent: int = 0
    simulated: int = 0
    failed: int = 0
    skipped: int = 0
    suppressed: int = 0
    no_email: int = 0
    manual_apply: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "offers_found": self.offers_found,
            "targets_found": self.targets_found,
            "companies_analyzed": self.companies_analyzed,
            "contacts_found": self.contacts_found,
            "sent": self.sent,
            "simulated": self.simulated,
            "failed": self.failed,
            "skipped": self.skipped,
            "suppressed": self.suppressed,
            "no_email": self.no_email,
            "manual_apply": self.manual_apply,
        }
