"""Resolución del dominio real de una empresa a partir de una oferta.

Orden de intentos:
1. ``company_domain`` que ya traiga el proveedor.
2. URL de la oferta si no es un portal de empleo.
3. Mapa manual ``search.company_domains``.
4. Enlaces externos de la página de la oferta.
5. SerpAPI (si está configurado).
6. Heurística de dominios habituales, con verificación por título/nombre.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .config import Config
from .extract import company_name_from_html
from .http import HttpClient
from .models import JobOffer
from .providers.serpapi import SerpApiProvider
from .utils import (
    canonical_url,
    clean_text,
    host_of,
    is_http_url,
    normalize_company_key,
    registered_domain,
)

LOGGER = logging.getLogger(__name__)

LEGAL_SUFFIXES = {
    "inc",
    "llc",
    "ltd",
    "limited",
    "gmbh",
    "sl",
    "sa",
    "sas",
    "bv",
    "nv",
    "ag",
    "corp",
    "corporation",
    "company",
    "co",
    "group",
    "holding",
    "holdings",
    "solutions",
    "technologies",
    "technology",
    "labs",
    "lab",
    "software",
    "systems",
    "global",
    "international",
    "services",
    "consulting",
}
STOPWORDS = {"the", "and", "of", "for", "de", "la", "el", "los", "las", "y", "a", "en"}
NON_COMPANY_DOMAINS = {
    "schema.org",
    "w3.org",
    "google.com",
    "gstatic.com",
    "googleusercontent.com",
    "youtube-nocookie.com",
    "wordpress.org",
    "cloudflare.com",
    "amazonaws.com",
    "gmail.com",
}
SOCIAL_DOMAINS = {
    "linkedin.com",
    "facebook.com",
    "twitter.com",
    "x.com",
    "instagram.com",
    "youtube.com",
    "tiktok.com",
    "xing.com",
    "glassdoor.com",
    "glassdoor.es",
    "indeed.com",
    "infojobs.net",
    "github.com",
    "medium.com",
}


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _tokens(value: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", _normalize(value))
        if len(token) > 1 and token not in STOPWORDS
    ]


class DomainResolver:
    def __init__(
        self,
        config: Config,
        http: HttpClient,
        *,
        serpapi: SerpApiProvider | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.config = config
        self.http = http
        self.serpapi = serpapi
        self.logger = logger or LOGGER
        self._cache: dict[str, str | None] = {}
        self.job_boards = {item.lower() for item in config.search.job_board_domains}
        self.excluded = {item.lower() for item in config.filters.exclude_domains}
        self.manual = {
            normalize_company_key(key): value for key, value in config.search.company_domains.items()
        }

    def resolve(self, offer: JobOffer) -> str | None:
        if offer.company_domain:
            return registered_domain(offer.company_domain)

        host = host_of(offer.url)
        if host and not self._is_job_board(host):
            return registered_domain(host)

        key = normalize_company_key(offer.company)
        if key in self.manual:
            return registered_domain(self.manual[key])
        if key in self._cache:
            return self._cache[key]

        domain = self._from_offer_page(offer)
        if not domain and self.serpapi is not None:
            domain = self.serpapi.find_company_domain(offer.company)
        if not domain and self.config.search.try_domain_guesses:
            domain = self._from_guess(offer.company)

        self._cache[key] = domain
        if domain:
            self.logger.info("Dominio resuelto para %s: %s", offer.company or "?", domain)
        else:
            self.logger.info(
                "No se pudo resolver el dominio de %s; se marcará para candidatura manual.",
                offer.company or offer.url,
            )
        return domain

    # ------------------------------------------------------------------

    def _is_job_board(self, domain_or_host: str) -> bool:
        host = host_of(domain_or_host) or domain_or_host.lower()
        registered = registered_domain(host)
        return any(
            host == item or host.endswith(f".{item}") or registered == item
            for item in self.job_boards | self.excluded
        )

    def _from_offer_page(self, offer: JobOffer) -> str | None:
        if not self.config.search.resolve_from_offer_page or not is_http_url(offer.url):
            return None
        html = self.http.get(offer.url)
        if not html:
            return None
        soup = BeautifulSoup(html, "html.parser")
        company_tokens = set(_tokens(offer.company))
        best: tuple[int, str] | None = None

        for tag in soup.find_all("a", href=True):
            target = canonical_url(urljoin(offer.url, str(tag.get("href", ""))))
            if not is_http_url(target) or target == canonical_url(offer.url):
                continue
            domain = registered_domain(target)
            if not domain or self._is_job_board(domain):
                continue
            text = clean_text(tag.get_text(" ", strip=True))
            haystack = f"{text} {target}".lower()
            score = 0
            if any(word in haystack for word in ("careers", "jobs", "empleo", "trabaja")):
                score += 2
            if any(word in haystack for word in ("website", "web", "company", "empresa", "about")):
                score += 1
            if company_tokens & set(_tokens(text)) or company_tokens & set(_tokens(domain)):
                score += 3
            if score >= 2 and (best is None or score > best[0]):
                best = (score, domain)

        # JSON-LD Organization.url / sameAs
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            raw = script.string or ""
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            stack = [data]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
                elif isinstance(item, str) and is_http_url(item):
                    domain = registered_domain(item)
                    if (
                        domain
                        and not self._is_job_board(domain)
                        and domain not in SOCIAL_DOMAINS
                        and domain not in NON_COMPANY_DOMAINS
                    ):
                        return domain

        return best[1] if best else None

    def _from_guess(self, company: str) -> str | None:
        tokens = [token for token in _tokens(company) if token not in LEGAL_SUFFIXES]
        if not tokens or len("".join(tokens)) < 3:
            return None
        compact = "".join(tokens)
        hyphenated = "-".join(tokens)
        candidates: list[str] = []
        for suffix in self.config.search.domain_guesses[: self.config.search.max_domain_guesses]:
            candidates.append(f"https://{compact}{suffix}")
            if hyphenated != compact:
                candidates.append(f"https://{hyphenated}{suffix}")
        seen: set[str] = set()
        for url in candidates:
            if url in seen:
                continue
            seen.add(url)
            html = self.http.get(url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")
            page_name = company_name_from_html(soup, fallback=url)
            page_tokens = set(_tokens(page_name))
            company_tokens = set(tokens)
            normalized_company = _normalize(company)
            normalized_page = _normalize(page_name)
            if (
                company_tokens & page_tokens
                or normalized_company in normalized_page
                or normalized_page in normalized_company
            ):
                return registered_domain(url)
        return None
