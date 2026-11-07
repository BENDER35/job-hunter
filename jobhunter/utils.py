"""Utilidades pequeñas y sin dependencias del dominio."""

from __future__ import annotations

import hashlib
import html
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import tldextract

# Una sola instancia: tldextract cachea la lista de sufijos públicos.
_TLD = tldextract.TLDExtract(suffix_list_urls=())

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "referrer",
    "source",
}

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand_env(value: Any) -> Any:
    """Expande ``${VAR}`` y ``${VAR:-default}`` de forma recursiva."""

    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            return os.environ.get(name, default if default is not None else "")

        return _ENV_RE.sub(repl, value)
    if isinstance(value, list):
        return [expand_env(item) for item in value]
    if isinstance(value, dict):
        return {key: expand_env(item) for key, item in value.items()}
    return value


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    # Algunas APIs (p. ej. Greenhouse) devuelven el HTML escapado como
    # ``&lt;p&gt;``. Primero se desescapa y después se eliminan las etiquetas.
    text = html.unescape(value)
    text = re.sub(r"<[^>]+>", " ", text)
    return clean_text(html.unescape(text))


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def registered_domain(url_or_host: str) -> str:
    """Devuelve el dominio registrable (``example.com``), sin subdominios."""

    if not url_or_host:
        return ""
    host = host_of(url_or_host) or url_or_host.strip().lower()
    extracted = _TLD(host)
    if extracted.domain and extracted.suffix:
        return f"{extracted.domain}.{extracted.suffix}".lower()
    return host


def same_site(url_a: str, url_b: str) -> bool:
    domain_a = registered_domain(url_a)
    domain_b = registered_domain(url_b)
    return bool(domain_a and domain_a == domain_b)


def canonical_url(url: str) -> str:
    """Normaliza una URL para deduplicar: sin fragmento, tracking ni barra final."""

    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return url.strip()

    scheme = parsed.scheme.lower() or "https"
    host = (parsed.hostname or "").lower()
    port = parsed.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"

    path = re.sub(r"/+", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")

    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
    ]
    query.sort()
    return urlunparse((scheme, netloc, path, "", urlencode(query), ""))


def url_root(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def normalize_company_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def date_prefix() -> str:
    return datetime.now().astimezone().date().isoformat()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(value: str, default: str = "file") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return cleaned or default


def boolish(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "si", "sí", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return default
