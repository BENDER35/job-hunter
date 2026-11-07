"""Pruebas de la interfaz de línea de comandos."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobhunter.cli import _set_providers, main
from jobhunter.config import ConfigError


def _write_config(path: Path, *, name: str = "Ada Lovelace", providers: str = "") -> Path:
    data_dir = path.parent / "data"
    text = f"""
app:
  dry_run: true
  require_confirmation: false
  max_sends_per_run: 2
  max_sends_per_day: 5
  send_delay_seconds: [0, 0]
  request_delay_seconds: [0, 0]
  cache_ttl_hours: 0
smtp:
  server: smtp.example.org
  port: 587
  security: starttls
  user: me@example.org
  password: secret
candidate:
  name: "{name}"
  role_title: "Backend Engineer"
  cv_path: "cv.pdf"
  email: "ada@example.org"
search:
  keywords: [Python]
  location: [Spain]
  providers:
    arbeitnow: false
    remotive: false
    himalayas: false
    ats:
      enabled: false
    serpapi:
      enabled: false
  hidden_market:
    enabled: false
storage:
  history_file: "{data_dir / 'history.csv'}"
  suppression_file: "{data_dir / 'do_not_contact.txt'}"
  cache_dir: "{data_dir / 'cache'}"
  report_dir: "{data_dir / 'reports'}"
"""
    path.write_text(text, encoding="utf-8")
    return path


def test_validate_config_ok(tmp_path, capsys):
    config_path = _write_config(tmp_path / "config.yaml")
    assert main(["--config", str(config_path), "--validate-config"]) == 0
    assert "válida" in capsys.readouterr().out


def test_validate_config_with_placeholder(tmp_path, capsys):
    config_path = _write_config(tmp_path / "config.yaml", name="Tu Nombre Completo")
    assert main(["--config", str(config_path), "--validate-config"]) == 2
    assert "ERROR" in capsys.readouterr().err


def test_list_providers(tmp_path, capsys):
    config_path = _write_config(tmp_path / "config.yaml")
    assert main(["--config", str(config_path), "--list-providers"]) == 0
    out = capsys.readouterr().out
    assert "arbeitnow" in out
    assert "serpapi" in out


def test_unknown_provider_raises(config):
    with pytest.raises(ConfigError, match="desconocido"):
        _set_providers(config, "python,arbeitnow")


def test_full_dry_run_without_providers(tmp_path):
    config_path = _write_config(tmp_path / "config.yaml")
    assert main(["--config", str(config_path)]) == 0
    reports = list((tmp_path / "data" / "reports").glob("report_*.json"))
    assert len(reports) == 1
    assert "entries" in reports[0].read_text(encoding="utf-8")
