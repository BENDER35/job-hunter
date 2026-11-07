"""Pruebas de carga, migración y validación de configuración."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobhunter.config import ConfigError, load_config, validate_runtime


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_load_config_expands_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMTP_USER", "real@example.org")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secreto")
    config_path = _write(
        tmp_path / "config.yaml",
        """
app:
  dry_run: true
smtp:
  server: smtp.example.org
  user: "${SMTP_USER}"
  password: "${SMTP_PASSWORD}"
candidate:
  name: Ada Lovelace
  role_title: Backend Engineer
  cv_path: cv.pdf
search:
  keywords: [Python]
  location: Spain
""",
    )
    config = load_config(config_path)
    assert config.smtp.user == "real@example.org"
    assert config.smtp.password == "super-secreto"
    assert config.search.keywords == ["Python"]
    assert config.search.location == ["Spain"]
    assert config.candidate.cv_path == (tmp_path / "cv.pdf").resolve()


def test_legacy_config_is_migrated(tmp_path: Path):
    config_path = _write(
        tmp_path / "config.yaml",
        """
dry_run: true
smtp:
  server: smtp.gmail.com
  port: 587
  user: viejo@example.org
  password: clave
candidate:
  name: Ada Lovelace
  role_title: Backend Engineer
  cv_path: cv.pdf
search:
  keywords: Python
  location: Madrid
  max_results_per_query: 5
""",
    )
    config = load_config(config_path)
    assert config.app.dry_run is True
    assert config.search.keywords == ["Python"]
    assert config.search.location == ["Madrid"]
    assert config.candidate.email == "viejo@example.org"
    assert config.smtp.security == "starttls"
    assert config.storage.history_file == (tmp_path / "data" / "enviados_log.csv").resolve()


def test_invalid_yaml_raises(tmp_path: Path):
    config_path = _write(tmp_path / "config.yaml", "app: [\n")
    with pytest.raises(ConfigError):
        load_config(config_path)


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(ConfigError, match="No se encontró"):
        load_config(tmp_path / "no-existe.yaml")


def test_invalid_delay_range_raises(tmp_path: Path):
    config_path = _write(
        tmp_path / "config.yaml",
        """
app:
  send_delay_seconds: [10, 2]
candidate:
  name: Ada
  role_title: Dev
search:
  keywords: [Python]
""",
    )
    with pytest.raises(ConfigError, match="min <= max"):
        load_config(config_path)


def test_runtime_validation_flags_placeholders(config):
    config.candidate.name = "Tu Nombre Completo"
    report = validate_runtime(config)
    assert not report.ok
    assert any("candidate.name" in error for error in report.errors)


def test_runtime_validation_accepts_dry_run_without_cv(config):
    report = validate_runtime(config)
    assert report.ok
    assert any("no existe el CV" in warning for warning in report.warnings)
