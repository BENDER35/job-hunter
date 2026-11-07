"""Proveedor Adzuna (requiere app_id y app_key gratuitos)."""

from __future__ import annotations

import logging

from ..config import AdzunaConfig
from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


class AdzunaProvider(JobProvider):
    name = "adzuna"

    def __init__(self, http: HttpClient, config: AdzunaConfig) -> None:
        self.http = http
        self.config = config
        self.logger = logging.getLogger(__name__)

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        if not (self.config.app_id and self.config.app_key):
            self.logger.warning("Adzuna omitido: faltan app_id/app_key.")
            return []

        url = f"https://api.adzuna.com/v1/api/jobs/{self.config.country}/search/1"
        data = self.http.get_json(
            url,
            params={
                "app_id": self.config.app_id,
                "app_key": self.config.app_key,
                "what": keyword,
                "where": location or None,
                "results_per_page": min(limit, self.config.results_per_page),
                "content-type": "application/json",
            },
            use_cache=True,
        )
        if not isinstance(data, dict):
            return []

        offers: list[JobOffer] = []
        for item in data.get("results") or []:
            title = str(item.get("title") or "")
            description = str(item.get("description") or "")
            job_location = str((item.get("location") or {}).get("display_name") or "")
            company = str((item.get("company") or {}).get("display_name") or "")
            if not keyword_matches(f"{title} {description}", keyword):
                continue
            if not location_matches(job_location, location):
                continue
            offers.append(
                JobOffer(
                    source=self.name,
                    title=title,
                    company=company,
                    url=str(item.get("redirect_url") or ""),
                    location=job_location,
                    description=strip_html(description),
                    posted_at=str(item.get("created") or ""),
                    application_url=str(item.get("redirect_url") or ""),
                )

            )
            if len(offers) >= limit:
                break
        return offers
