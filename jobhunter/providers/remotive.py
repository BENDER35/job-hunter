"""Proveedor Remotive (API pública de empleo remoto)."""

from __future__ import annotations

from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


class RemotiveProvider(JobProvider):
    name = "remotive"
    API = "https://remotive.com/api/remote-jobs"

    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        data = self.http.get_json(
            self.API,
            params={"search": keyword, "limit": max(1, limit)},
            use_cache=True,
        )
        if not isinstance(data, dict):
            return []
        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            title = str(item.get("title") or "")
            description = str(item.get("description") or "")
            tags = " ".join(str(tag) for tag in item.get("tags") or [])
            job_location = str(item.get("candidate_required_location") or "")
            if not keyword_matches(f"{title} {description} {tags}", keyword):
                continue
            if not location_matches(job_location, location, remote=True):
                continue
            offers.append(
                JobOffer(
                    source=self.name,
                    title=title,
                    company=str(item.get("company_name") or ""),
                    url=str(item.get("url") or ""),
                    location=job_location or "Remote",
                    description=strip_html(description),
                    posted_at=str(item.get("publication_date") or ""),
                    remote=True,
                    application_url=str(item.get("url") or ""),
                )
            )
            if len(offers) >= limit:
                break
        return offers
