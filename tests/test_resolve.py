"""Pruebas de resolución del dominio corporativo."""

from __future__ import annotations

from typing import Any

from jobhunter.models import JobOffer
from jobhunter.resolve import DomainResolver


class FakeHttp:
    def __init__(self, pages: dict[str, str] | None = None, default: str = ""):
        self.pages = pages or {}
        self.default = default
        self.calls: list[str] = []

    def get(self, url: str, **kwargs: Any) -> str | None:
        self.calls.append(url)
        return self.pages.get(url, self.default) or None


def _offer(**overrides) -> JobOffer:
    data = {
        "source": "test",
        "title": "Python Developer",
        "company": "Acme",
        "url": "https://jobs.lever.co/acme/123",
        "location": "Madrid",
    }
    data.update(overrides)
    return JobOffer(**data)


def test_provider_domain_has_priority(config):
    resolver = DomainResolver(config, FakeHttp())
    assert resolver.resolve(_offer(company_domain="https://www.acme.com")) == "acme.com"


def test_non_job_board_offer_url_is_used(config):
    resolver = DomainResolver(config, FakeHttp())
    assert resolver.resolve(_offer(url="https://acme.com/empleo/1")) == "acme.com"


def test_manual_domain_mapping(config):
    config.search.company_domains = {"Acme S.L.": "https://www.acme.es"}
    resolver = DomainResolver(config, FakeHttp())
    assert resolver.resolve(_offer(company="Acme S.L.")) == "acme.es"


def test_link_from_offer_page(config):
    html = '<a href="https://www.acme.com/careers">Acme careers</a>'
    resolver = DomainResolver(
        config,
        FakeHttp({"https://jobs.lever.co/acme/123": html}),
    )
    assert resolver.resolve(_offer()) == "acme.com"


def test_jsonld_schema_org_is_ignored(config):
    config.search.try_domain_guesses = False
    html = """
    <script type="application/ld+json">
      {"@context": "https://schema.org", "url": "https://schema.org"}
    </script>
    """
    resolver = DomainResolver(
        config,
        FakeHttp({"https://jobs.lever.co/acme/123": html}),
    )
    assert resolver.resolve(_offer()) is None


def test_domain_guess_is_verified(config):
    config.search.try_domain_guesses = True
    config.search.domain_guesses = [".com"]
    config.search.max_domain_guesses = 1
    resolver = DomainResolver(
        config,
        FakeHttp(
            {
                "https://acme.com": "<html><head><title>Acme Inc</title></head></html>",
            }
        ),
    )
    assert resolver.resolve(_offer()) == "acme.com"
