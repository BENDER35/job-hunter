"""Proveedor Arbeitnow (API pública, sin clave)."""

from __future__ import annotations

from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


class ArbeitnowProvider(JobProvider):
    name = "arbeitnow"
    API = "https://www.arbeitnow.com/api/job-board-api"

    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        offers: list[JobOffer] = []
        for page in range(1, 4):
            data = self.http.get_json(self.API, params={"page": page}, use_cache=True)
            if not isinstance(data, dict):
                break
            batch = data.get("data") or []
            if not batch:
                break
            for item in batch:
                title = str(item.get("title") or "")
                description = str(item.get("description") or "")
                tags = " ".join(str(tag) for tag in item.get("tags") or [])
                offer_location = str(item.get("location") or "")
                remote = bool(item.get("remote"))
                if not keyword_matches(f"{title} {description} {tags}", keyword):
                    continue
                if not location_matches(offer_location, location, remote=remote):
                    continue
                offers.append(
                    JobOffer(
                        source=self.name,
                        title=title,
                        company=str(item.get("company_name") or ""),
                        url=str(item.get("url") or ""),
                        location=offer_location,
                        description=strip_html(description),
                        posted_at=str(item.get("created_at") or ""),
                        remote=remote,
                        application_url=str(item.get("url") or ""),
                    )
                )
                if len(offers) >= limit:
                    return offers
            if len(batch) < 20:  # última página aproximada
                break
        return offers
