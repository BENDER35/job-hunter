"""Pruebas de proveedores con respuestas HTTP simuladas."""

from __future__ import annotations

from typing import Any

from jobhunter.config import AdzunaConfig, AtsCompanyConfig, JoobleConfig, SerpApiConfig
from jobhunter.providers.adzuna import AdzunaProvider
from jobhunter.providers.arbeitnow import ArbeitnowProvider
from jobhunter.providers.ats import AtsProvider
from jobhunter.providers.base import keyword_matches, location_matches
from jobhunter.providers.himalayas import HimalayasProvider
from jobhunter.providers.jooble import JoobleProvider
from jobhunter.providers.remotive import RemotiveProvider
from jobhunter.providers.serpapi import SerpApiProvider


class FakeHttp:
    def __init__(self, *, json_handler=None, text_handler=None):
        self.json_handler = json_handler
        self.text_handler = text_handler
        self.calls: list[str] = []

    def get_json(self, url: str, **kwargs: Any):
        self.calls.append(url)
        return self.json_handler(url, kwargs) if self.json_handler else None

    def post_json(self, url: str, payload: dict, **kwargs: Any):
        self.calls.append(url)
        return self.json_handler(url, {"payload": payload}) if self.json_handler else None

    def get(self, url: str, **kwargs: Any):
        self.calls.append(url)
        return self.text_handler(url, kwargs) if self.text_handler else None


def test_keyword_and_location_matching():
    assert keyword_matches("Senior Python Developer", "Python Developer")
    assert not keyword_matches("Java Developer", "Python")
    assert location_matches("Madrid, Spain", "España")
    assert location_matches("Anywhere", "España", remote=True)


def test_arbeitnow_parsing():
    payload = {
        "data": [
            {
                "title": "Senior Python Developer",
                "description": "<p>Construye APIs</p>",
                "company_name": "Acme",
                "url": "https://acme.com/jobs/1",
                "location": "Berlin",
                "remote": False,
                "tags": ["python"],
                "created_at": "2026-01-01",
            }
        ]
    }
    provider = ArbeitnowProvider(FakeHttp(json_handler=lambda url, kw: payload))
    offers = provider.search("Python", "", 10)
    assert len(offers) == 1
    assert offers[0].company == "Acme"
    assert offers[0].description == "Construye APIs"


def test_remotive_and_himalayas_parsing():
    remotive = RemotiveProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Backend Engineer",
                        "description": "Python y APIs",
                        "company_name": "Acme",
                        "url": "https://remotive.com/jobs/1",
                        "candidate_required_location": "Worldwide",
                        "publication_date": "2026-01-01",
                        "tags": ["python"],
                    }
                ]
            }
        )
    )
    offers = remotive.search("Python", "", 10)
    assert len(offers) == 1
    assert offers[0].remote is True

    himalayas = HimalayasProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Python Engineer",
                        "description": "FastAPI",
                        "categories": ["Engineering"],
                        "locationRestrictions": ["Spain"],
                        "applicationLink": "https://himalayas.app/jobs/1",
                        "companyName": "Acme",
                        "companySlug": "acme",
                        "pubDate": 1700000000,
                    }
                ]
            }
        )
    )
    offers = himalayas.search("Python", "Spain", 10)
    assert len(offers) == 1
    assert offers[0].location == "Spain"
    assert offers[0].posted_at.startswith("2023-11-14")


def test_adzuna_and_jooble_require_credentials():
    assert AdzunaProvider(FakeHttp(), AdzunaConfig()).search("Python", "", 5) == []
    assert JoobleProvider(FakeHttp(), JoobleConfig()).search("Python", "", 5) == []


def test_adzuna_and_jooble_parsing():
    adzuna = AdzunaProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "results": [
                    {
                        "title": "Python Developer",
                        "description": "APIs",
                        "location": {"display_name": "Madrid"},
                        "company": {"display_name": "Acme"},
                        "redirect_url": "https://adzuna.es/1",
                        "created": "2026-01-01",
                    }
                ]
            }
        ),
        AdzunaConfig(enabled=True, app_id="id", app_key="key"),
    )
    assert len(adzuna.search("Python", "Madrid", 5)) == 1

    jooble = JoobleProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Python Developer",
                        "snippet": "APIs",
                        "location": "Madrid",
                        "company": "Acme",
                        "link": "https://jooble.org/1",
                        "updated": "2026-01-01",
                    }
                ]
            }
        ),
        JoobleConfig(enabled=True, api_key="key"),
    )
    assert len(jooble.search("Python", "Madrid", 5)) == 1


