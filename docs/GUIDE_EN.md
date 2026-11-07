# Job Hunter — Didactic Guide

This guide explains **how the script works internally** and why it is organised
this way. It is meant to be read from top to bottom so you can understand the
whole flow and modify it safely.

- [1. Philosophy and boundaries](#1-philosophy-and-boundaries)
- [2. Architecture](#2-architecture)
- [3. Full run flow](#3-full-run-flow)
- [4. Module by module](#4-module-by-module)
- [5. Configuration explained](#5-configuration-explained)
- [6. Job providers](#6-job-providers)
- [7. Company domain resolution](#7-company-domain-resolution)
- [8. Email extraction and scoring](#8-email-extraction-and-scoring)
- [9. History, statuses and limits](#9-history-statuses-and-limits)
- [10. Building and sending the email](#10-building-and-sending-the-email)
- [11. Reports and manual applications](#11-reports-and-manual-applications)
- [12. The command line](#12-the-command-line)
- [13. Your first run, step by step](#13-your-first-run-step-by-step)
- [14. Extending the project](#14-extending-the-project)
- [15. Tests and quality](#15-tests-and-quality)
- [16. GitHub GitLab mirror](#16-github-gitlab-mirror)
- [17. ZIP release](#17-zip-release)
- [18. Troubleshooting and legal notes](#18-troubleshooting-and-legal-notes)

---

## 1. Philosophy and boundaries

Job Hunter does not try to “automate 100 %” of a job application. It automates
the repetitive parts and leaves the important decisions to you:

- **It does automate**: searching for offers, deduplicating them, finding the
  company website, locating professional emails, preparing the message and
  sending it with limits.
- **It does not automate**: deciding whether the job fits you, inventing
  experience, bypassing website protections or emailing personal addresses.

`dry_run` is the main safety switch: it walks the whole flow without opening an
SMTP connection. You can review exactly what would have been sent.

The second key piece is the **history with statuses**. An email only counts as
“already processed” when its status is `enviado` (sent). Simulations and failures
can be retried. This fixes the old script's behaviour, which treated a
simulation as if the email had been sent.

---

## 2. Architecture

```text
job_hunter.py                  ← compatibility: calls jobhunter.cli.main()
└── jobhunter/
    ├── cli.py                 ← parses arguments, validates and starts Runner
    ├── config.py              ← YAML → Pydantic, migration and validation
    ├── logging_setup.py       ← console + rotating file logs
    ├── runner.py              ← brain: search, resolve, extract, send
    ├── providers/
    │   ├── base.py            ← JobProvider interface and text filters
    │   ├── arbeitnow.py       ← public API
    │   ├── remotive.py        ← public API
    │   ├── himalayas.py       ← public API
    │   ├── adzuna.py          ← keyed API
    │   ├── jooble.py          ← keyed API
    │   ├── ats.py             ← Greenhouse, Lever, Workable, Ashby, Personio
    │   ├── serpapi.py         ← optional legal web search
    │   └── registry.py        ← builds the provider list
    ├── http.py                ← requests + robots.txt + cache + retries
    ├── extract.py             ← emails, links and scoring
    ├── resolve.py             ← real company domain
    ├── storage.py             ← CSV history, suppression and locking
    ├── mailer.py              ← EmailMessage and SMTP
    └── models.py              ← JobOffer, Contact, SendResult, RunStats
```

The idea is **separation of responsibilities**:

- Providers only know how to turn an API into `JobOffer` objects.
- The resolver only knows how to turn a `JobOffer` into a domain.
- The extractor only knows how to turn HTML into `Contact` objects.
- The mailer only knows how to turn a `Contact` into a sent or simulated email.
- The runner coordinates everything and applies limits.
- Storage is the single source of truth about what has already been sent.

That means you can change a provider without touching sending, or change the
template without touching search.

---

## 3. Full run flow

```mermaid
flowchart TD
    A[job_hunter.py] --> B[cli.main]
    B --> C[load_config]
    C --> D[validate_runtime]
    D -->|errors| E[Exit with code 2]
    D -->|ok| F[Runner]
    F --> G[HistoryStore.acquire]
    G --> H[collect_offers]
    H --> I[build_targets]
    I --> J{Domain resolved?}
    J -->|no| K[manual_apply CSV]
    J -->|yes| L[ContactExtractor.extract]
    L --> M{Emails?}
    M -->|no| N[report no_email]
    M -->|yes| O[Filters: history, suppression, limits]
    O --> P[Mailer.send]
    P --> Q[HistoryStore.append]
    Q --> R[write_report]
    R --> S[print_summary]
```

In pseudocode:

```python
config = load_config("config.yaml")
validate_runtime(config)
runner = Runner(config)
stats = runner.run()
```

Inside `Runner.run()`:

```python
with lock:
    processed = store.load_processed()      # sent only
    suppression = store.load_suppression()

    if quiet_hours():
        return

    offers = collect_offers()               # providers + hidden market
    targets = build_targets(offers)         # one company per domain
    process_targets(targets, processed, suppression)
    write_report()
```

---

## 4. Module by module

### `models.py`

Defines small, explicit structures:

- `JobOffer`: a job offer or a hidden-market company.
- `Contact`: a found email, its source URL and its score.
- `SendResult`: the result of an attempt (`enviado`, `simulado`, `fallido`).
- `RunStats`: counters for the run.

`JobOffer.kind` distinguishes `job` (a specific offer) from `company` (a
spontaneous application).

### `config.py`

It does three things:

1. **Loads** the YAML.
2. **Expands** environment variables with `${VAR}` and `${VAR:-default}`.
3. **Migrates** the old format and **validates** it with Pydantic v2.

Migration keeps an old `config.yaml` working:

```yaml
# Old format
dry_run: true
smtp: { ... }
candidate: { ... }
search:
  keywords: "Python"
  location: "Madrid"
```

Internally it becomes:

```yaml
app:
  dry_run: true
search:
  keywords: ["Python"]
  location: ["Madrid"]
candidate:
  email: "..."   # taken from smtp.user
storage:
  history_file: "data/enviados_log.csv"
```

`validate_runtime()` checks what Pydantic cannot know: placeholders, CV
existence, SMTP credentials, provider keys, etc. When `dry_run=false`, the CV
and credentials become mandatory.

### `http.py`

A polite HTTP client:

- Identifiable User-Agent.
- Connection and read timeouts.
- Exponential-backoff retries.
- Honours `Retry-After`.
- Response-size limit.
- Optional on-disk cache.
- Checks `robots.txt` before downloading HTML.
- A small per-host rate limiter to avoid bursts.

Providers use `get_json()` (APIs); the extractor and resolver use `get()` (HTML
pages).

### `providers/`

Every provider implements:

```python
class JobProvider(ABC):
    name: str

    def search(self, keyword: str, location: str, limit: int) -> list[JobOffer]:
        ...
```

The registry decides which providers to build from configuration:

```python
providers = build_providers(config, http)
```

If one provider fails, the runner catches the error and continues with the rest.
A broken provider must not break the whole run.

### `resolve.py`

Turns an offer into the company domain. This is one of the trickiest parts,
because job boards do not always expose the real company website.

### `extract.py`

Walks the company website and returns contacts sorted by relevance. It includes
heuristics to discover contact, careers, team and legal pages.

### `storage.py`

- CSV history with headers and statuses.
- `filelock` locking to prevent two simultaneous runs.
- Suppression list.
- Old-history migration.
- CSV formula-injection protection.

### `mailer.py`

Builds a modern `EmailMessage`, attaches the PDF, adds the privacy notice and
sends over SMTP with retries. In `dry_run` it never connects.

### `runner.py`

Coordinates everything and applies limits:

- per-run maximum,
- per-day maximum (real sends only),
- per-company maximum,
- delay between sends,
- quiet hours,
- deduplication by domain.

### `cli.py`

Turns arguments into effective configuration, validates and launches the runner.
It also implements `--validate-config`, `--show-config`, `--list-providers` and
`--version`.

---

## 5. Configuration explained

### `app`

| Field | Purpose |
| --- | --- |
| `dry_run` | When `true`, nothing real is sent |
| `require_confirmation` | Asks for confirmation before a real send |
| `max_sends_per_run` | Cap of sends/simulations per run |
| `max_sends_per_day` | Cap of real sends per day |
| `max_emails_per_company` | Maximum emails per company |
| `send_delay_seconds` | Random delay between sends |
| `quiet_hours` | Window during which nothing is sent |
| `request_delay_seconds` | Delay between HTTP requests |
| `respect_robots_txt` | Enforces `robots.txt` |
| `cache_ttl_hours` | HTTP cache hours (`0` disables it) |

### `smtp`

| Field | Purpose |
| --- | --- |
| `server`, `port` | Server and port |
| `security` | `starttls`, `ssl` or `none` |
| `user`, `password` | Credentials; prefer environment variables |
| `timeout` | SMTP timeout |
| `from_name` | Visible sender name |
| `reply_to` | Reply address |

If `security` is omitted, it is inferred: port 465 → `ssl`; anything else →
`starttls`.

### `candidate`

| Field | Purpose |
| --- | --- |
| `name` | Your name |
| `role_title` | Role you are targeting |
| `cv_path` | Path to the PDF |
| `email` | Alternative Reply-To |
| `links` | Portfolio, GitHub, LinkedIn… |

### `search`

| Field | Purpose |
| --- | --- |
| `keywords`, `location` | Queries; accept a string or a list |
| `max_results_per_query` | Cap per provider and query |
| `company_domains` | Manual company → domain map |
| `resolve_from_offer_page` | Try to get the domain from the offer page |
| `try_domain_guesses` | Try common domains and verify them |
| `job_board_domains` | Domains that are job boards, not companies |
| `providers` | Which providers are active |
| `hidden_market` | Companies and queries for spontaneous applications |

### `filters`

Controls which emails are accepted:

- `exclude_domains`: domains that are not companies.
- `blacklist_email_domains`: example or tracker domains.
- `excluded_email_patterns`: regex for `noreply`, `postmaster`, etc.
- `high_priority_tokens`: `rrhh`, `talent`, `careers`, `empleo`…
- `min_contact_score`: minimum score to accept a contact.
- `skip_role_accounts`: discard generic accounts.

### `email`

Text and HTML templates. Available placeholders:

```text
{name} {role_title} {company} {source_url} {job_title}
{location} {date} {links} {privacy_notice}
```

If a template uses an unknown key, it is left as-is instead of breaking the run.

### `storage`

History, suppression, cache and report paths. Relative paths are resolved
against the directory containing `config.yaml`.

---

## 6. Job providers

### No-key APIs

- **Arbeitnow**: `https://www.arbeitnow.com/api/job-board-api`
- **Remotive**: `https://remotive.com/api/remote-jobs`
- **Himalayas**: `https://himalayas.app/jobs/api`

They are queried by `keyword`, filtered by text and location, and converted into
`JobOffer` objects.

### Public ATS

- **Greenhouse**: `boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`
- **Lever**: `api.lever.co/v0/postings/{slug}?mode=json`
- **Workable**: `apply.workable.com/api/v1/widget/accounts/{slug}?details=true`
- **Ashby**: `api.ashbyhq.com/posting-api/job-board/{slug}`
- **Personio**: `{slug}.jobs.personio.de/xml`

Advantage: these APIs are designed for consuming job posts, not scraping Google.
They are more stable and more legal.

### Keyed APIs

- **Adzuna**: free plan; set `app_id` and `app_key`.
- **Jooble**: set `api_key`.
- **SerpAPI**: structured, legal web search. Used to discover ATS offers and
  hidden-market companies, and to resolve domains.

If you enable a provider without credentials, it is skipped with a warning; the
run continues.

---

## 7. Company domain resolution

The resolver tries this order:

1. **Domain already provided by the provider** (for example, an ATS entry with
   `domain`).
2. **Offer URL**, if it is not a job board.
3. **Manual map** `search.company_domains`.
4. **Links on the offer page**: external links that look like the company site,
   careers, about, etc.
5. **JSON-LD**: `Organization.url`, `sameAs`, etc. Technical domains such as
   `schema.org` and social networks are ignored.
6. **SerpAPI**, if configured.
7. **Domain heuristic**: try `company.com`, `company.es`, etc. and verify that
   the page title/name matches the company.

If nothing works, the offer goes to `manual_apply_*.csv`. That is better than
emailing the wrong domain.

Manual map example:

```yaml
search:
  company_domains:
    "Acme": "acme.com"
    "Acme Ltd": "acme.co.uk"
```

Keys are normalised (lowercase, no spaces or punctuation), so `"Acme, Ltd."` and
`"acme ltd"` are treated as the same company.

---

## 8. Email extraction and scoring

The extractor:

1. Starts at the company URL.
2. Looks for emails in:
   - `mailto:` links,
   - visible text,
   - `data-email` attributes,
   - `email` metadata,
   - JSON-LD.
3. Discovers internal contact, careers, team, about and legal links.
4. Adds common paths (`/contacto`, `/careers`, `/empleo`, etc.).
5. Visits up to `max_pages_per_company` pages.
6. Scores each email.

Approximate scoring:

- `rrhh`, `talent`, `careers`, `empleo`… → +12
- `contacto`, `info`, `hola`… → +5
- `support`, `soporte` → −4
- Careers page → +5
- Contact page → +3
- Legal page → −2
- Blocked generic account → −50

Emails are sorted from highest to lowest score, and only the first
`max_emails_per_company` are used.

Emails are validated with `email-validator`, normalised to lowercase, and
example domains, image filenames and `noreply`-style accounts are discarded.

---

## 9. History, statuses and limits

The history is a CSV with these columns:

```text
email,empresa,dominio,url,fuente,keyword,location,fecha,estado,message_id,error
```

Statuses:

| Status | Meaning | Retried? |
| --- | --- | --- |
| `enviado` | SMTP accepted the message | No |
| `simulado` | Dry-run; nothing was sent | Yes |
| `fallido` | SMTP or message-building error | Yes |

`load_processed()` only returns emails with status `enviado`. That is the main
fix compared with the old script.

Limits:

- `max_sends_per_run`: counts sends + simulations in this run.
- `max_sends_per_day`: counts only real sends for the current day.
- `max_emails_per_company`: limits how many contacts are used per company.
- `quiet_hours`: when active during that window, nothing real is sent.

The history is protected by a lock (`data/enviados_log.csv.lock`). If the program
crashes, the lock may remain; delete it only when you are sure no other run is
active.

The suppression list accepts:

```text
person@company.com
company.com
@company.com
*.subdomain.com
*@company.com
```

---

## 10. Building and sending the email

The mailer:

1. Validates that the CV exists and starts with `%PDF`.
2. Renders subject, text and HTML.
3. Adds the privacy notice.
4. Builds an `EmailMessage` with:
   - `From`, `To`, `Subject`, `Date`, `Message-ID`, `Reply-To`;
   - text body and HTML alternative;
   - attached CV.
5. In `dry_run`, logs the email and returns `simulado`.
6. In a real send, connects with `SMTP` or `SMTP_SSL`, runs `starttls` when
   needed, `login`, `send_message`, and retries on transient errors.

Authentication errors and rejected recipients are not retried: they are recorded
as `fallido` with details.

---

## 11. Reports and manual applications

Each run generates:

- `data/reports/report_YYYYMMDD_HHMMSS.json`: summary configuration, statistics
  and one entry per offer/contact with its status.
- `data/reports/manual_apply_YYYYMMDD_HHMMSS.csv`: offers whose domain could not
  be resolved.

Statuses you will see in the report:

`enviado`, `simulado`, `fallido`, `omitido` (already processed), `suprimido`,
`no_email`, `manual_apply`, `error`.

The manual CSV is a to-do list: open it, visit each offer and apply by hand. You
can also add the domain to `company_domains` so the next run resolves it
automatically.

---

## 12. The command line

```bash
python job_hunter.py --help
```

Main options:

| Option | Effect |
| --- | --- |
| `--config PATH` | Use another YAML |
| `--dry-run` | Force simulation |
| `--send` | Force real sending |
| `--yes` | Do not ask for confirmation |
| `--max-sends N` | Run cap |
| `--max-per-company N` | Emails per company |
| `--keywords K` | Replace keywords (repeatable) |
| `--location L` | Replace locations (repeatable) |
| `--limit N` | Results per query |
| `--providers a,b` | Enable only those providers |
| `--no-hidden-market` | Disable spontaneous applications |
| `--validate-config` | Validate and exit |
| `--show-config` | Show config without secrets |
| `--list-providers` | Provider status |
| `--log-level` | Log level |

Exit codes:

- `0`: successful run (no failures).
- `1`: send failures or unexpected error.
- `2`: invalid configuration or confirmation rejected.
- `130`: interrupted with Ctrl+C.

---

## 13. Your first run, step by step

```bash
# 1. Environment
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Configuration
cp config.example.yaml config.yaml
cp .env.example .env
# edit config.yaml and .env

# 3. CV
cp /path/to/your/cv.pdf ./cv.pdf

# 4. Validation
python job_hunter.py --validate-config

# 5. Providers
python job_hunter.py --list-providers

# 6. Simulation with few results
python job_hunter.py --dry-run --limit 5 --max-sends 3

# 7. Review data/reports/
ls data/reports/

# 8. If everything makes sense, try one controlled real send
python job_hunter.py --send --max-sends 1 --max-per-company 1
```

Before a real send, check:

- that the CV is the right one;
- that the SMTP account uses an app password;
- that keywords and locations are reasonable;
- that `company_domains` contains important companies;
- that the suppression list is up to date;
- that the privacy notice is appropriate for your case.

---

## 14. Extending the project

### Add a provider

1. Create `jobhunter/providers/myprovider.py`.
2. Subclass `JobProvider` and implement `search()`.
3. Return `JobOffer` with `source`, `title`, `company`, `url` and, when known,
   `company_domain`.
4. Add configuration in `config.py`.
5. Register it in `providers/registry.py`.
6. Add a test with a `FakeHttp`.

Minimal example:

```python
from ..models import JobOffer
from .base import JobProvider, keyword_matches


class MyProvider(JobProvider):
    name = "myprovider"

    def __init__(self, http):
        self.http = http

    def search(self, keyword, location, limit):
        data = self.http.get_json("https://api.example.com/jobs")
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

### Change email scoring

Edit `filters.high_priority_tokens`, `medium_priority_tokens`,
`low_priority_tokens` or `min_contact_score` in YAML. No code change needed.

### Add a contact path

Edit `FALLBACK_PATHS` in `jobhunter/extract.py` or add links from the website.

### Change the email copy

Edit `email.plain_template`, `email.html_template` and
`email.subject_template` in YAML. Available placeholders are listed in section 5.

---

## 15. Tests and quality

```bash
pytest
ruff check jobhunter job_hunter.py tests
```

The suite covers:

- configuration migration and validation;
- environment-variable expansion;
- email extraction and scoring;
- history statuses and suppression list;
- dry-run and simulated SMTP sending;
- parsing for every provider;
- domain resolution;
- CLI and a full run without network.

Tests **make no real requests**: they use `FakeHttp` and `monkeypatch`.

---

## 16. GitHub GitLab mirror

The repository is synchronised in both directions.

### GitHub → GitLab

Workflow: `.github/workflows/mirror-to-gitlab.yml`.

It needs a `GITLAB_TOKEN` secret on GitHub:

1. In GitLab, create a **project access token** with the `write_repository` scope.
2. In GitHub, add the secret:

   ```bash
   gh secret set GITLAB_TOKEN --repo BENDER35/job-hunter
   ```

3. The workflow fetches, checks whether GitLab already has the SHA, and if not,
   pushes `main` and tags.

### GitLab → GitHub

Job: `mirror_to_github` in `.gitlab-ci.yml`.

It needs a file-type variable `GITHUB_DEPLOY_KEY`:

1. Generate a key:

   ```bash
   ssh-keygen -t ed25519 -C "gitlab-mirror" -f ~/.ssh/gitlab-mirror -N ""
   ```

2. Add the public key as a **deploy key with write access** on GitHub:

   ```bash
   gh repo deploy-key add ~/.ssh/gitlab-mirror.pub \
     --repo BENDER35/job-hunter --allow-write --title "GitLab mirror"
   ```

3. In GitLab, create the file-type variable:

   ```bash
   glab variable set GITHUB_DEPLOY_KEY --type file --repo BENDER_5000/job-hunter < ~/.ssh/gitlab-mirror
   ```

4. The job configures SSH, checks the remote SHA and only pushes when needed.

### How the loop is avoided

Each side checks the SHA before pushing:

```bash
remote_sha=$(git ls-remote "$REMOTE" refs/heads/main | cut -f1)
if [ "$remote_sha" = "$LOCAL_SHA" ]; then
  echo "Destination already has this commit; nothing to do."
  exit 0
fi
```

So the outbound push triggers the return workflow, but it exits immediately
because the SHA is already present.

### Verify the mirror

```bash
git ls-remote https://github.com/BENDER35/job-hunter.git refs/heads/main
git ls-remote https://gitlab.com/BENDER_5000/job-hunter.git refs/heads/main
```

Both SHAs must match.

---

## 17. ZIP release

The ZIP is built only from code and documentation, without secrets or personal
data:

```bash
VERSION=1.0.0
mkdir -p dist
git archive --format=zip --prefix="job-hunter-${VERSION}/" \
  -o "dist/job-hunter-${VERSION}.zip" HEAD
```

If you have not committed yet, use `zip` with exclusions:

```bash
zip -r dist/job-hunter-1.0.0.zip . \
  -x '.git/*' '.venv/*' 'venv/*' 'data/*' 'dist/*' \
     'config.yaml' 'cv.pdf' '.env' '*.log' '*.zip'
```

Publish on GitHub:

```bash
gh release create v1.0.0 dist/job-hunter-1.0.0.zip \
  --repo BENDER35/job-hunter \
  --title "Job Hunter v1.0.0" \
  --notes-file RELEASE_NOTES.md
```

Publish on GitLab:

```bash
glab release create v1.0.0 dist/job-hunter-1.0.0.zip \
  --repo BENDER_5000/job-hunter \
  --name "Job Hunter v1.0.0" \
  --notes-file RELEASE_NOTES.md
```

Check assets:

```bash
gh release view v1.0.0 --repo BENDER35/job-hunter --json assets
glab release view v1.0.0 --repo BENDER_5000/job-hunter
```

---

## 18. Troubleshooting and legal notes

### The script sends nothing

Check, in order:

1. `app.dry_run` is not `true`.
2. `max_sends_per_run` and `max_sends_per_day` are not 0.
3. You are not inside `quiet_hours`.
4. The emails are not in `do_not_contact.txt`.
5. They are not already `enviado` in the history.
6. The CV exists and is a PDF.

### SMTP

- Gmail: use an app password, not your normal password.
- Port 587 with `starttls`; port 465 with `ssl`.
- If your network blocks SMTP, try another port or network.
- `security: none` only in trusted environments.

### No emails found

- Add the domain to `company_domains`.
- Add `careers_url` under `hidden_market.companies`.
- Enable SerpAPI.
- Check whether the website loads emails via JavaScript; in that case the manual
  CSV is the correct outcome.

### Legal notes

- Only email professional addresses published for contact purposes.
- Include an opt-out route and honour it.
- Do not send indiscriminate bulk email.
- Do not harvest personal data at scale.
- Respect `robots.txt`, terms of service and GDPR.
- The software does not guarantee data accuracy or that your application will be
  accepted.

---

Questions? Open an issue on
[GitHub](https://github.com/BENDER35/job-hunter/issues) or
[GitLab](https://gitlab.com/BENDER_5000/job-hunter/-/issues).
