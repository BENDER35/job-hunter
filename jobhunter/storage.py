"""Persistencia del historial, deduplicación y lista de supresión."""

from __future__ import annotations

import csv
import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

from .config import Config
from .models import SendResult
from .utils import date_prefix, ensure_parent, now_iso, registered_domain

LOGGER = logging.getLogger(__name__)

HEADERS = [
    "email",
    "empresa",
    "dominio",
    "url",
    "fuente",
    "keyword",
    "location",
    "fecha",
    "estado",
    "message_id",
    "error",
]


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


class HistoryStore:
    """CSV con estados; solo ``enviado`` cuenta como procesado."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.path = config.storage.history_file
        self.suppression_path = config.storage.suppression_file
        self._ensure_parents()

    def _ensure_parents(self) -> None:
        ensure_parent(self.path)
        ensure_parent(self.suppression_path)
        ensure_parent(self.config.storage.cache_dir / ".keep")
        ensure_parent(self.config.storage.report_dir / ".keep")

    def lock(self) -> FileLock:
        return FileLock(str(self.path) + ".lock", timeout=0)

    def acquire(self) -> FileLock:
        lock = self.lock()
        try:
            lock.acquire()
        except Timeout as exc:
            raise RuntimeError(
                f"Otra ejecución está usando {self.path}. "
                f"Si estás seguro de que no hay otra, borra {self.path}.lock"
            ) from exc
        return lock

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------

    def _read_rows_from(self, path: Path) -> list[dict[str, str]]:
        if not path.exists() or path.stat().st_size == 0:
            return []
        try:
            with path.open("r", encoding="utf-8", newline="") as handle:
                first = handle.readline()
                handle.seek(0)
                has_header = (
                    "," in first
                    and "email" in first.lower()
                    and ("estado" in first.lower() or "dominio" in first.lower())
                )
                if has_header:
                    return [dict(row) for row in csv.DictReader(handle)]
                rows: list[dict[str, str]] = []
                for row in csv.reader(handle):
                    if not row:
                        continue
                    email = (row[0] or "").strip()
                    if not email or email.lower() == "email":
                        continue
                    rows.append({"email": email, "estado": "enviado"})
                return rows
        except OSError as exc:
            LOGGER.error("No se pudo leer %s: %s", path, exc)
            return []

    def all_rows(self) -> list[dict[str, str]]:
        return self._read_rows_from(self.path)

    def load_processed(self) -> set[str]:
        """Solo los envíos reales; ``simulado`` y ``fallido`` se pueden reintentar."""

        processed: set[str] = set()
        for row in self.all_rows():
            email = (row.get("email") or "").strip().lower()
            status = (row.get("estado") or "").strip().lower()
            if email and status == "enviado":
                processed.add(email)
        return processed

    def count_sent_today(self) -> int:
        today = date_prefix()
        count = 0
        for row in self.all_rows():
            if (row.get("estado") or "").strip().lower() != "enviado":
                continue
            if (row.get("fecha") or "").startswith(today):
                count += 1
        return count

    # ------------------------------------------------------------------
    # Escritura
    # ------------------------------------------------------------------

    def append(
        self,
        result: SendResult,
        *,
        company: str = "",
        domain: str = "",
        url: str = "",
        source: str = "",
        keyword: str = "",
        location: str = "",
    ) -> None:
        ensure_parent(self.path)
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        row = {
            "email": result.email,
            "empresa": _csv_safe(company),
            "dominio": _csv_safe(domain),
            "url": _csv_safe(url),
            "fuente": _csv_safe(source),
            "keyword": _csv_safe(keyword),
            "location": _csv_safe(location),
            "fecha": now_iso(),
            "estado": result.status,
            "message_id": _csv_safe(result.message_id),
            "error": _csv_safe(result.error),
        }
        try:
            with self.path.open("a", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=HEADERS)
                if is_new:
                    writer.writeheader()
                writer.writerow(row)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            LOGGER.error("No se pudo escribir el historial %s: %s", self.path, exc)

    def mark_processed(self, email: str) -> None:
        """Compatibilidad: el historial es la fuente de verdad; no hay estado en memoria."""

        LOGGER.debug("Email marcado como procesado en el historial: %s", email)

    # ------------------------------------------------------------------
    # Supresión
    # ------------------------------------------------------------------

    def load_suppression(self) -> set[str]:
        if not self.suppression_path.exists():
            return set()
        entries: set[str] = set()
        try:
            for line in self.suppression_path.read_text(encoding="utf-8").splitlines():
                text = line.strip().lower()
                if not text or text.startswith("#"):
                    continue
                entries.add(text)
        except OSError as exc:
            LOGGER.warning("No se pudo leer la lista de supresión: %s", exc)
        return entries

    @staticmethod
    def is_suppressed(email: str, suppression: set[str], domain: str = "") -> bool:
        email = email.strip().lower()
        domain = (domain or email.partition("@")[2]).strip().lower()
        registered = registered_domain(domain)
        candidates = {email, domain, registered}
        if candidates & suppression:
            return True
        for entry in suppression:
            if entry.startswith("*.") and (domain.endswith(entry[1:]) or registered.endswith(entry[1:])):
                return True
            if entry.startswith("@") and entry[1:] in {domain, registered}:
                return True
            if entry.startswith("*@") and entry[2:] in {domain, registered}:
                return True
        return False

    # ------------------------------------------------------------------
    # Migración
    # ------------------------------------------------------------------

    def migrate_legacy_if_needed(self, legacy_path: Path | None = None) -> None:
        legacy = legacy_path or Path.cwd() / "enviados_log.csv"
        if self.path.exists() or not legacy.exists() or legacy.resolve() == self.path.resolve():
            return
        rows = self._read_rows_from(legacy)
        if not rows:
            return
        ensure_parent(self.path)
        try:
            with self.path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=HEADERS)
                writer.writeheader()
                for row in rows:
                    writer.writerow(
                        {
                            "email": row.get("email", ""),
                            "empresa": "",
                            "dominio": "",
                            "url": "",
                            "fuente": "legacy",
                            "keyword": "",
                            "location": "",
                            "fecha": row.get("fecha", ""),
                            "estado": row.get("estado", "enviado"),
                            "message_id": "",
                            "error": "",
                        }
                    )
            LOGGER.info("Historial migrado desde %s a %s", legacy, self.path)
        except OSError as exc:
            LOGGER.warning("No se pudo migrar el historial antiguo: %s", exc)

    def iter_rows(self) -> Iterator[dict[str, str]]:
        yield from self.all_rows()
