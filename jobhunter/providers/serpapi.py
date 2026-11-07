"""Búsqueda web legal y estructurada mediante SerpAPI (opcional).

Sustituye el scraping directo de Google. Requiere una clave de SerpAPI.
"""

from __future__ import annotations

import logging
import re

from ..config import SerpApiConfig
from ..http import HttpClient
from ..models import JobOffer
from ..utils import clean_text, host_of, is_http_url, registered_domain
from .base import JobProvider


class SerpApiProvider(JobProvider):
    name = "serpapi"
    API = "https://serpapi.com/search.json"

    def __init__(
        self,
        http: HttpClient,
        config: SerpApiConfig,
        *,
        job_board_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
    ) -> None:
        self.http = http
        self.config = config
        self.logger = logging.getLogger(__name__)
        self.job_board_domains = {item.lower() for item in (job_board_domains or [])}
        self.exclude_domains = {item.lower() for item in (exclude_domains or [])}
        self._domain_cache: dict[str, str | None] = {}

    def _organic(self, query: str, limit: int) -> list[dict]:
        if not self.config.api_key:
            return []
        data = self.http.get_json(
            self.API,
            params={
                "engine": "google",
                "q": query,
                "api_key": self.config.api_key,
                "num": max(1, min(limit, 100)),
                "hl": self.config.language,
                "gl": self.config.country,
            },
            use_cache=True,
        )
        if not isinstance(data, dict):
            return []
        if data.get("error"):
            self.logger.warning("SerpAPI: %s", data.get("error"))
            return []
        return [item for item in data.get("organic_results") or [] if isinstance(item, dict)]

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        location_clause = f' "{location}"' if location else ""
        sites = " OR ".join(
            f"site:{domain}"
            for domain in (
                "jobs.lever.co",
                "boards.greenhouse.io",
                "jobs.ashbyhq.com",
                "apply.workable.com",
                "jobs.personio.de",
            )
        )
        query = f'"{keyword}"{location_clause} ({sites})'
        offers: list[JobOffer] = []
        for result in self._organic(query, limit):
            link = str(result.get("link") or "")
            if not is_http_url(link):
                continue
            title = clean_text(str(result.get("title") or ""))
            snippet = clean_text(str(result.get("snippet") or ""))
            company = self._company_from_title(title) or registered_domain(link)
            host = host_of(link)
            domain = None if self._is_job_board(host) else registered_domain(link)
            offers.append(
                JobOffer(
                    source=self.name,
                    title=title,
                    company=company,
                    url=link,
                    location=location,
                    description=snippet,
                    remote="remote" in f"{title} {snippet}".lower(),
                    application_url=link,
                    company_domain=domain,
                )
            )
            if len(offers) >= limit:
                break
        return offers

    def search_hidden_market(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        location_clause = f' "{location}"' if location else ""
        exclusions = " ".join(
            f"-site:{domain}"
            for domain in sorted(
                {
                    "linkedin.com",
                    "infojobs.net",
                    "indeed.com",
                    "glassdoor.com",
                    "glassdoor.es",
                    "talent.com",
                    "jooble.org",
                    "adzuna.com",
                }
                | self.exclude_domains
            )
        )
        query = (
            f'"{keyword}"{location_clause} '
            '("trabaja con nosotros" OR "careers" OR "contact") '
            f"{exclusions}"
        )
        offers: list[JobOffer] = []
        seen: set[str] = set()
        for result in self._organic(query, limit):
            link = str(result.get("link") or "")
            if not is_http_url(link):
                continue
            domain = registered_domain(link)
            if not domain or domain in seen or self._is_job_board(domain) or domain in self.exclude_domains:
                continue
            seen.add(domain)
            title = clean_text(str(result.get("title") or ""))
            snippet = clean_text(str(result.get("snippet") or ""))
            offers.append(
                JobOffer(
                    source=f"{self.name}:hidden-market",
                    title=title,
                    company=self._company_from_title(title) or domain,
                    url=link,
                    location=location,
                    description=snippet,
                    kind="company",
                    company_domain=domain,
                )
            )
            if len(offers) >= limit:
                break
        return offers

    def find_company_domain(self, company: str) -> str | None:
        key = clean_text(company).lower()
        if not key:
            return None
        if key in self._domain_cache:
            return self._domain_cache[key]
        if not self.config.api_key:
            self._domain_cache[key] = None
            return None

        exclusions = " ".join(f"-site:{domain}" for domain in sorted(self.job_board_domains)[:12])
        query = f'"{company}" sitio oficial {exclusions}'.strip()
        for result in self._organic(query, 5):
            link = str(result.get("link") or "")
            if not is_http_url(link):
                continue
            domain = registered_domain(link)
            if not domain or self._is_job_board(domain) or domain in self.exclude_domains:
                continue
            self._domain_cache[key] = domain
            return domain
        self._domain_cache[key] = None
        return None

    def _is_job_board(self, domain_or_host: str) -> bool:
        host = host_of(domain_or_host) or domain_or_host.lower()
        registered = registered_domain(host)
        return any(
            host == item or host.endswith(f".{item}") or registered == item
            for item in self.job_board_domains
        )

    @staticmethod
    def _company_from_title(title: str) -> str:
        if not title:
            return ""
        cleaned = re.split(r"\s+[|·•—–]\s+", title)[0]
        if " at " in cleaned.lower():
            cleaned = re.split(r"\s+at\s+", cleaned, flags=re.IGNORECASE)[-1]
        elif " - " in cleaned:
            cleaned = cleaned.rsplit(" - ", 1)[-1]
        cleaned = re.sub(
            r"\b(jobs?|careers?|hiring|vacancy|empleo|oferta|remote|remoto)\b",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        return clean_text(cleaned).strip(" -|·•—–")
