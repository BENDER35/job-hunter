"""Cliente HTTP educado: robots.txt, rate-limit por host, reintentos y caché."""

from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse
from urllib.robotparser import RobotFileParser

import requests

from .utils import sha256_text

LOGGER = logging.getLogger(__name__)

HTML_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "application/xml",
    "text/xml",
)
JSON_CONTENT_TYPES = ("application/json", "text/json", "application/ld+json")


class HttpCache:
    """Caché en disco muy simple para respuestas HTML/JSON."""

    def __init__(self, directory: Path, ttl_hours: int = 24) -> None:
        self.directory = directory
        self.ttl_seconds = max(0, ttl_hours) * 3600
        self.enabled = self.ttl_seconds > 0

    def _path(self, key: str) -> Path:
        return self.directory / f"{sha256_text(key)}.cache"

    def get(self, key: str) -> str | None:
        if not self.enabled:
            return None
        path = self._path(key)
        try:
            if not path.exists():
                return None
            age = time.time() - path.stat().st_mtime
            if age > self.ttl_seconds:
                return None
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def set(self, key: str, value: str) -> None:
        if not self.enabled:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self._path(key)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(value, encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            LOGGER.debug("No se pudo escribir la caché HTTP: %s", exc)


class HostRateLimiter:
    """Impide ráfagas contra el mismo host."""

    def __init__(self, min_interval: float = 0.8, jitter: float = 0.4) -> None:
        self.min_interval = max(0.0, min_interval)
        self.jitter = max(0.0, jitter)
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        if not host:
            return
        with self._lock:
            now = time.monotonic()
            previous = self._last.get(host, 0.0)
            delay = self.min_interval - (now - previous)
            if delay > 0:
                delay += random.uniform(0, self.jitter)
                time.sleep(delay)
            self._last[host] = time.monotonic()


class HttpClient:
    """HTTP con User-Agent, timeout, reintentos, ``Retry-After`` y límite de tamaño."""

    def __init__(
        self,
        *,
        user_agent: str,
        timeout: float = 15.0,
        max_response_bytes: int = 8_000_000,
        respect_robots_txt: bool = True,
        delay_range: tuple[float, float] = (0.5, 1.5),
        cache: HttpCache | None = None,
        session: requests.Session | None = None,
        max_retries: int = 3,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_response_bytes = max(1024, max_response_bytes)
        self.respect_robots_txt = respect_robots_txt
        self.max_retries = max(1, max_retries)
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
            }
        )
        self.cache = cache
        self.rate_limiter = HostRateLimiter(
            min_interval=delay_range[0] if delay_range else 0.5,
            jitter=max(0.0, (delay_range[1] - delay_range[0]) if delay_range else 0.5),
        )
        self._robots: dict[str, RobotFileParser] = {}
        self._robots_lock = threading.Lock()

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        use_cache: bool = True,
        allow_json: bool = False,
        timeout: float | None = None,
    ) -> str | None:
        """Descarga una página y devuelve texto, o ``None`` si no es usable."""

        if not self._valid_url(url):
            return None
        if self.respect_robots_txt and not self._robots_allowed(url):
            LOGGER.info("robots.txt prohíbe acceder a %s", url)
            return None

        cache_key = f"GET {url}"
        if use_cache and self.cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                LOGGER.debug("Caché HIT %s", url)
                return cached

        expected = HTML_CONTENT_TYPES + (JSON_CONTENT_TYPES if allow_json else ())
        text = self._request_text(
            "GET",
            url,
            expected_types=expected,
            timeout=timeout,
        )
        if text is not None and use_cache and self.cache:
            self.cache.set(cache_key, text)
        return text

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        use_cache: bool = False,
        timeout: float | None = None,
    ) -> Any | None:
        """GET JSON con reintentos. No aplica robots.txt (son APIs)."""

        if not self._valid_url(url):
            return None
        if params:
            query = urlencode({k: v for k, v in params.items() if v is not None})
            url = f"{url}{'&' if '?' in url else '?'}{query}"

        cache_key = f"GETJSON {url}"
        if use_cache and self.cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                try:
                    return json.loads(cached)
                except json.JSONDecodeError:
                    pass

        text = self._request_text(
            "GET",
            url,
            expected_types=JSON_CONTENT_TYPES + ("text/plain",),
            timeout=timeout,
        )
        if text is None:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            LOGGER.warning("Respuesta JSON inválida de %s: %s", url, exc)
            return None
        if use_cache and self.cache:
            self.cache.set(cache_key, text)
        return parsed

    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        timeout: float | None = None,
    ) -> Any | None:
        if not self._valid_url(url):
            return None
        body = json.dumps(payload)
        text = self._request_text(
            "POST",
            url,
            expected_types=JSON_CONTENT_TYPES + ("text/plain",),
            body=body,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    # ------------------------------------------------------------------
    # Interno
    # ------------------------------------------------------------------

    @staticmethod
    def _decode(raw: bytes, declared: str | None) -> str:
        """Decodifica respuestas sin depender de ``response.content``.

        El contenido ya se ha consumido al leerlo por streaming, así que
        ``response.apparent_encoding`` no es fiable aquí.
        """

        if declared and declared.lower() not in {"iso-8859-1", "latin-1"}:
            try:
                return raw.decode(declared, errors="replace")
            except LookupError:
                pass

        try:
            from charset_normalizer import from_bytes

            best = from_bytes(raw).best()
            if best is not None and best.encoding:
                return raw.decode(best.encoding, errors="replace")
        except Exception:  # charset_normalizer es opcional en la práctica
            LOGGER.debug("No se pudo detectar la codificación automáticamente")

        for encoding in ("utf-8", "cp1252", "latin-1"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    @staticmethod
    def _valid_url(url: str) -> bool:
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            LOGGER.warning("URL no soportada: %s", url)
            return False
        return True

    def _request_text(
        self,
        method: str,
        url: str,
        *,
        expected_types: Iterable[str],
        body: str | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> str | None:
        host = (urlparse(url).hostname or "").lower()
        last_error: str | None = None

        for attempt in range(1, self.max_retries + 1):
            self.rate_limiter.wait(host)
            try:
                with self.session.request(
                    method,
                    url,
                    data=body,
                    headers=headers,
                    timeout=(min(5.0, self.timeout), timeout or self.timeout),
                    allow_redirects=True,
                    stream=True,
                ) as response:
                    status = response.status_code
                    if status == 429:
                        wait = self._retry_after(response, attempt)
                        LOGGER.warning(
                            "HTTP 429 en %s; esperando %.1fs (intento %d/%d)",
                            url,
                            wait,
                            attempt,
                            self.max_retries,
                        )
                        if attempt < self.max_retries:
                            time.sleep(wait)
                            continue
                        return None
                    if 500 <= status < 600:
                        wait = self._backoff(attempt)
                        LOGGER.warning(
                            "HTTP %d en %s; reintento en %.1fs (intento %d/%d)",
                            status,
                            url,
                            wait,
                            attempt,
                            self.max_retries,
                        )
                        if attempt < self.max_retries:
                            time.sleep(wait)
                            continue
                        return None
                    if 400 <= status < 500:
                        LOGGER.info("HTTP %d en %s; no se reintenta", status, url)
                        return None
                    if status != 200:
                        LOGGER.warning("HTTP %d inesperado en %s", status, url)
                        return None

                    content_type = (
                        response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    )
                    if content_type and not any(
                        content_type.startswith(item) for item in expected_types
                    ):
                        LOGGER.debug("Content-Type no soportado (%s): %s", content_type, url)
                        return None

                    declared_size = response.headers.get("Content-Length")
                    if (
                        declared_size
                        and declared_size.isdigit()
                        and int(declared_size) > self.max_response_bytes
                    ):
                        LOGGER.warning(
                            "Respuesta demasiado grande (%s bytes): %s", declared_size, url
                        )
                        return None

                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            LOGGER.warning("Respuesta truncada por tamaño: %s", url)
                            return None
                        chunks.append(chunk)

                    raw = b"".join(chunks)
                    return self._decode(raw, response.encoding)

            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                last_error = str(exc)
                wait = self._backoff(attempt)
                if attempt < self.max_retries:
                    LOGGER.warning(
                        "Error de red en %s: %s; reintento en %.1fs (intento %d/%d)",
                        url,
                        exc,
                        wait,
                        attempt,
                        self.max_retries,
                    )
                    time.sleep(wait)
                else:
                    LOGGER.error("Todos los intentos fallaron para %s: %s", url, exc)
            except requests.exceptions.RequestException as exc:
                LOGGER.error("Error HTTP no recuperable en %s: %s", url, exc)
                return None

        if last_error:
            LOGGER.debug("Último error para %s: %s", url, last_error)
        return None

    def _robots_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with self._robots_lock:
            parser = self._robots.get(origin)
            if parser is not None:
                return parser.can_fetch(self.user_agent, url)
            parser = RobotFileParser()
            try:
                response = self.session.get(
                    f"{origin}/robots.txt",
                    timeout=(3.0, 5.0),
                    allow_redirects=True,
                )
                if response.status_code == 200:
                    parser.parse(response.text.splitlines())
                elif response.status_code in {401, 403}:
                    parser.disallow_all = True
                else:
                    parser.allow_all = True
            except requests.exceptions.RequestException:
                parser.allow_all = True
            self._robots[origin] = parser
            return parser.can_fetch(self.user_agent, url)

    def _retry_after(self, response: requests.Response, attempt: int) -> float:
        header = response.headers.get("Retry-After")
        if header:
            try:
                return max(1.0, float(header))
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(header)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=UTC)
                    return max(1.0, (retry_at - datetime.now(UTC)).total_seconds())
                except (TypeError, ValueError):
                    pass
        return self._backoff(attempt)

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(60.0, (2 ** attempt) + random.uniform(0.0, 1.0))
