"""Proveedor de ATS públicos: Greenhouse, Lever, Workable, Ashby y Personio."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import UTC, datetime

from ..config import AtsCompanyConfig
from ..http import HttpClient
from ..models import JobOffer
from ..utils import strip_html
from .base import JobProvider, keyword_matches, location_matches


def _ms_to_iso(value: object) -> str:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000.0, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    return str(value or "")


class AtsProvider(JobProvider):
    name = "ats"

    def __init__(self, http: HttpClient, companies: list[AtsCompanyConfig]) -> None:
        self.http = http
        self.companies = companies
        self.logger = logging.getLogger(__name__)

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        offers: list[JobOffer] = []
        for company in self.companies:
            try:
                batch = self._fetch_company(company)
            except Exception as exc:  # una empresa rota no debe tumbar el run
                self.logger.warning("ATS %s/%s falló: %s", company.ats, company.slug, exc)
                continue
            for offer in batch:
                text = f"{offer.title} {offer.description}"
                if not keyword_matches(text, keyword):
                    continue
                if not location_matches(offer.location, location, remote=offer.remote):
                    continue
                offers.append(offer)
                if len(offers) >= limit:
                    return offers
        return offers

    def _fetch_company(self, company: AtsCompanyConfig) -> list[JobOffer]:
        if company.ats == "greenhouse":
            return self._greenhouse(company)
        if company.ats == "lever":
            return self._lever(company)
        if company.ats == "workable":
            return self._workable(company)
        if company.ats == "ashby":
            return self._ashby(company)
        if company.ats == "personio":
            return self._personio(company)
        return []

    def _offer(
        self,
        company: AtsCompanyConfig,
        *,
        title: str,
        url: str,
        location: str = "",
        description: str = "",
        posted_at: str = "",
        remote: bool = False,
        application_url: str | None = None,
    ) -> JobOffer:
        return JobOffer(
            source=self.name,
            title=title,
            company=company.name or company.slug,
            url=url,
            location=location,
            description=strip_html(description),
            posted_at=posted_at,
            remote=remote,
            application_url=application_url or url,
            company_domain=company.domain,
            metadata={"ats": company.ats, "slug": company.slug},
        )

    def _greenhouse(self, company: AtsCompanyConfig) -> list[JobOffer]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company.slug}/jobs?content=true"
        data = self.http.get_json(url, use_cache=True)
        if not isinstance(data, dict):
            return []
        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            location = str((item.get("location") or {}).get("name") or "")
            offers.append(
                self._offer(
                    company,
                    title=str(item.get("title") or ""),
                    url=str(item.get("absolute_url") or ""),
                    location=location,
                    description=str(item.get("content") or ""),
                    posted_at=str(item.get("updated_at") or item.get("first_published") or ""),
                    remote="remote" in location.lower(),
                )
            )
        return offers

    def _lever(self, company: AtsCompanyConfig) -> list[JobOffer]:
        url = f"https://api.lever.co/v0/postings/{company.slug}?mode=json"
        data = self.http.get_json(url, use_cache=True)
        if not isinstance(data, list):
            return []
        offers: list[JobOffer] = []
        for item in data:
            categories = item.get("categories") or {}
            locations = categories.get("allLocations") or []
            location = ", ".join(str(loc) for loc in locations) or str(
                categories.get("location") or ""
            )
            offers.append(
                self._offer(
                    company,
                    title=str(item.get("text") or ""),
                    url=str(item.get("hostedUrl") or ""),
                    location=location,
                    description=str(item.get("descriptionPlain") or item.get("description") or ""),
                    posted_at=_ms_to_iso(item.get("createdAt")),
                    remote="remote" in location.lower(),
                )
            )
        return offers

    def _ashby(self, company: AtsCompanyConfig) -> list[JobOffer]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{company.slug}"
        data = self.http.get_json(url, use_cache=True)
        if not isinstance(data, dict):
            return []
        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            location = str(item.get("location") or "")
            offers.append(
                self._offer(
                    company,
                    title=str(item.get("title") or ""),
                    url=str(item.get("jobUrl") or ""),
                    location=location,
                    description=str(item.get("descriptionHtml") or ""),
                    posted_at=str(item.get("publishedAt") or ""),
                    remote=bool(item.get("isRemote")) or "remote" in location.lower(),
                    application_url=str(item.get("applyUrl") or item.get("jobUrl") or ""),
                )
            )
        return offers

    def _workable(self, company: AtsCompanyConfig) -> list[JobOffer]:
        url = f"https://apply.workable.com/api/v1/widget/accounts/{company.slug}?details=true"
        data = self.http.get_json(url, use_cache=True)
        if not isinstance(data, dict):
            return []
        offers: list[JobOffer] = []
        for item in data.get("jobs") or []:
            locations = item.get("locations") or []
            parts: list[str] = []
            for location in locations:
                if isinstance(location, dict):
                    parts.append(
                        ", ".join(
                            part
                            for part in (location.get("city"), location.get("region"), location.get("country"))
                            if part
                        )
                    )
            location = "; ".join(part for part in parts if part)
            offers.append(
                self._offer(
                    company,
                    title=str(item.get("title") or ""),
                    url=str(item.get("url") or ""),
                    location=location,
                    description=str(item.get("description") or ""),
                    posted_at=str(item.get("published_on") or item.get("created_at") or ""),
                    remote=bool(item.get("telecommuting")) or "remote" in location.lower(),
                    application_url=str(item.get("application_url") or item.get("url") or ""),
                )
            )
        return offers

    def _personio(self, company: AtsCompanyConfig) -> list[JobOffer]:
        url = f"https://{company.slug}.jobs.personio.de/xml"
        raw = self.http.get(url)
        if not raw:
            return []
        root = ET.fromstring(raw)
        offers: list[JobOffer] = []
        for position in root.findall(".//position"):
            position_id = (position.findtext("id") or "").strip()
            name = (position.findtext("name") or "").strip()
            office = (position.findtext("office") or "").strip()
            department = (position.findtext("department") or "").strip()
            created = (position.findtext("createdAt") or "").strip()
            descriptions = " ".join(
                (value.text or "") for value in position.findall(".//jobDescription/value")
            )
            offers.append(
                self._offer(
                    company,
                    title=name,
                    url=f"https://{company.slug}.jobs.personio.de/job/{position_id}",
                    location=office,
                    description=f"{department} {descriptions}".strip(),
                    posted_at=created,
                    remote="remote" in office.lower(),
                )
            )
        return offers
