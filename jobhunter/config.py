"""Carga, migración y validación de ``config.yaml``.

La configuración antigua (v0.x) sigue funcionando: se normaliza antes de
validarla con Pydantic.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .utils import boolish, expand_env


class ConfigError(Exception):
    """La configuración no es válida o no se puede cargar."""


DEFAULT_PLAIN_TEMPLATE = """Estimado equipo de {company}:

Mi nombre es {name} y me pongo en contacto con ustedes en relación con la
posibilidad de incorporarme como {role_title}.

He visto su publicación {job_title} ({source_url}) y creo que mi experiencia
en desarrollo de software, automatización y sistemas backend puede aportar
valor a su equipo.

Adjunto mi currículum en PDF. Quedo a su disposición para ampliar cualquier
información o mantener una entrevista.

Un cordial saludo,
{name}
{links}
"""

DEFAULT_HTML_TEMPLATE = """<!doctype html>
<html lang="es">
  <body style="font-family: system-ui, sans-serif; line-height: 1.5; color: #222;">
    <p>Estimado equipo de <strong>{company}</strong>:</p>
    <p>
      Mi nombre es <strong>{name}</strong> y me pongo en contacto con ustedes en
      relación con la posibilidad de incorporarme como <strong>{role_title}</strong>.
    </p>
    <p>
      He visto su publicación <em>{job_title}</em>
      (<a href="{source_url}">{source_url}</a>) y creo que mi experiencia puede
      aportar valor a su equipo.
    </p>
    <p>Adjunto mi currículum en PDF. Quedo a su disposición para cualquier consulta.</p>
    <p>Un cordial saludo,<br>{name}<br>{links}</p>
  </body>
