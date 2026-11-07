# Guía didáctica de Job Hunter

Esta guía explica **cómo funciona el script por dentro** y por qué está
organizado así. Está pensada para que puedas leerla de principio a fin, entender
el flujo completo y modificarlo con seguridad.

- [1. Filosofía y límites](#1-filosofía-y-límites)
- [2. Arquitectura](#2-arquitectura)
- [3. Flujo completo de una ejecución](#3-flujo-completo-de-una-ejecución)
- [4. Módulo por módulo](#4-módulo-por-módulo)
- [5. La configuración explicada](#5-la-configuración-explicada)
- [6. Proveedores de ofertas](#6-proveedores-de-ofertas)
- [7. Resolución del dominio de la empresa](#7-resolución-del-dominio-de-la-empresa)
- [8. Extracción y puntuación de emails](#8-extracción-y-puntuación-de-emails)
- [9. Historial, estados y límites](#9-historial-estados-y-límites)
- [10. Construcción y envío del correo](#10-construcción-y-envío-del-correo)
- [11. Informes y candidaturas manuales](#11-informes-y-candidaturas-manuales)
- [12. La línea de comandos](#12-la-línea-de-comandos)
- [13. Tu primera ejecución, paso a paso](#13-tu-primera-ejecución-paso-a-paso)
- [14. Cómo extender el proyecto](#14-cómo-extender-el-proyecto)
- [15. Pruebas y calidad](#15-pruebas-y-calidad)
- [16. Espejo entre GitHub y GitLab](#16-espejo-entre-github-y-gitlab)
- [17. Release en ZIP](#17-release-en-zip)
- [18. Problemas frecuentes y legalidad](#18-problemas-frecuentes-y-legalidad)

---

## 1. Filosofía y límites

Job Hunter no intenta “automatizar el 100 %” de una candidatura. Intenta
automatizar las partes repetitivas y dejar las decisiones importantes en tus
manos:

- **Sí automatiza**: buscar ofertas, deduplicarlas, encontrar la web de la
  empresa, localizar emails profesionales, preparar el correo y enviarlo con
  límites.
- **No automatiza**: decidir si la oferta encaja contigo, inventar experiencia,
  saltarse protecciones de una web ni enviar a direcciones personales.

El modo `dry_run` es la pieza central de seguridad: recorre todo el flujo, pero
no abre una conexión SMTP. Puedes revisar exactamente qué se habría enviado.

La segunda pieza clave es el **historial con estados**. Un email solo se
considera “ya procesado” si el estado es `enviado`. Las simulaciones y los
fallos se pueden reintentar. Esto corrige el comportamiento del script antiguo,
que trataba una simulación como si hubiera enviado el correo.

---

## 2. Arquitectura

```text
job_hunter.py                  ← compatibilidad: llama a jobhunter.cli.main()
└── jobhunter/
    ├── cli.py                 ← parsea argumentos, valida y arranca Runner
    ├── config.py              ← YAML → Pydantic, migración y validación
    ├── logging_setup.py       ← consola + fichero rotativo
    ├── runner.py              ← cerebro: busca, resuelve, extrae, envía
    ├── providers/
    │   ├── base.py            ← interfaz JobProvider y filtros de texto
    │   ├── arbeitnow.py       ← API pública
    │   ├── remotive.py        ← API pública
    │   ├── himalayas.py       ← API pública
    │   ├── adzuna.py          ← API con clave
    │   ├── jooble.py          ← API con clave
    │   ├── ats.py             ← Greenhouse, Lever, Workable, Ashby, Personio
    │   ├── serpapi.py         ← búsqueda web legal opcional
    │   └── registry.py        ← construye la lista de proveedores
    ├── http.py                ← requests + robots.txt + caché + reintentos
    ├── extract.py             ← emails, enlaces y puntuación
    ├── resolve.py             ← dominio real de la empresa
    ├── storage.py             ← historial CSV, supresión y bloqueo
    ├── mailer.py              ← EmailMessage y SMTP
    └── models.py              ← JobOffer, Contact, SendResult, RunStats
```

La idea es **separar responsabilidades**:

- Los proveedores solo saben convertir una API en `JobOffer`.
- El resolver solo sabe convertir una `JobOffer` en un dominio.
- El extractor solo sabe convertir HTML en `Contact`.
- El mailer solo sabe convertir un `Contact` en un correo enviado o simulado.
- El runner coordina todo y aplica límites.
- El almacenamiento es la única fuente de verdad sobre lo ya enviado.

Así puedes cambiar un proveedor sin tocar el envío, o cambiar la plantilla sin
tocar la búsqueda.

---

## 3. Flujo completo de una ejecución

```mermaid
flowchart TD
    A[job_hunter.py] --> B[cli.main]
    B --> C[load_config]
    C --> D[validate_runtime]
    D -->|errores| E[Salir con código 2]
    D -->|ok| F[Runner]
    F --> G[HistoryStore.acquire]
    G --> H[collect_offers]
    H --> I[build_targets]
    I --> J{¿dominio resuelto?}
    J -->|no| K[manual_apply CSV]
    J -->|sí| L[ContactExtractor.extract]
    L --> M{¿emails?}
    M -->|no| N[report no_email]
    M -->|sí| O[Filtros: historial, supresión, límites]
    O --> P[Mailer.send]
    P --> Q[HistoryStore.append]
    Q --> R[write_report]
    R --> S[print_summary]
```

En pseudocódigo:

```python
config = load_config("config.yaml")
validate_runtime(config)
runner = Runner(config)
stats = runner.run()
```

Y dentro de `Runner.run()`:

```python
with lock:
    processed = store.load_processed()      # solo enviados
    suppression = store.load_suppression()

    if es_hora_silenciosa():
        return

    offers = collect_offers()               # proveedores + mercado oculto
    targets = build_targets(offers)         # una empresa por dominio
    process_targets(targets, processed, suppression)
    write_report()
```

---

## 4. Módulo por módulo

### `models.py`

Define estructuras pequeñas y explícitas:

- `JobOffer`: una oferta o una empresa del mercado oculto.
- `Contact`: un email encontrado, con su URL de origen y su puntuación.
- `SendResult`: resultado de un intento (`enviado`, `simulado`, `fallido`).
- `RunStats`: contadores de la ejecución.

`JobOffer.kind` distingue `job` (oferta concreta) de `company` (candidatura
espontánea).

### `config.py`

Hace tres cosas:

1. **Carga** el YAML.
2. **Expande** variables de entorno con `${VAR}` y `${VAR:-default}`.
3. **Migra** el formato antiguo y **valida** con Pydantic v2.

La migración permite que un `config.yaml` de la versión anterior siga
funcionando:

```yaml
# Antiguo
dry_run: true
smtp: { ... }
candidate: { ... }
search:
  keywords: "Python"
  location: "Madrid"
```

Se convierte internamente en:

```yaml
app:
  dry_run: true
search:
  keywords: ["Python"]
  location: ["Madrid"]
candidate:
  email: "..."   # se toma de smtp.user
storage:
  history_file: "data/enviados_log.csv"
```

`validate_runtime()` comprueba lo que Pydantic no puede saber: placeholders,
existencia del CV, credenciales SMTP, claves de proveedores, etc. Si
`dry_run=false`, el CV y las credenciales son obligatorios.

### `http.py`

Un cliente HTTP “educado”:

- User-Agent identificable.
- Timeout de conexión y de lectura.
- Reintentos con backoff exponencial.
- Respeta `Retry-After`.
- Límite de tamaño de respuesta.
- Caché en disco opcional.
- Comprueba `robots.txt` antes de descargar HTML.
- Un pequeño rate-limit por host para no hacer ráfagas.

Los proveedores usan `get_json()` (APIs); el extractor y el resolver usan
`get()` (páginas HTML).

### `providers/`

Cada proveedor implementa:

```python
class JobProvider(ABC):
    name: str

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        ...
```

El registro decide qué proveedores construir según la configuración:

```python
providers = build_providers(config, http)
```

Si un proveedor falla, el runner lo captura y sigue con los demás. Un proveedor
roto no debe tumbar toda la ejecución.

### `resolve.py`

Convierte una oferta en el dominio de la empresa. Es uno de los puntos más
delicados, porque los portales de empleo no siempre exponen la web real.

### `extract.py`

Recorre la web de la empresa y devuelve contactos ordenados por relevancia.
Incluye heurísticas para encontrar páginas de contacto, careers, equipo, aviso
legal, etc.

### `storage.py`

- Historial CSV con cabecera y estados.
- Bloqueo con `filelock` para evitar dos ejecuciones simultáneas.
- Lista de supresión.
- Migración del historial antiguo.
- Protección contra inyección de fórmulas en CSV.

### `mailer.py`

Construye un `EmailMessage` moderno, adjunta el PDF, añade el aviso de
privacidad y envía por SMTP con reintentos. En `dry_run` no conecta.

### `runner.py`

Orquesta todo y aplica los límites:

- máximo por ejecución,
- máximo por día (solo envíos reales),
- máximo por empresa,
- pausa entre envíos,
- horario silencioso,
- deduplicación por dominio.

### `cli.py`

Traduce argumentos a configuración efectiva, valida y lanza el runner. También
implementa `--validate-config`, `--show-config`, `--list-providers` y
`--version`.

---

## 5. La configuración explicada

### `app`

| Campo | Para qué sirve |
| --- | --- |
| `dry_run` | Si es `true`, no se envía nada real |
| `require_confirmation` | Pide confirmación antes de un envío real |
| `max_sends_per_run` | Tope de envíos/simulaciones por ejecución |
| `max_sends_per_day` | Tope de envíos reales por día |
| `max_emails_per_company` | Emails máximos por empresa |
| `send_delay_seconds` | Pausa aleatoria entre envíos |
| `quiet_hours` | Franja en la que no se envía |
| `request_delay_seconds` | Pausa entre peticiones HTTP |
| `respect_robots_txt` | Obliga a respetar `robots.txt` |
| `cache_ttl_hours` | Horas de caché HTTP (`0` la desactiva) |

### `smtp`

| Campo | Para qué sirve |
| --- | --- |
| `server`, `port` | Servidor y puerto |
| `security` | `starttls`, `ssl` o `none` |
| `user`, `password` | Credenciales; mejor con variables de entorno |
| `timeout` | Timeout de SMTP |
| `from_name` | Nombre visible del remitente |
| `reply_to` | Dirección de respuesta |

Si no indicas `security`, se infiere: puerto 465 → `ssl`; el resto →
`starttls`.

### `candidate`

| Campo | Para qué sirve |
| --- | --- |
| `name` | Tu nombre |
| `role_title` | Puesto al que aspiras |
| `cv_path` | Ruta al PDF |
| `email` | Reply-To alternativo |
| `links` | Portfolio, GitHub, LinkedIn… |

### `search`

| Campo | Para qué sirve |
| --- | --- |
| `keywords`, `location` | Consultas; aceptan string o lista |
| `max_results_per_query` | Tope por proveedor y consulta |
| `company_domains` | Mapa manual empresa → dominio |
| `resolve_from_offer_page` | Intenta sacar el dominio de la página de la oferta |
| `try_domain_guesses` | Prueba dominios habituales y los verifica |
| `job_board_domains` | Dominios que son portales, no empresas |
| `providers` | Qué proveedores están activos |
| `hidden_market` | Empresas y consultas de candidatura espontánea |

### `filters`

Controla qué emails se aceptan:

- `exclude_domains`: dominios que no son empresas.
- `blacklist_email_domains`: dominios de ejemplo o trackers.
- `excluded_email_patterns`: regex para `noreply`, `postmaster`, etc.
- `high_priority_tokens`: `rrhh`, `talent`, `careers`, `empleo`…
- `min_contact_score`: puntuación mínima para aceptar un contacto.
- `skip_role_accounts`: descarta cuentas genéricas.

### `email`

Plantillas en texto y HTML. Los placeholders disponibles son:

```text
{name} {role_title} {company} {source_url} {job_title}
{location} {date} {links} {privacy_notice}
```

Si una plantilla usa una clave desconocida, se deja tal cual en lugar de romper
la ejecución.

### `storage`

Rutas de historial, supresión, caché e informes. Las rutas relativas se
resuelven respecto a la carpeta de `config.yaml`.

---

## 6. Proveedores de ofertas

### APIs sin clave

- **Arbeitnow**: `https://www.arbeitnow.com/api/job-board-api`
- **Remotive**: `https://remotive.com/api/remote-jobs`
- **Himalayas**: `https://himalayas.app/jobs/api`

Se consultan por `keyword`, se filtran por texto y ubicación y se convierten en
`JobOffer`.

### ATS públicos

- **Greenhouse**: `boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`
- **Lever**: `api.lever.co/v0/postings/{slug}?mode=json`
- **Workable**: `apply.workable.com/api/v1/widget/accounts/{slug}?details=true`
- **Ashby**: `api.ashbyhq.com/posting-api/job-board/{slug}`
- **Personio**: `{slug}.jobs.personio.de/xml`

Ventaja: son APIs pensadas para consumir ofertas, no scraping de Google. Son más
estables y legales.

### APIs con clave

- **Adzuna**: plan gratuito; configura `app_id` y `app_key`.
- **Jooble**: configura `api_key`.
- **SerpAPI**: búsqueda web estructurada y legal. Se usa para descubrir ofertas
  en ATS y empresas del mercado oculto, y para resolver dominios.

Si activas un proveedor sin credenciales, se omite con un aviso; la ejecución
continúa.

---

## 7. Resolución del dominio de la empresa

El resolver prueba en este orden:

1. **Dominio que ya trae el proveedor** (por ejemplo, ATS configurado con
   `domain`).
2. **URL de la oferta**, si no es un portal de empleo.
3. **Mapa manual** `search.company_domains`.
4. **Enlaces de la página de la oferta**: busca enlaces externos que parezcan la
   web de la empresa, careers, about, etc.
5. **JSON-LD**: `Organization.url`, `sameAs`, etc. Se ignoran dominios técnicos
   como `schema.org` y redes sociales.
6. **SerpAPI**, si está configurado.
7. **Heurística de dominios**: prueba `empresa.com`, `empresa.es`, etc. y
   verifica que el título/nombre de la web coincida con la empresa.

Si nada funciona, la oferta va a `manual_apply_*.csv`. Eso es preferible a
enviar a un dominio equivocado.

Ejemplo de mapa manual:

```yaml
search:
  company_domains:
    "Acme": "acme.com"
    "Acme S.L.": "acme.es"
```

La clave se normaliza (minúsculas, sin espacios ni puntuación), así que
`"Acme, S.L."` y `"acme sl"` se consideran la misma empresa.

---

## 8. Extracción y puntuación de emails

El extractor:

1. Empieza en la URL de la empresa.
2. Busca emails en:
   - enlaces `mailto:`,
   - texto visible,
   - atributos `data-email`,
   - metadatos `email`,
   - JSON-LD.
3. Descubre enlaces internos de contacto, careers, equipo, about, legal.
4. Añade rutas habituales (`/contacto`, `/careers`, `/empleo`, etc.).
5. Visita hasta `max_pages_per_company` páginas.
6. Puntúa cada email.

Puntuación aproximada:

- `rrhh`, `talent`, `careers`, `empleo`… → +12
- `contacto`, `info`, `hola`… → +5
- `support`, `soporte` → −4
- Página de careers → +5
- Página de contacto → +3
- Página legal → −2
- Cuenta genérica bloqueada → −50

Se ordenan de mayor a menor puntuación y se envían solo los primeros
`max_emails_per_company`.

Los emails se validan con `email-validator`, se normalizan a minúsculas y se
descartan dominios de ejemplo, imágenes y cuentas tipo `noreply`.

---

## 9. Historial, estados y límites

El historial es un CSV con estas columnas:

```text
email,empresa,dominio,url,fuente,keyword,location,fecha,estado,message_id,error
```

Estados:

| Estado | Significado | ¿Se reintenta? |
| --- | --- | --- |
| `enviado` | SMTP aceptó el mensaje | No |
| `simulado` | Dry-run; no se envió | Sí |
| `fallido` | Error de SMTP o de construcción | Sí |

`load_processed()` solo devuelve emails con estado `enviado`. Esa es la
corrección principal respecto al script antiguo.

Límites:

- `max_sends_per_run`: cuenta envíos + simulaciones de esta ejecución.
- `max_sends_per_day`: cuenta solo envíos reales del día actual.
- `max_emails_per_company`: limita cuántos contactos se usan por empresa.
- `quiet_hours`: si está activo y es la hora indicada, no se envía nada real.

El historial se protege con un lock (`data/enviados_log.csv.lock`). Si el
programa se cierra mal, puede quedar el lock; bórralo solo si estás seguro de que
no hay otra ejecución.

La lista de supresión acepta:

```text
persona@empresa.es
empresa.es
@empresa.es
*.subdominio.es
*@empresa.es
```

---

## 10. Construcción y envío del correo

El mailer:

1. Valida que el CV exista y empiece por `%PDF`.
2. Renderiza asunto, texto y HTML.
3. Añade el aviso de privacidad.
4. Construye un `EmailMessage` con:
   - `From`, `To`, `Subject`, `Date`, `Message-ID`, `Reply-To`;
   - cuerpo de texto y alternativa HTML;
   - CV adjunto.
5. En `dry_run`, registra el correo y devuelve `simulado`.
6. En envío real, conecta con `SMTP` o `SMTP_SSL`, hace `starttls` si procede,
   `login`, `send_message`, y reintenta ante errores temporales.

Errores de autenticación o destinatario rechazado no se reintentan: se registran
como `fallido` con el detalle.

---

## 11. Informes y candidaturas manuales

Cada ejecución genera:

- `data/reports/report_YYYYMMDD_HHMMSS.json`: configuración resumida, estadísticas
  y una entrada por oferta/contacto con su estado.
- `data/reports/manual_apply_YYYYMMDD_HHMMSS.csv`: ofertas sin dominio resuelto.

Estados que verás en el informe:

`enviado`, `simulado`, `fallido`, `omitido` (ya procesado), `suprimido`,
`no_email`, `manual_apply`, `error`.

El CSV manual es una lista de trabajo: ábrelo, visita cada oferta y presenta la
candidatura a mano. También puedes añadir el dominio a `company_domains` para que
la próxima ejecución lo resuelva automáticamente.

---

## 12. La línea de comandos

```bash
python job_hunter.py --help
```

Opciones principales:

| Opción | Efecto |
| --- | --- |
| `--config RUTA` | Usa otro YAML |
| `--dry-run` | Fuerza simulación |
| `--send` | Fuerza envío real |
| `--yes` | No pide confirmación |
| `--max-sends N` | Tope de la ejecución |
| `--max-per-company N` | Emails por empresa |
| `--keywords K` | Sustituye palabras clave (repetible) |
| `--location L` | Sustituye ubicaciones (repetible) |
| `--limit N` | Resultados por consulta |
| `--providers a,b` | Activa solo esos proveedores |
| `--no-hidden-market` | Desactiva candidaturas espontáneas |
| `--validate-config` | Valida y sale |
| `--show-config` | Muestra la config sin secretos |
| `--list-providers` | Estado de proveedores |
| `--log-level` | Nivel de log |

Códigos de salida:

- `0`: ejecución correcta (sin fallos).
- `1`: hubo fallos de envío o error inesperado.
- `2`: configuración inválida o confirmación rechazada.
- `130`: interrumpido con Ctrl+C.

---

## 13. Tu primera ejecución, paso a paso

```bash
# 1. Entorno
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Configuración
cp config.example.yaml config.yaml
cp .env.example .env
# edita config.yaml y .env

# 3. CV
cp /ruta/a/tu/cv.pdf ./cv.pdf

# 4. Validación
python job_hunter.py --validate-config

# 5. Proveedores
python job_hunter.py --list-providers

# 6. Simulación con pocos resultados
python job_hunter.py --dry-run --limit 5 --max-sends 3

# 7. Revisa data/reports/
ls data/reports/

# 8. Si todo tiene sentido, prueba un envío real controlado
python job_hunter.py --send --max-sends 1 --max-per-company 1
```

Antes de un envío real, revisa:

- que el CV es el correcto;
- que la cuenta SMTP usa contraseña de aplicación;
- que las palabras clave y ubicaciones son razonables;
- que `company_domains` tiene las empresas importantes;
- que la lista de supresión está al día;
- que el aviso de privacidad es adecuado para tu caso.

---

## 14. Cómo extender el proyecto

### Añadir un proveedor

1. Crea `jobhunter/providers/miproveedor.py`.
2. Hereda de `JobProvider` e implementa `search()`.
3. Devuelve `JobOffer` con `source`, `title`, `company`, `url` y, si la tienes,
   `company_domain`.
4. Añade la configuración en `config.py`.
5. Regístralo en `providers/registry.py`.
6. Añade un test con un `FakeHttp`.

Ejemplo mínimo:

```python
from ..models import JobOffer
from .base import JobProvider, keyword_matches


class MiProveedor(JobProvider):
    name = "miproveedor"

    def __init__(self, http):
        self.http = http

    def search(self, keyword, location, limit):
        data = self.http.get_json("https://api.ejemplo.com/jobs")
        offers = []
        for item in (data or {}).get("jobs", []):
            if not keyword_matches(item["title"], keyword):
                continue
            offers.append(
                JobOffer(
                    source=self.name,
                    title=item["title"],
                    company=item["company"],
                    url=item["url"],
                    location=item.get("location", ""),
                )
            )
        return offers[:limit]
```

### Cambiar la puntuación de emails

Edita `filters.high_priority_tokens`, `medium_priority_tokens`,
`low_priority_tokens` o `min_contact_score` en el YAML. No hace falta tocar
código.

### Añadir una ruta de contacto

Edita `FALLBACK_PATHS` en `jobhunter/extract.py` o añade enlaces desde la web.

### Cambiar el correo

Edita `email.plain_template`, `email.html_template` y
`email.subject_template` en el YAML. Los placeholders disponibles están en la
sección 5.

---

## 15. Pruebas y calidad

```bash
pytest
ruff check jobhunter job_hunter.py tests
```

La suite cubre:

- migración y validación de configuración;
- expansión de variables de entorno;
- extracción y puntuación de emails;
- estados del historial y lista de supresión;
- dry-run y envío SMTP simulado;
- parseo de todos los proveedores;
- resolución de dominios;
- CLI y ejecución completa sin red.

Las pruebas **no hacen peticiones reales**: usan `FakeHttp` y `monkeypatch`.

---

## 16. Espejo entre GitHub y GitLab

El repositorio se sincroniza en ambos sentidos.

### GitHub → GitLab

Workflow: `.github/workflows/mirror-to-gitlab.yml`.

Necesita el secreto `GITLAB_TOKEN` en GitHub:

1. En GitLab, crea un **project access token** con scope `write_repository`.
2. En GitHub, añade el secreto:

   ```bash
   gh secret set GITLAB_TOKEN --repo BENDER35/job-hunter
   ```

3. El workflow hace fetch, comprueba si GitLab ya tiene el SHA y, si no, hace
   push de `main` y de los tags.

### GitLab → GitHub

Job: `mirror_to_github` en `.gitlab-ci.yml`.

Necesita la variable de tipo fichero `GITHUB_DEPLOY_KEY`:

1. Genera una clave:

   ```bash
   ssh-keygen -t ed25519 -C "gitlab-mirror" -f ~/.ssh/gitlab-mirror -N ""
   ```

2. Añade la clave pública como **deploy key con write access** en GitHub:

   ```bash
   gh repo deploy-key add ~/.ssh/gitlab-mirror.pub \
     --repo BENDER35/job-hunter --allow-write --title "GitLab mirror"
   ```

3. En GitLab, crea la variable de tipo fichero:

   ```bash
   glab variable set GITHUB_DEPLOY_KEY --type file --repo BENDER_5000/job-hunter < ~/.ssh/gitlab-mirror
   ```

4. El job configura SSH, comprueba el SHA remoto y hace push solo si hace falta.

### Cómo se evita el bucle

Cada lado comprueba el SHA antes de empujar:

```bash
remote_sha=$(git ls-remote "$REMOTE" refs/heads/main | cut -f1)
if [ "$remote_sha" = "$LOCAL_SHA" ]; then
  echo "El destino ya tiene este commit; nada que hacer."
  exit 0
fi
```

Así, el push de ida dispara el workflow de vuelta, pero este termina
inmediatamente porque el SHA ya está presente.

### Verificar el espejo

```bash
git ls-remote https://github.com/BENDER35/job-hunter.git refs/heads/main
git ls-remote https://gitlab.com/BENDER_5000/job-hunter.git refs/heads/main
```

Ambos SHA deben coincidir.

---

## 17. Release en ZIP

El ZIP se construye solo con el código y la documentación, sin secretos ni
datos personales:

```bash
VERSION=1.0.0
mkdir -p dist
git archive --format=zip --prefix="job-hunter-${VERSION}/" \
  -o "dist/job-hunter-${VERSION}.zip" HEAD
```

Si aún no has hecho commit, puedes usar `zip` excluyendo:

```bash
zip -r dist/job-hunter-1.0.0.zip . \
  -x '.git/*' '.venv/*' 'venv/*' 'data/*' 'dist/*' \
     'config.yaml' 'cv.pdf' '.env' '*.log' '*.zip'
```

Publicar en GitHub:

```bash
gh release create v1.0.0 dist/job-hunter-1.0.0.zip \
  --repo BENDER35/job-hunter \
  --title "Job Hunter v1.0.0" \
  --notes-file RELEASE_NOTES.md
```

Publicar en GitLab:

```bash
glab release create v1.0.0 dist/job-hunter-1.0.0.zip \
  --repo BENDER_5000/job-hunter \
  --name "Job Hunter v1.0.0" \
  --notes-file RELEASE_NOTES.md
```

Comprobar assets:

```bash
gh release view v1.0.0 --repo BENDER35/job-hunter --json assets
glab release view v1.0.0 --repo BENDER_5000/job-hunter
```

---

## 18. Problemas frecuentes y legalidad

### El script no envía nada

Comprueba, en este orden:

1. `app.dry_run` no sea `true`.
2. `max_sends_per_run` y `max_sends_per_day` no sean 0.
3. No estés en `quiet_hours`.
4. Los emails no estén en `do_not_contact.txt`.
5. No estén ya como `enviado` en el historial.
6. El CV exista y sea PDF.

### SMTP

- Gmail: contraseña de aplicación, no la normal.
- Puerto 587 con `starttls`; 465 con `ssl`.
- Si tu red bloquea SMTP, prueba otro puerto o red.
- `security: none` solo en entornos de confianza.

### No encuentra emails

- Añade el dominio a `company_domains`.
- Añade `careers_url` en `hidden_market.companies`.
- Activa SerpAPI.
- Revisa si la web carga los emails por JavaScript; en ese caso el CSV manual es
  la salida correcta.

### Legalidad

- Envía solo a direcciones profesionales publicadas para contacto.
- Incluye una vía de baja y respétala.
- No hagas envíos masivos indiscriminados.
- No extraigas datos personales a escala.
- Respeta `robots.txt`, términos de uso y RGPD/LOPDGDD.
- El software no garantiza la exactitud de los datos ni la aceptación de tu
  candidatura.

---

¿Dudas? Abre un issue en
[GitHub](https://github.com/BENDER35/job-hunter/issues) o en
[GitLab](https://gitlab.com/BENDER_5000/job-hunter/-/issues).
