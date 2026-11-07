"""Proveedor Himalayas (API pública de empleo remoto)."""

from __future__ import annotations

from datetime import UTC, datetime

from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


class HimalayasProvider(JobProvider):
    name = "himalayas"
    API = "https://himalayas.app/jobs/api"

    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        data = self.http.get_json(
            self.API,
            params={"limit": max(1, min(limit, 100))},
            use_cache=True,
        )
        if not isinstance(data, dict):
            return []
        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            title = str(item.get("title") or "")
            description = str(item.get("description") or "")
            categories = " ".join(str(cat) for cat in item.get("categories") or [])
            locations = item.get("locationRestrictions") or []
            job_location = ", ".join(str(loc) for loc in locations)
            if not keyword_matches(f"{title} {description} {categories}", keyword):
                continue
            if not location_matches(job_location, location, remote=True):
                continue
            posted_at = item.get("pubDate")
            if isinstance(posted_at, (int, float)):
                posted_at = datetime.fromtimestamp(posted_at, tz=UTC).isoformat()
            offers.append(
                JobOffer(
                    source=self.name,
                    title=title,
                    company=str(item.get("companyName") or ""),
                    url=str(item.get("applicationLink") or item.get("guid") or ""),
                    location=job_location or "Remote",
                    description=strip_html(description),
                    posted_at=str(posted_at or ""),
                    remote=True,
                    application_url=str(item.get("applicationLink") or item.get("guid") or ""),
                    metadata={"company_slug": item.get("companySlug")},
                )
            )
            if len(offers) >= limit:
                break
        return offers
