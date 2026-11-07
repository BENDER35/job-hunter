"""Interfaz de línea de comandos de Job Hunter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import (
    Config,
    ConfigError,
    config_summary,
    default_config_path,
    load_config,
    validate_runtime,
)
from .logging_setup import configure_logging
from .providers.registry import provider_status
from .runner import Runner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job-hunter",
        description=(
            "Busca ofertas en APIs/ATS, resuelve la web de la empresa, extrae "
            "emails de contacto y envía candidaturas de forma controlada."
        ),
    )
    parser.add_argument("--config", help="Ruta a config.yaml")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Fuerza simulación (no envía)")
    mode.add_argument("--send", action="store_true", help="Fuerza envío real por SMTP")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirma el envío real sin preguntar (necesario en modo no interactivo)",
    )
    parser.add_argument("--max-sends", type=int, help="Máximo de envíos/simulaciones en esta ejecución")
    parser.add_argument("--max-per-company", type=int, help="Máximo de emails por empresa")
    parser.add_argument("--keywords", action="append", help="Sustituye/añade palabras clave")
    parser.add_argument("--location", action="append", help="Sustituye/añade ubicaciones")
    parser.add_argument("--limit", type=int, help="Máximo de resultados por proveedor y consulta")
    parser.add_argument(
        "--providers",
        help="Lista separada por comas: arbeitnow,remotive,himalayas,adzuna,jooble,ats,serpapi",
    )
    parser.add_argument("--no-hidden-market", action="store_true", help="Desactiva el mercado oculto")
    parser.add_argument("--log-level", help="DEBUG, INFO, WARNING, ERROR")
    parser.add_argument("--validate-config", action="store_true", help="Valida y sale")
    parser.add_argument("--show-config", action="store_true", help="Muestra la config sin secretos")
    parser.add_argument("--list-providers", action="store_true", help="Muestra proveedores y estado")
    parser.add_argument("--version", action="version", version=f"job-hunter {__version__}")
    return parser


def _apply_overrides(config: Config, args: argparse.Namespace) -> None:
    if args.dry_run:
        config.app.dry_run = True
    if args.send:
        config.app.dry_run = False
    if args.max_sends is not None:
        config.app.max_sends_per_run = max(0, args.max_sends)
    if args.max_per_company is not None:
        config.app.max_emails_per_company = max(1, args.max_per_company)
    if args.keywords:
        config.search.keywords = args.keywords
    if args.location:
        config.search.location = args.location
    if args.limit is not None:
        config.search.max_results_per_query = max(1, args.limit)
    if args.no_hidden_market:
        config.search.hidden_market.enabled = False
    if args.log_level:
        config.app.log_level = args.log_level
    if args.providers:
        _set_providers(config, args.providers)


def _set_providers(config: Config, raw: str) -> None:
    requested = {item.strip().lower() for item in raw.split(",") if item.strip()}
    known = {
        "arbeitnow",
        "remotive",
        "himalayas",
        "adzuna",
        "jooble",
        "ats",
        "serpapi",
    }
    unknown = requested - known
    if unknown:
        raise ConfigError(f"Proveedor(es) desconocido(s): {', '.join(sorted(unknown))}")

    providers = config.search.providers
    providers.arbeitnow = "arbeitnow" in requested
    providers.remotive = "remotive" in requested
    providers.himalayas = "himalayas" in requested
    providers.adzuna.enabled = "adzuna" in requested
    providers.jooble.enabled = "jooble" in requested
    providers.ats.enabled = "ats" in requested
    providers.serpapi.enabled = "serpapi" in requested


def _print_validation(config: Config) -> bool:
    report = validate_runtime(config)
    for warning in report.warnings:
        print(f"AVISO: {warning}", file=sys.stderr)
    if report.errors:
        for error in report.errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return False
    return True


def _confirm_real_send(config: Config, args: argparse.Namespace) -> bool:
    if config.app.dry_run or not config.app.require_confirmation or args.yes:
        return True
    if not sys.stdin.isatty():
        print(
            "ERROR: el envío real está desactivado sin confirmación. "
            "Usa --yes o configura app.require_confirmation: false.",
            file=sys.stderr,
        )
        return False
    answer = input(
        f"Se enviarán correos reales a un máximo de {config.app.max_sends_per_run} "
        "contactos. ¿Continuar? [y/N]: "
    ).strip().lower()
    return answer in {"y", "yes", "s", "si", "sí"}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config_path = Path(args.config).expanduser() if args.config else default_config_path()
        config = load_config(config_path)
        _apply_overrides(config, args)
    except ConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not _print_validation(config):
        return 2

    if args.validate_config:
        print(f"Configuración válida: {Path(config_path).expanduser().resolve()}")
        return 0
    if args.show_config:
        print(json.dumps(config_summary(config), ensure_ascii=False, indent=2, default=str))
        return 0
    if args.list_providers:
        for item in provider_status(config):
            state = "ON " if item["enabled"] else "OFF"
            available = "disponible" if item["available"] else "no disponible"
            print(f"{state} {item['name']:<10} {available:<14} {item['detail']}")
        return 0

    if not _confirm_real_send(config, args):
        return 2

    logger = configure_logging(
        config.app.log_level,
        config.storage.report_dir.parent / "job_hunter.log",
    )
    logger.info("Job Hunter %s | dry_run=%s", __version__, config.app.dry_run)
    logger.info("Configuración: %s", json.dumps(config_summary(config), ensure_ascii=False))

    try:
        runner = Runner(config, logger=logger)
        stats = runner.run()
    except KeyboardInterrupt:
        logger.warning("Interrumpido por el usuario.")
        return 130
    except ConfigError as exc:
        logger.error("%s", exc)
        return 2
    except Exception:
        logger.exception("Fallo inesperado durante la ejecución.")
        return 1

    return 0 if stats.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
