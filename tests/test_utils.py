"""Pruebas de utilidades puras."""

from __future__ import annotations

from jobhunter.utils import (
    boolish,
    canonical_url,
    clean_text,
    expand_env,
    normalize_company_key,
    registered_domain,
    same_site,
    strip_html,
)


def test_strip_html_handles_escaped_html():
    assert strip_html("&lt;p&gt;Hola &amp; adiós&lt;/p&gt;") == "Hola & adiós"
    assert strip_html("<h2>Hola</h2><p>mundo</p>") == "Hola mundo"
    assert strip_html(None) == ""


def test_canonical_url_removes_tracking_and_trailing_slash():
    url = "https://Example.com/empleo/oferta/?utm_source=x&b=2&a=1#top"
    assert canonical_url(url) == "https://example.com/empleo/oferta?a=1&b=2"


def test_registered_domain():
    assert registered_domain("https://jobs.empresa.es/oferta") == "empresa.es"
    assert registered_domain("empresa.co.uk") == "empresa.co.uk"
    assert same_site("https://a.empresa.com", "https://empresa.com/contacto")


def test_expand_env_and_boolish(monkeypatch):
    monkeypatch.setenv("MI_VAR", "valor")
    assert expand_env({"a": "${MI_VAR}", "b": "${OTRA:-defecto}"}) == {
        "a": "valor",
        "b": "defecto",
    }
    assert boolish("sí") is True
    assert boolish("no") is False
    assert boolish(None, default=True) is True


def test_small_helpers():
    assert clean_text("  hola \n mundo  ") == "hola mundo"
    assert normalize_company_key("Acme, S.L.") == "acmesl"
