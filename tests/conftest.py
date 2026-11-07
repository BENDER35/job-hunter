"""Fixtures compartidas por la suite de pruebas."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobhunter.config import Config


def build_config(tmp_path: Path, **overrides) -> Config:
    """Configuración mínima y válida que nunca toca la red."""

    data_dir = tmp_path / "data"
    raw = {
        "app": {
            "dry_run": True,
            "require_confirmation": False,
            "max_sends_per_run": 5,
            "max_sends_per_day": 20,
            "max_emails_per_company": 1,
            "send_delay_seconds": [0, 0],
            "request_delay_seconds": [0, 0],
            "cache_ttl_hours": 0,
            "log_level": "DEBUG",
        },
        "smtp": {
            "server": "smtp.example.org",
            "port": 587,
            "security": "starttls",
            "user": "me@example.org",
            "password": "secret",
            "from_name": "Ada Lovelace",
        },
        "candidate": {
            "name": "Ada Lovelace",
            "role_title": "Backend Engineer",
            "cv_path": str(tmp_path / "cv.pdf"),
            "email": "ada@example.org",
            "links": ["https://github.com/ada"],
        },
        "search": {
            "keywords": ["Python"],
            "location": ["Spain"],
            "providers": {
                "arbeitnow": False,
                "remotive": False,
                "himalayas": False,
                "ats": {"enabled": False, "companies": []},
                "serpapi": {"enabled": False},
            },
            "hidden_market": {"enabled": False, "companies": []},
        },
        "storage": {
            "history_file": str(data_dir / "enviados_log.csv"),
            "suppression_file": str(data_dir / "do_not_contact.txt"),
            "cache_dir": str(data_dir / "cache"),
            "report_dir": str(data_dir / "reports"),
        },
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key].update(value)
        else:
            raw[key] = value
    return Config.model_validate(raw)


@pytest.fixture()
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.chdir(tmp_path)
    return build_config(tmp_path)


@pytest.fixture()
def make_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)

    def factory(**overrides):
        return build_config(tmp_path, **overrides)

    return factory
