"""Pruebas de construcción y envío de correos."""

from __future__ import annotations

import pytest

from jobhunter.config import ConfigError
from jobhunter.mailer import Mailer, render_template
from jobhunter.models import Contact


def _contact(email: str = "rrhh@empresa.es") -> Contact:
    return Contact(email=email, source_url="https://empresa.es/contacto", score=12)


def _valid_pdf(config) -> None:
    config.candidate.cv_path.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n")


def test_render_template_is_safe_with_missing_keys():
    assert render_template("Hola {name} {desconocido}", {"name": "Ada"}) == "Hola Ada {desconocido}"


def test_build_message_contains_headers_and_attachment(config):
    _valid_pdf(config)
    mailer = Mailer(config)
    msg, subject = mailer.build_message(
        _contact(),
        company="Empresa",
        source_url="https://empresa.es/empleo/1",
        job_title="Backend Engineer",
    )

    assert msg["To"] == "rrhh@empresa.es"
    assert msg["Reply-To"] == "ada@example.org"
    assert "Backend Engineer" in subject
    assert msg["Message-ID"]
    attachments = list(msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "cv.pdf"
    body = msg.get_body(preferencelist=("plain",)).get_content()
    assert "Empresa" in body
    assert "BAJA" in body


def test_dry_run_does_not_call_smtp(config, monkeypatch):
    _valid_pdf(config)
    mailer = Mailer(config)

    def boom(_msg):
        raise AssertionError("no debería llamarse a SMTP en dry-run")

    monkeypatch.setattr(mailer, "_smtp_send", boom)
    result = mailer.send(_contact(), company="Empresa")

    assert result.status == "simulado"
    assert result.success is True
    assert result.message_id


def test_real_send_calls_smtp(config, monkeypatch):
    config.app.dry_run = False
    _valid_pdf(config)
    mailer = Mailer(config)
    sent: list[str] = []

    def fake_send(msg):
        sent.append(str(msg["To"]))

    monkeypatch.setattr(mailer, "_smtp_send", fake_send)
    result = mailer.send(_contact(), company="Empresa")

    assert result.status == "enviado"
    assert sent == ["rrhh@empresa.es"]


def test_real_send_requires_valid_cv(config):
    config.app.dry_run = False
    with pytest.raises(ConfigError, match="No existe el CV"):
        Mailer(config)


def test_dry_run_tolerates_missing_cv(config):
    mailer = Mailer(config)
    assert mailer.cv_bytes is None
    result = mailer.send(_contact(), company="Empresa")
    assert result.status == "simulado"
