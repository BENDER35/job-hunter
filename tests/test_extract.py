"""Pruebas de extracción, limpieza y puntuación de emails."""

from __future__ import annotations

from bs4 import BeautifulSoup

from jobhunter.extract import (
    company_name_from_html,
    discover_links,
    extract_emails_from_html,
    normalize_email,
    score_contact,
)


def test_extract_emails_from_html(config):
    html = """
    <html><body>
      <p>Escribe a rrhh@empresa.es o a info@empresa.es.</p>
      <a href="mailto:talento@empresa.es?subject=Hola">Talento</a>
      <span data-email="jobs@empresa.es"></span>
      <script type="application/ld+json">
        {"@type": "Organization", "email": "contacto@empresa.es"}
      </script>
      <a href="mailto:noreply@empresa.es">No responder</a>
    </body></html>
    """
    emails = extract_emails_from_html(html, config.filters, base_url="https://empresa.es")
    assert "rrhh@empresa.es" in emails
    assert "info@empresa.es" in emails
    assert "talento@empresa.es" in emails
    assert "jobs@empresa.es" in emails
    assert "contacto@empresa.es" in emails
    assert "noreply@empresa.es" not in emails


def test_normalize_email_filters_blacklist_and_images(config):
    assert normalize_email("mailto:Info@Example.COM?x=1", config.filters) is None
    assert normalize_email("logo@empresa.es.png", config.filters) is None
    assert normalize_email("rrhh@empresa.es", config.filters) == "rrhh@empresa.es"
    assert normalize_email("no-reply@empresa.es", config.filters) is None


def test_score_contact_prefers_careers(config):
    careers = score_contact("rrhh@empresa.es", "https://empresa.es/careers", config.filters)
    legal = score_contact("info@empresa.es", "https://empresa.es/aviso-legal", config.filters)
    assert careers > legal


def test_discover_links_only_same_site(config):
    soup = BeautifulSoup(
        """
        <a href="/contacto">Contacto</a>
        <a href="https://otra-web.com/careers">Careers</a>
        <a href="/blog">Blog</a>
        """,
        "html.parser",
    )
    links = discover_links(soup, "https://empresa.es")
    assert links == ["https://empresa.es/contacto"]


def test_company_name_from_html():
    soup = BeautifulSoup(
        "<html><head><meta property='og:site_name' content='Acme Inc'></head></html>",
        "html.parser",
    )
    assert company_name_from_html(soup, "fallback") == "Acme Inc"

    soup = BeautifulSoup("<title>Contacto | Acme</title>", "html.parser")
    assert company_name_from_html(soup, "fallback") == "Acme"
