"""Configuración de logging con consola y fichero rotativo."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .utils import ensure_parent


def parse_level(value: str | int | None) -> int:
    if isinstance(value, int):
        return value
    if not value:
        return logging.INFO
    return getattr(logging, str(value).upper(), logging.INFO)


def configure_logging(
    level: str | int | None = "INFO",
    log_file: Path | None = None,
    *,
    console: bool = True,
) -> logging.Logger:
    logger = logging.getLogger("jobhunter")
    logger.setLevel(parse_level(level))
    logger.propagate = False
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    if log_file is not None:
        ensure_parent(log_file)
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=5_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger
