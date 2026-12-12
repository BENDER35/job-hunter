# Mirror Status
- GitHub: https://github.com/BENDER35/sc_trab_1
- GitLab: https://gitlab.com/BENDER_5000/sc_trab_1

This project is mirrored between GitHub and GitLab for backup and accessibility.


**Búsqueda de empleo semi-automatizada con envío controlado y trazable de candidaturas.**

Job Hunter consulta APIs públicas de empleo y ATS (Arbeitnow, Remotive, Himalayas,
Greenhouse, Lever, Workable, Ashby, Personio), resuelve la web real de cada
empresa, extrae correos de contacto de RRHH y envía tu CV por SMTP. También
permite trabajar el **mercado oculto** con candidaturas espontáneas a empresas
que tú elijas.

> [!IMPORTANT]
> Este proyecto está pensado para **candidaturas personales y legítimas**. No es
> una herramienta de spam. Respeta los términos de cada web, la normativa de
> protección de datos (RGPD/LOPDGDD), el `robots.txt` y las listas de supresión.
> Usa siempre el modo simulación (`dry_run: true`) antes de enviar nada real.

---

## ✨ Qué incluye

- 🔍 **Proveedores sin clave**: Arbeitnow, Remotive y Himalayas.
- 🏢 **ATS públicos**: Greenhouse, Lever, Workable, Ashby y Personio.
- 🔑 **Proveedores opcionales**: Adzuna, Jooble y SerpAPI.
- 🌐 **Resolución del dominio real** de la empresa (mapa manual, enlaces de la
  oferta, JSON-LD, SerpAPI y heurística verificada).
- 📧 **Extracción robusta de emails**: `mailto:`, texto, `data-email`, JSON-LD,
  subpáginas de contacto/careers/equipo y puntuación de relevancia.
- 📨 **SMTP moderno**: `EmailMessage`, StartTLS/SSL, timeout, reintentos,
  `Message-ID`, `Date`, `Reply-To` y cabecera identificativa.
- 🛡️ **Seguridad y privacidad**: límites por ejecución, día y empresa, horario
  silencioso, lista de supresión (`do_not_contact.txt`), confirmación previa,
  validación del CV y aviso de privacidad en el correo.
- 🧾 **Historial CSV con estados**: solo los envíos reales (`enviado`) cuentan
  como procesados; los `simulado` y `fallido` se pueden reintentar.
- 📊 **Informes**: JSON por ejecución y CSV de candidaturas que deben hacerse a
  mano cuando no se encuentra un dominio fiable.
- 🧪 **Pruebas y lint**: `pytest` + `ruff`, con CI en GitHub Actions y GitLab CI.

---

## 📁 Estructura del proyecto

```text
.
├── job_hunter.py              # Punto de entrada compatible
├── jobhunter/                 # Paquete principal
│   ├── cli.py                 # Argumentos y comandos
│   ├── config.py              # Validación, migración y valores por defecto
│   ├── runner.py              # Orquestación de la ejecución
│   ├── http.py                # HTTP educado, robots.txt, caché y reintentos
│   ├── extract.py             # Extracción y puntuación de emails
│   ├── resolve.py             # Dominio real de la empresa
│   ├── mailer.py              # Construcción y envío SMTP
│   ├── storage.py             # Historial, supresión y migración
│   ├── logging_setup.py       # Logs de consola y fichero rotativo
│   └── providers/             # APIs de empleo, ATS y SerpAPI
├── config.example.yaml        # Plantilla de configuración
├── docs/GUIA_ES.md            # Guía didáctica en español
├── docs/GUIDE_EN.md           # Didactic guide in English
├── tests/                     # Suite de pruebas
└── .github/workflows/         # CI y espejo a GitLab
```

---

## 🚀 Instalación rápida

Requisitos: **Python 3.11 o superior** y una cuenta SMTP.

```bash
git clone https://github.com/BENDER35/job-hunter.git
cd job-hunter

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
# o, para desarrollo:
pip install -r requirements-dev.txt
```

También puedes instalarlo como comando:

```bash
pip install -e .
job-hunter --help
```

---

## ⚙️ Configuración

1. Copia la plantilla y edítala:

   ```bash
   cp config.example.yaml config.yaml
   cp .env.example .env
   ```

2. Coloca tu CV en PDF en la raíz (por defecto `cv.pdf`).

3. Rellena `candidate`, `smtp` y `search` en `config.yaml`.

4. Para Gmail, activa la verificación en dos pasos y crea una
   [contraseña de aplicación](https://myaccount.google.com/apppasswords).
   Guarda la contraseña en `.env` o en una variable de entorno, nunca en Git:

   ```bash
   set -a; source .env; set +a
   ```

5. Empieza siempre en simulación:

   ```yaml
   app:
     dry_run: true
     require_confirmation: true
   ```

6. Valida la configuración sin salir a la red:

   ```bash
   python job_hunter.py --validate-config
   python job_hunter.py --list-providers
   ```

> `config.yaml`, `.env`, `cv.pdf` y `data/` están en `.gitignore`. No los subas
> nunca a GitHub ni a GitLab.

### Variables de entorno

La configuración admite `${VAR}`, `${VAR:-valor_por_defecto}` y se expande de
forma recursiva. Las más habituales:

| Variable | Uso |
| --- | --- |
| `SMTP_USER` / `SMTP_PASSWORD` | Credenciales SMTP |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | Proveedor Adzuna |
| `JOOBLE_API_KEY` | Proveedor Jooble |
| `SERPAPI_API_KEY` | Búsqueda web legal con SerpAPI |

---

## ▶️ Uso

```bash
# Simulación completa (recomendado para empezar)
python job_hunter.py

# Forzar simulación aunque el YAML diga lo contrario
python job_hunter.py --dry-run

# Envío real, con confirmación interactiva
python job_hunter.py --send

# Envío real sin preguntar (CI o tareas programadas)
python job_hunter.py --send --yes

# Ajustes puntuales
python job_hunter.py --keywords "Python" --keywords "Backend" \
  --location "España" --limit 10 --max-sends 5 --max-per-company 1

# Solo algunos proveedores
python job_hunter.py --providers arbeitnow,remotive,ats

# Desactivar el mercado oculto en esta ejecución
python job_hunter.py --no-hidden-market
```

### Comandos útiles

| Comando | Descripción |
| --- | --- |
| `--validate-config` | Valida el YAML y los datos obligatorios |
| `--show-config` | Muestra la configuración sin secretos |
| `--list-providers` | Indica qué proveedores están activos/disponibles |
| `--log-level DEBUG` | Log detallado |
| `--version` | Versión instalada |

### Qué hace una ejecución

1. Carga y valida `config.yaml` (incluida la migración del formato antiguo).
2. Consulta los proveedores configurados para cada palabra clave y ubicación.
3. Deduplica ofertas y resuelve el dominio real de cada empresa.
4. Visita la web, descubre páginas de contacto/careers y extrae emails.
5. Puntúa los contactos y descarta cuentas genéricas o bloqueadas.
6. Comprueba historial, supresión, límites y horario silencioso.
7. Envía (o simula) el correo con el CV adjunto.
8. Guarda el historial, el informe JSON y el CSV de candidaturas manuales.

El detalle paso a paso está en **[docs/GUIA_ES.md](docs/GUIA_ES.md)**.

---

## 🔌 Proveedores

| Proveedor | Clave | Notas |
| --- | --- | --- |
| Arbeitnow | No | API pública de empleo |
| Remotive | No | Empleo remoto |
| Himalayas | No | Empleo remoto |
| Greenhouse | No | `boards-api.greenhouse.io` |
| Lever | No | `api.lever.co` |
| Workable | No | `apply.workable.com` |
| Ashby | No | `api.ashbyhq.com` |
| Personio | No | XML público por empresa |
| Adzuna | Sí | Plan gratuito en developer.adzuna.com |
| Jooble | Sí | jooble.org/api/about |
| SerpAPI | Sí | serpapi.com (búsqueda legal) |

Para ATS, añade las empresas que te interesen:

```yaml
search:
  providers:
    ats:
      enabled: true
      companies:
        - ats: "greenhouse"
          slug: "stripe"
          name: "Stripe"
          domain: "stripe.com"
```

Para el mercado oculto, puedes fijar empresas y consultas:

```yaml
search:
  hidden_market:
    enabled: true
    companies:
      - name: "Acme"
        domain: "acme.com"
        careers_url: "https://acme.com/careers"
    use_serpapi: false
```

---

## 🧾 Historial, informes y supresión

- `data/enviados_log.csv`: una fila por intento, con estado
  `enviado`, `simulado` o `fallido`.
- `data/reports/report_*.json`: estadísticas y detalle de cada ejecución.
- `data/reports/manual_apply_*.csv`: ofertas cuyo dominio no se pudo resolver.
- `data/do_not_contact.txt`: lista de supresión. Acepta emails, dominios,
  `@dominio`, `*.dominio` y `*@dominio`.

Solo `estado == "enviado"` cuenta como procesado. Si haces una simulación o un
envío falla, el email se puede volver a intentar en la siguiente ejecución.

---

## 🧪 Desarrollo y pruebas

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

ruff check jobhunter job_hunter.py tests
pytest
```

La CI de GitHub ejecuta lint y tests en Python 3.11, 3.12 y 3.13. GitLab CI
hace lo mismo en su espejo.

---

## 🔁 Espejo GitHub ↔ GitLab

El repositorio se mantiene sincronizado en dos direcciones:

- **GitHub → GitLab**: `.github/workflows/mirror-to-gitlab.yml`.
- **GitLab → GitHub**: `.gitlab-ci.yml`.

Ambos usan un guardia por SHA para no crear bucles: si el destino ya tiene el
commit, el trabajo termina sin hacer push. Las credenciales se guardan como
secretos/variables de CI, nunca en el código.

- GitHub: secreto `GITLAB_TOKEN` (project access token con `write_repository`).
- GitLab: variable de tipo fichero `GITHUB_DEPLOY_KEY` (deploy key con permiso
  de escritura en el repo de GitHub).

Instrucciones completas en **[docs/GUIA_ES.md](docs/GUIA_ES.md#espejo-entre-github-y-gitlab)**.

---

## 🩺 Problemas frecuentes

| Síntoma | Solución |
| --- | --- |
| `Configuración inválida` | Revisa los campos marcados; copia de nuevo `config.example.yaml` |
| `No existe el CV` | Coloca `cv.pdf` o ajusta `candidate.cv_path` |
| `SMTPAuthenticationError` | Usa una contraseña de aplicación, no la del correo |
| No encuentra emails | Añade `company_domains`, activa SerpAPI o revisa `careers_url` |
| Muchas candidaturas manuales | Revisa `manual_apply_*.csv`; añade dominios al mapa manual |
| `robots.txt` bloquea | Es comportamiento correcto; usa el CSV manual o la web oficial |
| No envía nada | Comprueba `dry_run`, límites, horario silencioso y supresión |

---

## ⚖️ Legal y ético

- Envía solo a direcciones profesionales publicadas con fines de contacto.
- Incluye siempre una vía para solicitar la baja y atiende las solicitudes.
- No extraigas datos personales masivamente ni revendas información.
- Respeta `robots.txt`, los términos de uso y la legislación aplicable.
- El modo simulación existe para que revises todo antes de enviar.

Este software se distribuye **tal cual**, sin garantía. Tú eres responsable del
uso que hagas de él.

---

## 📄 Licencia

MIT. Consulta [LICENSE](LICENSE).

---

## 🌍 English

English documentation: **[README.en.md](README.en.md)** and
**[docs/GUIDE_EN.md](docs/GUIDE_EN.md)**.

## Uso en Windows

- **WSL2 (recomendado):** `wsl --install`, después abre Ubuntu y ejecuta los scripts `.sh` como en Linux.
- **PowerShell nativo:** los scripts de espejo tienen versión `.ps1` en `scripts/`:

```powershell
$env:GITLAB_TOKEN = "tu-token-de-gitlab"
.\scripts\mirror-to-gitlab.ps1
$env:GH_TOKEN = "tu-token-de-github"
.\scripts\mirror-to-github.ps1
```

- Si el script principal solo existe en Bash, ejecútalo desde WSL o Git Bash.


## Uso en Android

- **Termux (recomendado):** instala Termux desde F-Droid y ejecuta `pkg update && pkg install git openssh`; después clona el repositorio con `git clone <url>`.
- **Scripts de espejo para Termux:** están en `scripts/` con el sufijo `.termux.sh`:

```bash
export GITLAB_TOKEN="tu-token-de-gitlab"
./scripts/mirror-to-gitlab.termux.sh
export GH_TOKEN="tu-token-de-github"
./scripts/mirror-to-github.termux.sh
```

- Los scripts `.sh` originales también funcionan en Termux. Si alguna herramienta requiere escritorio, usa `proot-distro install ubuntu`.


## Versión Windows (.NET)

El espejo también está implementado en C#/.NET 10 en `dotnet/MirrorNet`:

```powershell
cd dotnet\MirrorNet
dotnet publish -c Release -r win-x64 --self-contained false
$env:GITLAB_TOKEN = "tu-token-de-gitlab"
.\bin\Release\net10.0\win-x64\publish\MirrorNet.exe --to=gitlab
$env:GH_TOKEN = "tu-token-de-github"
.\bin\Release\net10.0\win-x64\publish\MirrorNet.exe --to=github
```

Los repositorios de destino ya vienen configurados en `mirror.json`; también puedes indicarlos con `--repo=owner/name.git`.

<!-- PLATAFORMAS:INICIO -->
## Plataformas: Windows · Android (APK) · Termux y espejo GitHub <-> GitLab

| Plataforma | Versión en este repo | Uso |
|---|---|---|
| Linux | Programa principal del repo (`job_hunter.py`) | Ejecuta el programa como indica el README principal |
| Windows | `windows/job-hunter.cmd` / `windows/job-hunter.ps1` | `powershell -ExecutionPolicy Bypass -File windows\job-hunter.ps1 --list` · `windows\job-hunter.cmd` |
| Android (APK) | `android/job-hunter.apk` (WebView + puente a Termux) | Instala el APK y pulsa «Ejecutar en Termux» (requiere Termux de F-Droid) |
| Termux | `termux/job-hunter.sh` | `bash termux/job-hunter.sh --install` · `bash termux/job-hunter.sh --list` · `bash termux/job-hunter.sh --run 1` |

- **Espejo bidireccional automático:** GitHub: https://github.com/BENDER35/job-hunter · GitLab: https://gitlab.com/BENDER_5000/job-hunter
- GitLab → GitHub: *push mirror* nativo de GitLab (Settings → Repository → Mirroring) + respaldo `mirror-pull-gitlab.yml`.
- GitHub → GitLab: workflow `mirror-to-gitlab.yml` + `scripts/mirror.sh --to gitlab` (sin `--force`; si diverge, avisa).
- Verificar sin escribir: `bash scripts/mirror.sh --to gitlab --verify` y `bash scripts/mirror.sh --to github --verify`.
- Detalle completo y comandos de compilación: [`PLATAFORMAS.md`](PLATAFORMAS.md).
<!-- PLATAFORMAS:FIN -->