</html>
"""

DEFAULT_PRIVACY_NOTICE = (
    "Este mensaje se envía con la única finalidad de presentar una candidatura "
    "profesional. Tus datos de contacto se han obtenido de una web pública y se "
    "conservarán únicamente durante el proceso de selección. Si no deseas recibir "
    "más comunicaciones, responde a este correo con la palabra BAJA y eliminaré "
    "tus datos."
)


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class AppConfig(_Base):
    language: str = "es"
    dry_run: bool = True
    require_confirmation: bool = True
    data_dir: Path = Path("data")
    log_level: str = "INFO"
    max_sends_per_run: int = Field(20, ge=0)
    max_sends_per_day: int = Field(50, ge=0)
    max_emails_per_company: int = Field(1, ge=1)
    send_delay_seconds: tuple[float, float] = (5.0, 15.0)
    quiet_hours: tuple[str, str] | None = None
    respect_quiet_hours: bool = True
    request_timeout: float = Field(15.0, gt=0)
    request_delay_seconds: tuple[float, float] = (0.5, 1.5)
    max_response_bytes: int = Field(8_000_000, gt=0)
    respect_robots_txt: bool = True
    cache_ttl_hours: int = Field(24, ge=0)
    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 JobHunter/1.0"
    )

    @field_validator("send_delay_seconds", "request_delay_seconds", mode="before")
    @classmethod
    def _pair_of_floats(cls, value: Any) -> tuple[float, float]:
        if isinstance(value, (int, float)):
            value = [value, value]
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("debe ser un par [min, max]")
        low, high = float(value[0]), float(value[1])
        if low < 0 or high < 0 or low > high:
            raise ValueError("debe cumplir 0 <= min <= max")
        return low, high

    @field_validator("quiet_hours", mode="before")
    @classmethod
    def _quiet_hours(cls, value: Any) -> tuple[str, str] | None:
        if value in (None, "", [], ()):
            return None
        if isinstance(value, str):
            value = [part.strip() for part in value.split("-", 1)]
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("quiet_hours debe ser [inicio, fin] o 'HH:MM-HH:MM'")
        for item in value:
            _parse_hhmm(str(item))
        return str(value[0]), str(value[1])


class SmtpConfig(_Base):
    server: str = "smtp.gmail.com"
    port: int = Field(587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    user: str = ""
    password: str = ""
    timeout: float = Field(30.0, gt=0)
    from_name: str | None = None
    reply_to: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _infer_security(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("security"):
            data = dict(data)
            data["security"] = "ssl" if int(data.get("port", 587)) == 465 else "starttls"
        return data


class CandidateConfig(_Base):
    name: str = ""
    role_title: str = ""
    cv_path: Path = Path("cv.pdf")
    email: str | None = None
    links: list[str] = Field(default_factory=list)
    privacy_notice_url: str | None = None


class AdzunaConfig(_Base):
    enabled: bool = False
    app_id: str = ""
    app_key: str = ""
    country: str = "es"
    results_per_page: int = Field(50, ge=1, le=50)


class JoobleConfig(_Base):
    enabled: bool = False
    api_key: str = ""
    results_per_page: int = Field(50, ge=1, le=100)


class AtsCompanyConfig(_Base):
    ats: Literal["greenhouse", "lever", "workable", "ashby", "personio"]
    slug: str
    name: str | None = None
    domain: str | None = None
    careers_url: str | None = None


class AtsConfig(_Base):
    enabled: bool = True
    companies: list[AtsCompanyConfig] = Field(default_factory=list)


class SerpApiConfig(_Base):
    enabled: bool = False
    api_key: str = ""
    country: str = "es"
    language: str = "es"
    results_per_page: int = Field(10, ge=1, le=100)


class ProvidersConfig(_Base):
    arbeitnow: bool = True
    remotive: bool = True
    himalayas: bool = True
    adzuna: AdzunaConfig = Field(default_factory=AdzunaConfig)
    jooble: JoobleConfig = Field(default_factory=JoobleConfig)
    ats: AtsConfig = Field(default_factory=AtsConfig)
    serpapi: SerpApiConfig = Field(default_factory=SerpApiConfig)


class HiddenMarketCompany(_Base):
    name: str
    domain: str
    careers_url: str | None = None


class HiddenMarketConfig(_Base):
    enabled: bool = True
    companies: list[HiddenMarketCompany] = Field(default_factory=list)
    max_pages_per_company: int = Field(5, ge=1, le=20)
    queries: list[str] = Field(default_factory=list)
    use_serpapi: bool = False


class SearchConfig(_Base):
    keywords: list[str] = Field(default_factory=list)
    location: list[str] = Field(default_factory=list)
    remote: bool = True
    max_results_per_query: int = Field(25, ge=1, le=200)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    hidden_market: HiddenMarketConfig = Field(default_factory=HiddenMarketConfig)
    company_domains: dict[str, str] = Field(default_factory=dict)
    resolve_from_offer_page: bool = True
    try_domain_guesses: bool = True
    domain_guesses: list[str] = Field(
        default_factory=lambda: [".com", ".es", ".io", ".dev", ".ai", ".org"]
    )
    max_domain_guesses: int = Field(4, ge=0, le=20)
    job_board_domains: list[str] = Field(
        default_factory=lambda: [
            "lever.co",
            "greenhouse.io",
            "workable.com",
            "ashbyhq.com",
            "personio.de",
            "join.com",
            "remotive.com",
            "arbeitnow.com",
            "himalayas.app",
            "adzuna.com",
            "adzuna.es",
            "jooble.org",
            "remoteok.com",
            "weworkremotely.com",
            "wellfound.com",
            "linkedin.com",
            "infojobs.net",
            "indeed.com",
            "glassdoor.com",
            "glassdoor.es",
            "talent.com",
            "jobs.google.com",
        ]
    )

    @field_validator("keywords", "location", mode="before")
    @classmethod
    def _string_to_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        return [str(value)]


class FiltersConfig(_Base):
    exclude_domains: list[str] = Field(
        default_factory=lambda: [
            "linkedin.com",
            "infojobs.net",
            "indeed.com",
            "glassdoor.com",
            "glassdoor.es",
            "talent.com",
            "jooble.org",
            "adzuna.com",
            "adzuna.es",
            "facebook.com",
            "twitter.com",
            "x.com",
            "instagram.com",
            "youtube.com",
        ]
    )
    blacklist_email_domains: list[str] = Field(
        default_factory=lambda: [
            "example.com",
            "example.org",
            "example.net",
            "test.com",
            "domain.com",
            "email.com",
            "sentry.io",
            "wixpress.com",
            "w3.org",
            "schema.org",
        ]
    )
    excluded_email_patterns: list[str] = Field(
        default_factory=lambda: [
            r"^no[-_.]?reply@",
            r"^postmaster@",
            r"^abuse@",
            r"^webmaster@",
            r"^hostmaster@",
            r"^dpo@",
            r"^privacy@",
        ]
    )
    high_priority_tokens: list[str] = Field(
        default_factory=lambda: [
            "rrhh",
            "recursoshumanos",
            "talento",
            "talent",
            "recruiting",
            "recruitment",
            "seleccion",
            "jobs",
            "job",
            "careers",
            "career",
            "empleo",
            "empleos",
            "trabaja",
            "people",
        ]
    )
    medium_priority_tokens: list[str] = Field(
        default_factory=lambda: [
            "contacto",
            "contact",
            "info",
            "hola",
            "hello",
            "administracion",
            "admin",
            "office",
        ]
    )
    low_priority_tokens: list[str] = Field(default_factory=lambda: ["support", "soporte"])
    min_contact_score: int = Field(2, ge=-100, le=100)
    skip_role_accounts: bool = True


class EmailConfig(_Base):
    subject_template: str = "Candidatura: {role_title} - {name}"
    plain_template: str = DEFAULT_PLAIN_TEMPLATE
    html_template: str | None = DEFAULT_HTML_TEMPLATE
    include_privacy_notice: bool = True
    privacy_notice: str = DEFAULT_PRIVACY_NOTICE


class StorageConfig(_Base):
    history_file: Path = Path("data/enviados_log.csv")
    suppression_file: Path = Path("data/do_not_contact.txt")
    cache_dir: Path = Path("data/cache")
    report_dir: Path = Path("data/reports")


class Config(_Base):
    app: AppConfig = Field(default_factory=AppConfig)
    smtp: SmtpConfig = Field(default_factory=SmtpConfig)
    candidate: CandidateConfig = Field(default_factory=CandidateConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    filters: FiltersConfig = Field(default_factory=FiltersConfig)
    email: EmailConfig = Field(default_factory=EmailConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)


PLACEHOLDER_VALUES = {
    "tu_correo@gmail.com",
    "tu_app_password",
    "tu nombre completo",
    "your_email@gmail.com",
    "your_app_password",
    "your full name",
    "tu_usuario",
    "your_username",
    "tu_empresa",
    "example",
}


@dataclass(slots=True)
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_for_errors(self) -> None:
        if self.errors:
            raise ConfigError("; ".join(self.errors))


def _is_placeholder(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip().lower()
    if not text:
        return True
    if text in PLACEHOLDER_VALUES:
        return True
    return text.startswith(("tu_", "your_")) or "example.com" in text


def _migrate_legacy(raw: dict[str, Any]) -> dict[str, Any]:
    """Convierte el formato antiguo al nuevo sin romper configs existentes."""

    data = copy.deepcopy(raw)

    app = data.get("app")
    if not isinstance(app, dict):
        app = {}
    if "dry_run" in data:
        app.setdefault("dry_run", boolish(data.pop("dry_run"), True))
    data["app"] = app

    candidate = data.get("candidate")
    if not isinstance(candidate, dict):
        candidate = {}
    smtp = data.get("smtp")
    if not isinstance(smtp, dict):
        smtp = {}
    candidate.setdefault("email", smtp.get("user") or None)
    data["candidate"] = candidate

    search = data.get("search")
    if not isinstance(search, dict):
        search = {}
    keywords = search.get("keywords")
    if isinstance(keywords, str):
        search["keywords"] = [keywords]
    locations = search.get("location")
    if isinstance(locations, str):
        search["location"] = [locations]
    elif locations is None:
        search["location"] = []
    data["search"] = search

    data_dir = Path(str(app.get("data_dir", "data")))
    storage = data.get("storage")
    if not isinstance(storage, dict):
        storage = {}
    storage.setdefault("history_file", str(data_dir / "enviados_log.csv"))
    storage.setdefault("suppression_file", str(data_dir / "do_not_contact.txt"))
    storage.setdefault("cache_dir", str(data_dir / "cache"))
    storage.setdefault("report_dir", str(data_dir / "reports"))
    data["storage"] = storage

    if smtp:
        smtp.setdefault("from_name", candidate.get("name"))
        smtp.setdefault("reply_to", candidate.get("email") or smtp.get("user"))
        data["smtp"] = smtp

    return data


def load_config(path: str | Path = "config.yaml") -> Config:
    """Carga, expande variables de entorno, migra y valida ``config.yaml``."""

    config_path = Path(path).expanduser().resolve()
    if not config_path.exists():
        raise ConfigError(
            f"No se encontró el archivo de configuración: {config_path}. "
            "Copia config.example.yaml a config.yaml y edítalo."
        )

    try:
        with config_path.open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML inválido en {config_path}: {exc}") from exc

    if raw is None:
        raise ConfigError(f"El archivo {config_path} está vacío.")
    if not isinstance(raw, dict):
        raise ConfigError(f"El archivo {config_path} debe contener un objeto YAML.")

    raw = expand_env(raw)
    raw = _migrate_legacy(raw)
    try:
        config = Config.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError y otros
        raise ConfigError(f"Configuración inválida en {config_path}: {exc}") from exc

    _resolve_paths(config, config_path.parent)
    return config


def _resolve_paths(config: Config, base_dir: Path) -> None:
    path_fields = [
        (config.candidate, "cv_path"),
        (config.storage, "history_file"),
        (config.storage, "suppression_file"),
        (config.storage, "cache_dir"),
        (config.storage, "report_dir"),
    ]
    for obj, field_name in path_fields:
        value = getattr(obj, field_name)
        if not value.is_absolute():
            setattr(obj, field_name, (base_dir / value).resolve())


def _parse_hhmm(value: str) -> tuple[int, int]:
    try:
        hours, minutes = value.strip().split(":", 1)
        parsed = int(hours), int(minutes)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"hora inválida: {value!r}") from exc
    if not (0 <= parsed[0] <= 23 and 0 <= parsed[1] <= 59):
        raise ValueError(f"hora inválida: {value!r}")
    return parsed


def validate_runtime(config: Config, *, for_send: bool | None = None) -> ValidationReport:
    """Valida lo que Pydantic no puede saber: placeholders, CV, credenciales…"""

    if for_send is None:
        for_send = not config.app.dry_run

    report = ValidationReport()

    if _is_placeholder(config.candidate.name):
        report.errors.append("candidate.name no puede estar vacío ni ser un placeholder.")
    if _is_placeholder(config.candidate.role_title):
        report.errors.append("candidate.role_title no puede estar vacío ni ser un placeholder.")
    if not config.search.keywords:
        report.errors.append("search.keywords debe contener al menos una palabra clave.")

    if config.app.max_sends_per_run > config.app.max_sends_per_day:
        report.warnings.append(
            "max_sends_per_run es mayor que max_sends_per_day; el límite diario mandará."
        )

    if config.app.quiet_hours:
        try:
            _parse_hhmm(config.app.quiet_hours[0])
            _parse_hhmm(config.app.quiet_hours[1])
        except ValueError as exc:
            report.errors.append(str(exc))

    if for_send:
        if _is_placeholder(config.smtp.server):
            report.errors.append("smtp.server no está configurado.")
        if _is_placeholder(config.smtp.user):
            report.errors.append("smtp.user no está configurado.")
        if _is_placeholder(config.smtp.password):
            report.errors.append(
                "smtp.password no está configurado. Usa la variable de entorno SMTP_PASSWORD."
            )
        if _is_placeholder(config.candidate.email):
            report.warnings.append(
                "candidate.email está vacío; se usará smtp.user como Reply-To."
            )
        if not config.candidate.cv_path.exists():
            report.errors.append(f"No existe el CV: {config.candidate.cv_path}")
        elif config.candidate.cv_path.stat().st_size > 20 * 1024 * 1024:
            report.errors.append("El CV supera los 20 MB; Gmail y otros SMTP suelen rechazarlo.")
        if config.smtp.security == "none":
            report.warnings.append("smtp.security=none envía credenciales sin cifrar.")
    else:
        if not config.candidate.cv_path.exists():
            report.warnings.append(
                f"Modo simulación: no existe el CV {config.candidate.cv_path}; "
                "no se adjuntará, pero el flujo continuará."
            )
        if _is_placeholder(config.smtp.password):
            report.warnings.append(
                "Modo simulación: smtp.password no está configurado (no se enviará nada)."
            )

    providers = config.search.providers
    if providers.adzuna.enabled and not (providers.adzuna.app_id and providers.adzuna.app_key):
        report.warnings.append("Adzuna está activado pero faltan app_id/app_key; se omitirá.")
    if providers.jooble.enabled and not providers.jooble.api_key:
        report.warnings.append("Jooble está activado pero falta api_key; se omitirá.")
    if providers.serpapi.enabled and not providers.serpapi.api_key:
        report.warnings.append("SerpAPI está activado pero falta api_key; se omitirá.")
    if providers.ats.enabled and not providers.ats.companies:
        report.warnings.append(
            "ATS está activado pero no hay empresas en providers.ats.companies; se omitirá."
        )

    return report


def config_summary(config: Config) -> dict[str, Any]:
    """Resumen sin secretos, útil para logs y para ``--show-config``."""

    return {
        "dry_run": config.app.dry_run,
        "keywords": config.search.keywords,
        "location": config.search.location,
        "providers": {
            "arbeitnow": config.search.providers.arbeitnow,
            "remotive": config.search.providers.remotive,
            "himalayas": config.search.providers.himalayas,
            "adzuna": config.search.providers.adzuna.enabled,
            "jooble": config.search.providers.jooble.enabled,
            "ats": config.search.providers.ats.enabled,
            "serpapi": config.search.providers.serpapi.enabled,
        },
        "hidden_market": config.search.hidden_market.enabled,
        "history_file": str(config.storage.history_file),
        "max_sends_per_run": config.app.max_sends_per_run,
        "max_sends_per_day": config.app.max_sends_per_day,
    }


def default_config_path(start: Path | None = None) -> Path:
    """Busca ``config.yaml`` en el directorio actual y en la raíz del proyecto."""

    candidates: list[Path] = []
    if start:
        candidates.append(start)
    candidates.append(Path.cwd() / "config.yaml")
    candidates.append(Path(__file__).resolve().parent.parent / "config.yaml")
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]
