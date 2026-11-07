"""Extracción y puntuación de emails de contacto."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup
from email_validator import EmailNotValidError, validate_email

from .config import FiltersConfig
from .http import HttpClient
from .models import Contact
from .utils import (
    canonical_url,
    clean_text,
    is_http_url,
    registered_domain,
    same_site,
    url_root,
)

LOGGER = logging.getLogger(__name__)

EMAIL_RE = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)

CONTACT_LINK_RE = re.compile(
    r"contact|contacto|careers?|jobs?|empleo|empleos|trabaja|rrhh|"
    r"recursos.?humanos|talento|talent|about|nosotros|company|empresa|"
    r"legal|aviso|privacy|privacidad|equipo|team|join",
    re.IGNORECASE,
)
ROLE_ACCOUNTS = {
    "no-reply",
    "noreply",
    "postmaster",
    "abuse",
    "webmaster",
    "hostmaster",
    "dpo",
    "privacy",
    "mailer-daemon",
}
FALLBACK_PATHS = (
    "/contacto",
    "/contact",
    "/careers",
    "/jobs",
    "/empleo",
    "/trabaja-con-nosotros",
    "/join-us",
    "/about",
    "/nosotros",
    "/equipo",
    "/team",
    "/aviso-legal",
    "/legal",
)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".css", ".js")


@dataclass(slots=True)
class ExtractionMeta:
    company_name: str = ""
    pages: list[str] | None = None

    def __post_init__(self) -> None:
        if self.pages is None:
            self.pages = []


def _strip_punctuation(value: str) -> str:
    return value.strip().strip(".,;:<>()[]{}\"'`")


def normalize_email(raw: str, filters: FiltersConfig) -> str | None:
    """Limpia, valida y normaliza un email; devuelve ``None`` si no sirve."""

    value = unquote(str(raw or "")).strip()
    if value.lower().startswith("mailto:"):
        value = value[7:]
    value = value.split("?", 1)[0]
    value = _strip_punctuation(value).lower()
    if not value or "@" not in value or len(value) > 254:
        return None
    if value.endswith(IMAGE_SUFFIXES):
        return None

    try:
        validated = validate_email(value, check_deliverability=False)
    except EmailNotValidError:
        return None

    email = validated.normalized.lower()
    local, _, domain = email.partition("@")
    registered = registered_domain(domain)
    blacklist = {item.lower().lstrip("@") for item in filters.blacklist_email_domains}
    if domain in blacklist or registered in blacklist:
        return None
    for pattern in filters.excluded_email_patterns:
        try:
            if re.search(pattern, local, flags=re.IGNORECASE):
                return None
        except re.error:
            LOGGER.debug("Patrón de email inválido ignorado: %s", pattern)
    if filters.skip_role_accounts and local in ROLE_ACCOUNTS:
        return None
    return email


def _jsonld_emails(soup: BeautifulSoup) -> list[str]:
    candidates: list[str] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            candidates.extend(EMAIL_RE.findall(raw))
            continue
        stack: list[Any] = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, str) and "@" in item:
                candidates.extend(EMAIL_RE.findall(item))
    return candidates


def extract_emails_from_html(html: str, filters: FiltersConfig, base_url: str = "") -> list[str]:
    """Extrae emails de texto, ``mailto:``, atributos y JSON-LD."""

    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    candidates: list[str] = []

    for tag in soup.find_all("a", href=True):
        href = str(tag.get("href", "")).strip()
        if href.lower().startswith("mailto:"):
            payload = unquote(href[7:].split("?", 1)[0])
            candidates.extend(re.split(r"[,;]", payload))

    for tag in soup.find_all(attrs={"data-email": True}):
        candidates.append(str(tag.get("data-email", "")))
    for tag in soup.find_all("meta", attrs={"name": re.compile(r"email", re.I)}):
        content = tag.get("content")
        if content:
            candidates.append(str(content))

    candidates.extend(EMAIL_RE.findall(soup.get_text(" ", strip=True)))
    candidates.extend(_jsonld_emails(soup))

    found: set[str] = set()
    for candidate in candidates:
        email = normalize_email(candidate, filters)
        if email:
            found.add(email)
    return sorted(found)


def company_name_from_html(soup: BeautifulSoup, fallback: str = "") -> str:
    """Intenta obtener el nombre real de la empresa, no el dominio."""

    for attrs in (
        {"property": "og:site_name"},
        {"name": "application-name"},
        {"name": "apple-mobile-web-app-title"},
    ):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            name = clean_text(str(tag.get("content")))
            if name:
                return name

    title_tag = soup.find("title")
    if title_tag:
        title = clean_text(title_tag.get_text())
        if title:
            # "Contacto | Acme" -> "Acme"; "Acme — Careers" -> "Acme"
            parts = re.split(r"\s+[|·•—–-]\s+", title)
            if len(parts) > 1:
                filtered = [part for part in parts if not CONTACT_LINK_RE.search(part)]
                title = max(filtered or parts, key=len)
            if not CONTACT_LINK_RE.fullmatch(title.strip()):
                return title.strip()

    return clean_text(fallback)


def discover_links(soup: BeautifulSoup, base_url: str) -> list[str]:
    """Descubre enlaces internos de contacto, empleo, equipo o legales."""

    links: list[str] = []
    for tag in soup.find_all("a", href=True):
        href = str(tag.get("href", "")).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        text = clean_text(tag.get_text(" ", strip=True))
        if not CONTACT_LINK_RE.search(href) and not CONTACT_LINK_RE.search(text):
            continue
        target = canonical_url(urljoin(base_url, href))
        if is_http_url(target) and same_site(target, base_url):
            links.append(target)
    # Conserva el orden, elimina duplicados.
    return list(dict.fromkeys(links))


def _page_type(url: str) -> str:
    path = urlparse(url).path.lower()
    if any(token in path for token in ("career", "job", "empleo", "trabaja", "rrhh", "talent")):
        return "careers"
    if any(token in path for token in ("contact", "contacto")):
        return "contact"
    if any(token in path for token in ("legal", "aviso", "privacy", "privacidad")):
        return "legal"
    return "home"


def score_contact(email: str, source_url: str, filters: FiltersConfig) -> int:
    """Puntúa un email según su relevancia para RRHH/empleo."""

    local = email.split("@", 1)[0].lower()
    tokens = {token for token in re.split(r"[._+\-]+", local) if token}
    score = 0

    high = {token.lower() for token in filters.high_priority_tokens}
    medium = {token.lower() for token in filters.medium_priority_tokens}
    low = {token.lower() for token in filters.low_priority_tokens}

    if tokens & high:
        score += 12
    if tokens & medium:
        score += 5
    if tokens & low:
        score -= 4

    # "rrhh" dentro de "rrhh.es" ya lo cubren los tokens; "seleccion" también.
    page = _page_type(source_url)
    if page == "careers":
        score += 5
    elif page == "contact":
        score += 3
    elif page == "legal":
        score -= 2

    if local in {"info", "contacto", "contact", "hola", "hello"}:
        score += 2
    if filters.skip_role_accounts and local in ROLE_ACCOUNTS:
        score -= 50
    return score


class ContactExtractor:
    """Recorre una web corporativa y devuelve los mejores emails de contacto."""

    def __init__(
        self,
        http: HttpClient,
        filters: FiltersConfig,
        *,
        max_pages: int = 5,
        min_score: int = 0,
    ) -> None:
        self.http = http
        self.filters = filters
        self.max_pages = max(1, max_pages)
        self.min_score = min_score

    def extract(
        self,
        base_url: str,
        *,
        company: str | None = None,
    ) -> tuple[list[Contact], ExtractionMeta]:
        if not is_http_url(base_url):
            return [], ExtractionMeta(company_name=company or "")

        start = canonical_url(base_url)
        queue: list[str] = [start]
        queued = {start}
        visited: set[str] = set()
        contacts: dict[str, Contact] = {}
        meta = ExtractionMeta(company_name=company or "")

        while queue and len(visited) < self.max_pages:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)

            html = self.http.get(url)
            if not html:
                continue

            soup = BeautifulSoup(html, "html.parser")
            if not meta.company_name:
                meta.company_name = company_name_from_html(soup, fallback=url)
            meta.pages.append(url)  # type: ignore[union-attr]

            for email in extract_emails_from_html(html, self.filters, base_url=url):
                score = score_contact(email, url, self.filters)
                if score < self.min_score:
                    continue
                existing = contacts.get(email)
                if existing is None or score > existing.score:
                    contacts[email] = Contact(
                        email=email,
                        source_url=url,
                        score=score,
                        page_type=_page_type(url),
                    )

            for link in discover_links(soup, url):
                if link not in queued and len(visited) + len(queue) < self.max_pages:
                    queue.append(link)
                    queued.add(link)

            if url == start:
                root = url_root(url)
                for path in FALLBACK_PATHS:
                    link = canonical_url(urljoin(root, path))
                    if (
                        link not in queued
                        and link not in visited
                        and len(visited) + len(queue) < self.max_pages
                    ):
                        queue.append(link)
                        queued.add(link)

        ordered = sorted(contacts.values(), key=lambda contact: (-contact.score, contact.email))
        if not meta.company_name:
            meta.company_name = company or registered_domain(base_url)
        return ordered, meta


def extract_emails_with_subpages(
    base_url: str,
    http: HttpClient,
    filters: FiltersConfig,
    *,
    max_pages: int = 5,
    company: str | None = None,
) -> tuple[list[str], ExtractionMeta]:
    """Compatibilidad con la API antigua: devuelve emails y metadatos."""

    contacts, meta = ContactExtractor(
        http,
        filters,
        max_pages=max_pages,
        min_score=filters.min_contact_score,
    ).extract(base_url, company=company)
    return [contact.email for contact in contacts], meta
