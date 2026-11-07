"""Interfaz común de proveedores y filtros de texto."""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod

from ..models import JobOffer


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def keyword_matches(text: str, keyword: str) -> bool:
    """Comprueba que todas las palabras relevantes de la keyword aparezcan."""

    normalized_text = _normalize(text or "")
    tokens = [token for token in re.split(r"\W+", _normalize(keyword)) if len(token) > 1]
    return all(token in normalized_text for token in tokens) if tokens else True


def location_matches(offer_location: str, requested: str, *, remote: bool = False) -> bool:
    """Acepta coincidencia por texto, remoto o ausencia de ubicación."""

    if not requested:
        return True
    if not offer_location:
        return True
    if remote and remote_matches(offer_location):
        return True
    requested_norm = _normalize(requested)
    offer_norm = _normalize(offer_location)
    if requested_norm in offer_norm or offer_norm in requested_norm:
        return True
    # "España" vs "Spain", "Madrid" vs "Madrid, Spain"
    aliases = {
        "espana": "spain",
        "spain": "espana",
        "reino unido": "united kingdom",
        "united kingdom": "reino unido",
        "estados unidos": "united states",
        "united states": "estados unidos",
        "alemania": "germany",
        "germany": "alemania",
        "francia": "france",
        "france": "francia",
    }
    for source, target in aliases.items():
        if source in requested_norm and target in offer_norm:
            return True
    return False


def remote_matches(value: str) -> bool:
    normalized = _normalize(value)
    return any(token in normalized for token in ("remote", "remoto", "anywhere", "worldwide", "global"))


class JobProvider(ABC):
    """Contrato mínimo de un proveedor."""

    name: str = "base"

    @abstractmethod
    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        """Devuelve ofertas que encajan con la keyword y ubicación."""
