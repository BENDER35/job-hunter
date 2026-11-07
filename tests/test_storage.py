"""Pruebas del historial y de la lista de supresión."""

from __future__ import annotations

from jobhunter.models import SendResult
from jobhunter.storage import HistoryStore


def _result(email: str, status: str) -> SendResult:
    return SendResult(
        email=email,
        status=status,
        success=status in {"enviado", "simulado"},
        message_id=f"<{email}>",
    )


def test_only_sent_emails_count_as_processed(config):
    store = HistoryStore(config)
    store.append(_result("simulado@empresa.es", "simulado"), company="Empresa")
    store.append(_result("fallido@empresa.es", "fallido"), company="Empresa")
    store.append(_result("enviado@empresa.es", "enviado"), company="Empresa")

    processed = store.load_processed()
    assert processed == {"enviado@empresa.es"}
    assert store.count_sent_today() == 1
    assert len(store.all_rows()) == 3


def test_suppression_matches_email_domain_and_wildcards(config):
    suppression = {
        "bloqueado@empresa.es",
        "otra.es",
        "*.tercero.com",
        "@cuarto.net",
        "*@quinto.org",
    }
    assert HistoryStore.is_suppressed("bloqueado@empresa.es", suppression)
    assert HistoryStore.is_suppressed("rrhh@otra.es", suppression)
    assert HistoryStore.is_suppressed("rrhh@sub.tercero.com", suppression)
    assert HistoryStore.is_suppressed("rrhh@cuarto.net", suppression)
    assert HistoryStore.is_suppressed("rrhh@quinto.org", suppression)
    assert not HistoryStore.is_suppressed("rrhh@permitido.es", suppression)


def test_legacy_history_migration(config, tmp_path):
    legacy = tmp_path / "enviados_log.csv"
    legacy.write_text("antiguo@empresa.es\n", encoding="utf-8")
    store = HistoryStore(config)
    store.migrate_legacy_if_needed(legacy)

    rows = store.all_rows()
    assert len(rows) == 1
    assert rows[0]["email"] == "antiguo@empresa.es"
    assert rows[0]["estado"] == "enviado"
    assert store.load_processed() == {"antiguo@empresa.es"}


def test_csv_formula_injection_is_neutralized(config):
    store = HistoryStore(config)
    store.append(_result("rrhh@empresa.es", "enviado"), company="=SUM(A1:A2)")
    row = store.all_rows()[0]
    assert row["empresa"].startswith("'=")
