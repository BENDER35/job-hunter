"""Construcción y envío de candidaturas por SMTP."""

from __future__ import annotations

import contextlib
import html
import logging
import random
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from typing import Any

from . import __version__
from .config import Config, ConfigError
from .models import Contact, SendResult

LOGGER = logging.getLogger(__name__)


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_template(template: str, context: dict[str, Any], *, escape: bool = False) -> str:
    if not template:
        return ""
    values: dict[str, Any] = {}
    for key, value in context.items():
        if value is None:
            values[key] = ""
        elif escape:
            values[key] = html.escape(str(value))
        else:
            values[key] = str(value)
    try:
        return template.format_map(_SafeDict(values))
    except (ValueError, IndexError) as exc:
        LOGGER.warning("Plantilla inválida (%s): %s", exc, template[:80])
        return template


class Mailer:
    """Valida el CV, renderiza la plantilla y envía por SMTP con reintentos."""

    def __init__(self, config: Config, *, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or LOGGER
        self.dry_run = config.app.dry_run
        self.cv_path: Path = config.candidate.cv_path
        self.cv_bytes: bytes | None = None
        self._load_cv()

    def _load_cv(self) -> None:
        if not self.cv_path.exists():
            message = f"No existe el CV: {self.cv_path}"
            if self.dry_run:
                self.logger.warning("%s (modo simulación: se continúa)", message)
                return
            raise ConfigError(message)
        try:
            data = self.cv_path.read_bytes()
        except OSError as exc:
            raise ConfigError(f"No se pudo leer el CV {self.cv_path}: {exc}") from exc
        if not data.startswith(b"%PDF"):
            message = f"El CV no parece un PDF válido: {self.cv_path}"
            if self.dry_run:
                self.logger.warning("%s (modo simulación: se continúa)", message)
                return
            raise ConfigError(message)
        if len(data) > 20 * 1024 * 1024:
            raise ConfigError("El CV supera los 20 MB; el servidor SMTP puede rechazarlo.")
        self.cv_bytes = data

    def _context(
        self,
        *,
        company: str,
        source_url: str,
        job_title: str,
        location: str,
    ) -> dict[str, Any]:
        candidate = self.config.candidate
        return {
            "name": candidate.name,
            "role_title": candidate.role_title,
            "company": company,
            "source_url": source_url,
            "job_title": job_title or candidate.role_title,
            "location": location,
            "date": formatdate(localtime=True),
            "links": " | ".join(candidate.links),
            "privacy_notice": self.config.email.privacy_notice,
        }

    def build_message(
        self,
        contact: Contact,
        *,
        company: str,
        source_url: str = "",
        job_title: str = "",
        location: str = "",
    ) -> tuple[EmailMessage, str]:
        candidate = self.config.candidate
        smtp = self.config.smtp
        context = self._context(
            company=company,
            source_url=source_url or contact.source_url,
            job_title=job_title,
            location=location,
        )

        subject = render_template(self.config.email.subject_template, context).strip()
        plain = render_template(self.config.email.plain_template, context).strip()
        html_body = render_template(
            self.config.email.html_template or "",
            context,
            escape=True,
        ).strip()

        if self.config.email.include_privacy_notice and self.config.email.privacy_notice:
            plain = f"{plain}\n\n---\n{self.config.email.privacy_notice.strip()}\n"
            if html_body:
                html_body = (
                    f"{html_body}\n<hr>\n<p style=\"font-size: 12px; color: #666;\">"
                    f"{html.escape(self.config.email.privacy_notice.strip())}</p>\n"
                )

        msg = EmailMessage()
        from_name = smtp.from_name or candidate.name
        msg["From"] = formataddr((from_name, smtp.user)) if from_name else smtp.user
        msg["To"] = contact.email
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=(smtp.user.partition("@")[2] or None))
        msg["Reply-To"] = smtp.reply_to or candidate.email or smtp.user
        msg["X-Job-Hunter"] = f"job-hunter/{__version__}"
        msg.set_content(plain)
        if html_body:
            msg.add_alternative(html_body, subtype="html")
        if self.cv_bytes is not None:
            msg.add_attachment(
                self.cv_bytes,
                maintype="application",
                subtype="pdf",
                filename=self.cv_path.name,
            )
        return msg, subject

    def send(
        self,
        contact: Contact,
        *,
        company: str,
        source_url: str = "",
        job_title: str = "",
        location: str = "",
    ) -> SendResult:
        try:
            msg, subject = self.build_message(
                contact,
                company=company,
                source_url=source_url,
                job_title=job_title,
                location=location,
            )
        except Exception as exc:
            self.logger.exception("No se pudo construir el correo para %s", contact.email)
            return SendResult(email=contact.email, status="fallido", success=False, error=str(exc))

        message_id = str(msg.get("Message-ID", ""))

        if self.dry_run:
            self.logger.info(
                "[DRY-RUN] Para: %s | Empresa: %s | Asunto: %s",
                contact.email,
                company,
                subject,
            )
            self.logger.debug("[DRY-RUN] Cuerpo:\n%s", msg.get_body(preferencelist=("plain",)).get_content())
            return SendResult(
                email=contact.email,
                status="simulado",
                success=True,
                message_id=message_id,
            )

        if self.cv_bytes is None:
            return SendResult(
                email=contact.email,
                status="fallido",
                success=False,
                message_id=message_id,
                error=f"CV no disponible: {self.cv_path}",
            )

        try:
            self._smtp_send(msg)
        except smtplib.SMTPAuthenticationError as exc:
            self.logger.error("Autenticación SMTP rechazada: %s", exc)
            return SendResult(
                email=contact.email,
                status="fallido",
                success=False,
                message_id=message_id,
                error=f"SMTPAuthenticationError: {exc}",
            )
        except smtplib.SMTPRecipientsRefused as exc:
            self.logger.error("Destinatario rechazado %s: %s", contact.email, exc)
            return SendResult(
                email=contact.email,
                status="fallido",
                success=False,
                message_id=message_id,
                error=f"SMTPRecipientsRefused: {exc}",
            )
        except Exception as exc:
            self.logger.error("Fallo al enviar a %s: %s", contact.email, exc)
            self.logger.debug("Detalle del fallo SMTP", exc_info=True)
            return SendResult(
                email=contact.email,
                status="fallido",
                success=False,
                message_id=message_id,
                error=f"{type(exc).__name__}: {exc}",
            )

        self.logger.info("Enviado a %s (%s)", contact.email, message_id)
        return SendResult(
            email=contact.email,
            status="enviado",
            success=True,
            message_id=message_id,
        )

    def _smtp_send(self, msg: EmailMessage) -> None:
        smtp = self.config.smtp
        context = ssl.create_default_context()
        attempts = 3
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            server: smtplib.SMTP | smtplib.SMTP_SSL | None = None
            try:
                if smtp.security == "ssl":
                    server = smtplib.SMTP_SSL(
                        smtp.server,
                        smtp.port,
                        timeout=smtp.timeout,
                        context=context,
                    )
                else:
                    server = smtplib.SMTP(smtp.server, smtp.port, timeout=smtp.timeout)
                if smtp.security == "starttls":
                    server.starttls(context=context)
                    server.ehlo()
                elif smtp.security == "none":
                    self.logger.warning("Enviando credenciales SMTP sin TLS (security=none).")
                server.login(smtp.user, smtp.password)
                server.send_message(msg)
                return
            except smtplib.SMTPAuthenticationError:
                raise
            except smtplib.SMTPRecipientsRefused:
                raise
            except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                wait = min(30.0, (2 ** attempt) + random.uniform(0.0, 1.0))
                self.logger.warning(
                    "SMTP falló (intento %d/%d): %s; reintento en %.1fs",
                    attempt,
                    attempts,
                    exc,
                    wait,
                )
                time.sleep(wait)
            finally:
                if server is not None:
                    with contextlib.suppress(Exception):
                        server.quit()

        if last_error is not None:
            raise last_error
