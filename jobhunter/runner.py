"""Orquestador: busca, resuelve empresas, extrae contactos y envía."""

from __future__ import annotations

import csv
import json
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime
from datetime import time as dt_time
from pathlib import Path
from typing import Any

from .config import Config, config_summary
from .extract import ContactExtractor
from .http import HttpCache, HttpClient
from .mailer import Mailer
from .models import Contact, JobOffer, RunStats, SendResult
from .providers import build_providers
from .providers.serpapi import SerpApiProvider
from .resolve import DomainResolver
from .storage import HistoryStore
from .utils import canonical_url, ensure_parent, registered_domain

LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class Target:
    offer: JobOffer
    url: str
    company: str
    domain: str


class Runner:
    def __init__(self, config: Config, *, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or LOGGER
        self.stats = RunStats()
        self.report: list[dict[str, Any]] = []

        cache = HttpCache(config.storage.cache_dir, config.app.cache_ttl_hours)
        self.http = HttpClient(
            user_agent=config.app.user_agent,
            timeout=config.app.request_timeout,
            max_response_bytes=config.app.max_response_bytes,
            respect_robots_txt=config.app.respect_robots_txt,
            delay_range=config.app.request_delay_seconds,
            cache=cache,
        )
        self.storage = HistoryStore(config)
        self.mailer = Mailer(config, logger=self.logger)
        self.extractor = ContactExtractor(
            self.http,
            config.filters,
            max_pages=config.search.hidden_market.max_pages_per_company,
            min_score=config.filters.min_contact_score,
        )
        self.providers = build_providers(config, self.http)
        self.serpapi: SerpApiProvider | None = next(
            (provider for provider in self.providers if isinstance(provider, SerpApiProvider)),
            None,
        )
        self.resolver = DomainResolver(
            config,
            self.http,
            serpapi=self.serpapi,
            logger=self.logger,
        )
        self.careers_by_domain = {
            registered_domain(company.domain): company.careers_url
            for company in config.search.hidden_market.companies
            if company.careers_url
        }

    # ------------------------------------------------------------------
    # Ciclo principal
    # ------------------------------------------------------------------

    def run(self) -> RunStats:
        lock = self.storage.acquire()
        try:
            self.storage.migrate_legacy_if_needed()
            processed = self.storage.load_processed()
            suppression = self.storage.load_suppression()
            self.logger.info(
                "Historial: %d email(s) enviado(s) previamente; %d entrada(s) en supresión.",
                len(processed),
                len(suppression),
            )

            if (
                not self.config.app.dry_run
                and self.config.app.respect_quiet_hours
                and self.is_quiet_hours()
            ):
                self.logger.warning(
                    "Horario silencioso activo (%s-%s). No se envían correos reales.",
                    self.config.app.quiet_hours[0],
                    self.config.app.quiet_hours[1],
                )
                self.write_report()
                return self.stats

            offers = self.collect_offers()
            self.stats.offers_found = len(offers)
            targets = self.build_targets(offers)
            self.stats.targets_found = len(targets)
            self.logger.info(
                "Ofertas únicas: %d | Empresas objetivo: %d", len(offers), len(targets)
            )

            if targets:
                self.process_targets(targets, processed, suppression)
            else:
                self.logger.warning("No hay empresas objetivo que analizar.")

            self.write_report()
            self.print_summary()
            return self.stats
        finally:
            lock.release()

    def collect_offers(self) -> list[JobOffer]:
        keywords = self.config.search.keywords
        locations = self.config.search.location or [""]
        limit = self.config.search.max_results_per_query
        seen: dict[str, JobOffer] = {}

        for keyword in keywords:
            for location in locations:
                for provider in self.providers:
                    try:
                        found = provider.search(keyword, location, limit)
                    except Exception as exc:
                        self.logger.warning(
                            "Proveedor %s falló para %r/%r: %s", provider.name, keyword, location, exc
                        )
                        continue
                    if found:
                        self.logger.info(
                            "  %s | %r | %r -> %d oferta(s)",
                            provider.name,
                            keyword,
                            location or "(sin ubicación)",
                            len(found),
                        )
                    for offer in found:
                        if not offer.url:
                            continue
                        key = canonical_url(offer.url)
                        if key in seen:
                            continue
                        offer.metadata.setdefault("keyword", keyword)
                        offer.metadata.setdefault("location", location)
                        seen[key] = offer

                if (
                    self.config.search.hidden_market.enabled
                    and self.config.search.hidden_market.use_serpapi
                    and self.serpapi is not None
                ):
                    try:
                        for query in self.config.search.hidden_market.queries or [keyword]:
                            found = self.serpapi.search_hidden_market(query, location, limit)
                            for offer in found:
                                key = canonical_url(offer.url)
                                if key in seen:
                                    continue
                                offer.metadata.setdefault("keyword", query)
                                offer.metadata.setdefault("location", location)
                                seen[key] = offer
                    except Exception as exc:
                        self.logger.warning("SerpAPI hidden market falló: %s", exc)

        if self.config.search.hidden_market.enabled:
            for company in self.config.search.hidden_market.companies:
                url = company.careers_url or f"https://{company.domain}"
                key = canonical_url(url)
                if key in seen:
                    continue
                seen[key] = JobOffer(
                    source="hidden_market",
                    title=company.name,
                    company=company.name,
                    url=url,
                    kind="company",
                    company_domain=registered_domain(company.domain) or company.domain,
                    metadata={"keyword": "hidden_market", "location": ""},
                )

        return list(seen.values())

    def build_targets(self, offers: list[JobOffer]) -> list[Target]:
        targets: list[Target] = []
        seen_domains: set[str] = set()

        for offer in offers:
            if offer.is_company:
                domain = registered_domain(offer.company_domain or offer.url)
                url = offer.url
                company = offer.company
            else:
                domain = self.resolver.resolve(offer)
                if not domain:
                    self.stats.manual_apply += 1
                    self._add_manual_apply(offer)
                    continue
                url = self.careers_by_domain.get(domain) or f"https://{domain}"
                company = offer.company or domain

            if not domain:
                self.stats.manual_apply += 1
                self._add_manual_apply(offer)
                continue
            domain = domain.lower()
            if domain in seen_domains:
                continue
            seen_domains.add(domain)
            targets.append(Target(offer=offer, url=url, company=company, domain=domain))

        return targets

    def process_targets(
        self,
        targets: list[Target],
        processed: set[str],
        suppression: set[str],
    ) -> None:
        daily_sent = self.storage.count_sent_today()
        max_per_company = self.config.app.max_emails_per_company

        for target in targets:
            if self.cap_reached(daily_sent):
                break

            self.logger.info("Analizando %s (%s)", target.url, target.company)
            try:
                contacts, meta = self.extractor.extract(target.url, company=target.company)
            except Exception as exc:
                self.logger.warning("Extracción falló en %s: %s", target.url, exc)
                self._add_report(target, status="error", reason=f"extracción: {exc}")
                continue

            self.stats.companies_analyzed += 1
            self.stats.contacts_found += len(contacts)
            if not contacts:
                self.stats.no_email += 1
                self.logger.info("  Sin emails de contacto.")
                self._add_report(target, status="no_email", reason="sin emails")
                continue

            company_name = meta.company_name or target.company
            self.logger.info(
                "  %d contacto(s): %s",
                len(contacts),
                ", ".join(f"{contact.email}({contact.score})" for contact in contacts[:max_per_company]),
            )

            for contact in contacts[:max_per_company]:
                if contact.email in processed:
                    self.stats.skipped += 1
                    self._add_report(target, status="omitido", reason="ya procesado", contact=contact)
                    continue
                if self.storage.is_suppressed(contact.email, suppression, target.domain):
                    self.stats.suppressed += 1
                    self._add_report(target, status="suprimido", reason="lista de supresión", contact=contact)
                    continue
                if self.cap_reached(daily_sent):
                    break

                result = self.mailer.send(
                    contact,
                    company=company_name,
                    source_url=target.url,
                    job_title=target.offer.title,
                    location=target.offer.location,
                )
                self.storage.append(
                    result,
                    company=company_name,
                    domain=target.domain,
                    url=contact.source_url,
                    source=target.offer.source,
                    keyword=str(target.offer.metadata.get("keyword", "")),
                    location=str(target.offer.metadata.get("location", "")),
                )

                if result.status == "enviado":
                    self.stats.sent += 1
                    daily_sent += 1
                    processed.add(contact.email)
                elif result.status == "simulado":
                    self.stats.simulated += 1
                else:
                    self.stats.failed += 1

                self._add_report(
                    target,
                    status=result.status,
                    reason=result.error,
                    contact=contact,
                    result=result,
                )
                self.sleep_between_sends()

    # ------------------------------------------------------------------
    # Límites y horarios
    # ------------------------------------------------------------------

    def cap_reached(self, daily_sent: int) -> bool:
        attempts = self.stats.sent + self.stats.simulated
        if attempts >= self.config.app.max_sends_per_run:
            self.logger.warning(
                "Límite de ejecución alcanzado (%d).", self.config.app.max_sends_per_run
            )
            return True
        if not self.config.app.dry_run and daily_sent >= self.config.app.max_sends_per_day:
            self.logger.warning(
                "Límite diario alcanzado (%d).", self.config.app.max_sends_per_day
            )
            return True
        return False

    def is_quiet_hours(self) -> bool:
        if not self.config.app.quiet_hours:
            return False
        start = self._parse_hhmm(self.config.app.quiet_hours[0])
        end = self._parse_hhmm(self.config.app.quiet_hours[1])
        now = datetime.now().time()
        if start <= end:
            return start <= now <= end
        return now >= start or now <= end

    @staticmethod
    def _parse_hhmm(value: str) -> dt_time:
        hours, minutes = value.split(":", 1)
        return dt_time(hour=int(hours), minute=int(minutes))

    def sleep_between_sends(self) -> None:
        low, high = self.config.app.send_delay_seconds
        if high <= 0:
            return
        delay = 0.05 if self.config.app.dry_run else random.uniform(low, high)
        self.logger.debug("Pausa entre envíos: %.1fs", delay)
        time.sleep(delay)

    # ------------------------------------------------------------------
    # Informe
    # ------------------------------------------------------------------

    def _add_report(
        self,
        target: Target,
        *,
        status: str,
        reason: str = "",
        contact: Contact | None = None,
        result: SendResult | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "status": status,
            "reason": reason,
            "source": target.offer.source,
            "title": target.offer.title,
            "company": target.company,
            "domain": target.domain,
            "url": target.url,
            "application_url": target.offer.application_url or target.offer.url,
        }
        if contact is not None:
            entry.update(
                {
                    "email": contact.email,
                    "score": contact.score,
                    "contact_source": contact.source_url,
                }
            )
        if result is not None:
            entry.update({"message_id": result.message_id, "error": result.error})
        self.report.append(entry)

    def _add_manual_apply(self, offer: JobOffer) -> None:
        self.report.append(
            {
                "status": "manual_apply",
                "reason": "no se pudo resolver el dominio de la empresa",
                "source": offer.source,
                "title": offer.title,
                "company": offer.company,
                "domain": "",
                "url": offer.url,
                "application_url": offer.application_url or offer.url,
            }
        )

    def write_report(self) -> Path:
        report_dir = self.config.storage.report_dir
        report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = report_dir / f"report_{stamp}.json"
        payload = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": self.config.app.dry_run,
            "stats": self.stats.as_dict(),
            "config": config_summary(self.config),
            "entries": self.report,
        }
        ensure_parent(path)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

        manual = [entry for entry in self.report if entry.get("status") == "manual_apply"]
        if manual:
            csv_path = report_dir / f"manual_apply_{stamp}.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["company", "title", "source", "url", "application_url", "reason"],
                    extrasaction="ignore",
                )
                writer.writeheader()
                writer.writerows(manual)
            self.logger.info("Candidaturas manuales pendientes: %s", csv_path)

        self.logger.info("Informe de ejecución: %s", path)
        return path

    def print_summary(self) -> None:
        stats = self.stats
        self.logger.info("=" * 58)
        self.logger.info("RESUMEN DE LA EJECUCIÓN")
        self.logger.info("=" * 58)
        self.logger.info("  Ofertas encontradas      : %d", stats.offers_found)
        self.logger.info("  Empresas objetivo        : %d", stats.targets_found)
        self.logger.info("  Empresas analizadas      : %d", stats.companies_analyzed)
        self.logger.info("  Contactos encontrados    : %d", stats.contacts_found)
        self.logger.info("  Enviados con éxito       : %d", stats.sent)
        self.logger.info("  Simulados (dry-run)      : %d", stats.simulated)
        self.logger.info("  Fallidos                 : %d", stats.failed)
        self.logger.info("  Omitidos (ya vistos)     : %d", stats.skipped)
        self.logger.info("  Suprimidos               : %d", stats.suppressed)
        self.logger.info("  Sin email                : %d", stats.no_email)
        self.logger.info("  Candidatura manual       : %d", stats.manual_apply)
        self.logger.info("=" * 58)
