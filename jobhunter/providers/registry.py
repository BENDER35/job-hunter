"""Construcción de proveedores a partir de la configuración."""

from __future__ import annotations

import logging
from typing import Any

from ..config import Config
from ..http import HttpClient
from .adzuna import AdzunaProvider
from .arbeitnow import ArbeitnowProvider
from .ats import AtsProvider
from .base import JobProvider
from .himalayas import HimalayasProvider
from .jooble import JoobleProvider
from .remotive import RemotiveProvider
from .serpapi import SerpApiProvider

LOGGER = logging.getLogger(__name__)


def build_providers(config: Config, http: HttpClient) -> list[JobProvider]:
    providers: list[JobProvider] = []
    cfg = config.search.providers

    if cfg.arbeitnow:
        providers.append(ArbeitnowProvider(http))
    if cfg.remotive:
        providers.append(RemotiveProvider(http))
    if cfg.himalayas:
        providers.append(HimalayasProvider(http))
    if cfg.adzuna.enabled:
        if cfg.adzuna.app_id and cfg.adzuna.app_key:
            providers.append(AdzunaProvider(http, cfg.adzuna))
        else:
            LOGGER.warning("Adzuna activado sin credenciales: se omite.")
    if cfg.jooble.enabled:
        if cfg.jooble.api_key:
            providers.append(JoobleProvider(http, cfg.jooble))
        else:
            LOGGER.warning("Jooble activado sin api_key: se omite.")
    if cfg.ats.enabled and cfg.ats.companies:
        providers.append(AtsProvider(http, cfg.ats.companies))
    if cfg.serpapi.enabled:
        if cfg.serpapi.api_key:
            providers.append(
                SerpApiProvider(
                    http,
                    cfg.serpapi,
                    job_board_domains=config.search.job_board_domains,
                    exclude_domains=config.filters.exclude_domains,
                )
            )
        else:
            LOGGER.warning("SerpAPI activado sin api_key: se omite.")

    LOGGER.info("Proveedores activos: %s", ", ".join(provider.name for provider in providers) or "ninguno")
    return providers


def provider_status(config: Config) -> list[dict[str, Any]]:
    """Estado legible de cada proveedor para ``--list-providers``."""

    cfg = config.search.providers
    return [
        {
            "name": "arbeitnow",
            "enabled": cfg.arbeitnow,
            "available": True,
            "detail": "API pública sin clave",
        },
        {
            "name": "remotive",
            "enabled": cfg.remotive,
            "available": True,
            "detail": "API pública sin clave",
        },
        {
            "name": "himalayas",
            "enabled": cfg.himalayas,
            "available": True,
            "detail": "API pública sin clave",
        },
        {
            "name": "adzuna",
            "enabled": cfg.adzuna.enabled,
            "available": bool(cfg.adzuna.app_id and cfg.adzuna.app_key),
            "detail": "requiere app_id y app_key",
        },
        {
            "name": "jooble",
            "enabled": cfg.jooble.enabled,
            "available": bool(cfg.jooble.api_key),
            "detail": "requiere api_key",
        },
        {
            "name": "ats",
            "enabled": cfg.ats.enabled,
            "available": bool(cfg.ats.companies),
            "detail": f"{len(cfg.ats.companies)} empresa(s) configurada(s)",
        },
        {
            "name": "serpapi",
            "enabled": cfg.serpapi.enabled,
            "available": bool(cfg.serpapi.api_key),
            "detail": "búsqueda web legal; requiere api_key",
        },
    ]