def test_ats_greenhouse_and_lever_parsing():
    greenhouse = AtsProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Python Developer",
                        "absolute_url": "https://boards.greenhouse.io/acme/1",
                        "location": {"name": "Remote"},
                        "content": "&lt;p&gt;Python&lt;/p&gt;",
                        "updated_at": "2026-01-01",
                    }
                ]
            }
        ),
        [AtsCompanyConfig(ats="greenhouse", slug="acme", name="Acme", domain="acme.com")],
    )
    offers = greenhouse.search("Python", "", 10)
    assert len(offers) == 1
    assert offers[0].company_domain == "acme.com"
    assert offers[0].description == "Python"
    assert offers[0].remote is True

    lever = AtsProvider(
        FakeHttp(
            json_handler=lambda url, kw: [
                {
                    "text": "Backend Engineer",
                    "hostedUrl": "https://jobs.lever.co/acme/1",
                    "categories": {"location": "Madrid", "allLocations": ["Madrid", "Remote"]},
                    "descriptionPlain": "Python",
                    "createdAt": 1700000000000,
                }
            ]
        ),
        [AtsCompanyConfig(ats="lever", slug="acme", name="Acme")],
    )
    offers = lever.search("Python", "", 10)
    assert len(offers) == 1
    assert offers[0].location == "Madrid, Remote"
    assert offers[0].posted_at.startswith("2023-11-14")


def test_ats_workable_ashby_and_personio_parsing():
    workable = AtsProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Python Developer",
                        "url": "https://apply.workable.com/j/1",
                        "application_url": "https://apply.workable.com/j/1/apply",
                        "locations": [{"city": "Madrid", "region": "Madrid", "country": "Spain"}],
                        "description": "Python",
                        "published_on": "2026-01-01",
                        "telecommuting": False,
                    }
                ]
            }
        ),
        [AtsCompanyConfig(ats="workable", slug="acme", name="Acme")],
    )
    assert len(workable.search("Python", "", 10)) == 1

    ashby = AtsProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "jobs": [
                    {
                        "title": "Python Developer",
                        "jobUrl": "https://jobs.ashbyhq.com/acme/1",
                        "applyUrl": "https://jobs.ashbyhq.com/acme/1/apply",
                        "location": "Remote",
                        "descriptionHtml": "<p>Python</p>",
                        "publishedAt": "2026-01-01",
                        "isRemote": True,
                    }
                ]
            }
        ),
        [AtsCompanyConfig(ats="ashby", slug="acme", name="Acme")],
    )
    assert len(ashby.search("Python", "", 10)) == 1

    personio_xml = """
    <positionen>
      <position>
        <id>1</id>
        <name>Python Developer</name>
        <office>Madrid</office>
        <department>Engineering</department>
        <createdAt>2026-01-01</createdAt>
        <jobDescriptions>
          <jobDescription><value>Python y APIs</value></jobDescription>
        </jobDescriptions>
      </position>
    </positionen>
    """
    personio = AtsProvider(
        FakeHttp(text_handler=lambda url, kw: personio_xml),
        [AtsCompanyConfig(ats="personio", slug="acme", name="Acme")],
    )
    offers = personio.search("Python", "", 10)
    assert len(offers) == 1
    assert offers[0].url == "https://acme.jobs.personio.de/job/1"


def test_serpapi_search_and_domain_resolution():
    config = SerpApiConfig(enabled=True, api_key="key", country="es", language="es")
    provider = SerpApiProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "organic_results": [
                    {
                        "link": "https://jobs.lever.co/acme/1",
                        "title": "Python Developer at Acme",
                        "snippet": "Buscamos Python",
                    }
                ]
            }
        ),
        config,
        job_board_domains=["lever.co"],
    )
    offers = provider.search("Python", "Spain", 10)
    assert len(offers) == 1
    assert offers[0].company == "Acme"
    assert offers[0].company_domain is None

    hidden = provider.search_hidden_market("Python", "Spain", 10)
    assert hidden == []

    domain_provider = SerpApiProvider(
        FakeHttp(
            json_handler=lambda url, kw: {
                "organic_results": [{"link": "https://acme.com/", "title": "Acme"}]
            }
        ),
        config,
        job_board_domains=["lever.co"],
    )
    assert domain_provider.find_company_domain("Acme") == "acme.com"
