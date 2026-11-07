"""Proveedor Jooble (requiere api_key)."""

from __future__ import annotations

import logging

from ..config import JoobleConfig
from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


class JoobleProvider(JobProvider):
    name = "jooble"

    def __init__(self, http: HttpClient, config: JoobleConfig) -> None:
        self.http = http
        self.config = config
        self.logger = logging.getLogger(__name__)

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        if not self.config.api_key:
            self.logger.warning("Jooble omitido: falta api_key.")
            return []

        url = f"https://jooble.org/api/{self.config.api_key}"
        data = self.http.post_json(
            url,
            {
                "keywords": keyword,
                "location": location or "",
                "page": "1",
            },
        )
        if not isinstance(data, dict):
            return []

        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            title = str(item.get("title") or "")
            snippet = str(item.get("snippet") or "")
            job_location = str(item.get("location") or "")
            if not keyword_matches(f"{title} {snippet}", keyword):
                continue
            if not location_matches(job_location, location):
                continue
            offers.append(
                JobOffer(
                    source=self.name,
                    title=title,
                    company=str(item.get("company") or ""),
                    url=str(item.get("link") or ""),
                    location=job_location,
                    description=strip_html(snippet),
                    posted_at=str(item.get("updated") or ""),
                    application_url=str(item.get("link") or ""),
                )
            )
            if len(offers) >= limit:
                break
        return offers
