# 🤖 Job Hunter

**Semi-automated job search with controlled, traceable application emails.**

Job Hunter queries public job APIs and ATS platforms (Arbeitnow, Remotive,
Himalayas, Greenhouse, Lever, Workable, Ashby, Personio), resolves each
company's real website, extracts HR contact emails and sends your CV over SMTP.
It also supports the **hidden job market** through spontaneous applications to
companies you choose.

> [!IMPORTANT]
> This project is meant for **personal, legitimate job applications**. It is not
> a spam tool. Respect each site's terms, data-protection law (GDPR), the
> `robots.txt` rules and suppression lists. Always start in simulation mode
> (`dry_run: true`) before sending anything real.

---

## ✨ Features

- 🔍 **No-key providers**: Arbeitnow, Remotive and Himalayas.
- 🏢 **Public ATS**: Greenhouse, Lever, Workable, Ashby and Personio.
- 🔑 **Optional providers**: Adzuna, Jooble and SerpAPI.
- 🌐 **Real company domain resolution** (manual map, offer-page links, JSON-LD,
  SerpAPI and verified guesses).
- 📧 **Robust email extraction**: `mailto:`, page text, `data-email`, JSON-LD,
  contact/careers/team subpages and relevance scoring.
- 📨 **Modern SMTP**: `EmailMessage`, StartTLS/SSL, timeouts, retries,
  `Message-ID`, `Date`, `Reply-To` and an identifying header.
- 🛡️ **Safety and privacy**: per-run, per-day and per-company limits, quiet
  hours, suppression list (`do_not_contact.txt`), confirmation prompt, CV
  validation and a privacy notice in the email.
- 🧾 **CSV history with statuses**: only real sends (`enviado`) count as
  processed; `simulado` and `fallido` can be retried.
- 📊 **Reports**: JSON per run and a CSV of applications that must be done by
  hand when no reliable domain can be found.
- 🧪 **Tests and lint**: `pytest` + `ruff`, with CI on GitHub Actions and GitLab
  CI.

---

## 📁 Project layout

```text
.
├── job_hunter.py              # Backwards-compatible entry point
├── jobhunter/                 # Main package
│   ├── cli.py                 # Arguments and commands
│   ├── config.py              # Validation, migration and defaults
│   ├── runner.py              # Run orchestration
│   ├── http.py                # Polite HTTP, robots.txt, cache and retries
│   ├── extract.py             # Email extraction and scoring
│   ├── resolve.py             # Real company domain resolution
│   ├── mailer.py              # SMTP message building and sending
│   ├── storage.py             # History, suppression and migration
│   ├── logging_setup.py       # Console and rotating-file logs
│   └── providers/             # Job APIs, ATS and SerpAPI
├── config.example.yaml        # Configuration template
├── docs/GUIA_ES.md            # Didactic guide in Spanish
├── docs/GUIDE_EN.md           # Didactic guide in English
├── tests/                     # Test suite
└── .github/workflows/         # CI and GitLab mirror
```

---

## 🚀 Quick start

Requirements: **Python 3.11+** and an SMTP account.

```bash
git clone https://github.com/BENDER35/job-hunter.git
cd job-hunter

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
# or, for development:
pip install -r requirements-dev.txt
```

You can also install it as a command:

```bash
pip install -e .
job-hunter --help
```

---

## ⚙️ Configuration

1. Copy the template and edit it:

   ```bash
   cp config.example.yaml config.yaml
   cp .env.example .env
   ```

2. Put your CV as a PDF in the project root (default: `cv.pdf`).

3. Fill in `candidate`, `smtp` and `search` in `config.yaml`.

4. For Gmail, enable two-factor authentication and create an
   [app password](https://myaccount.google.com/apppasswords). Store it in
   `.env` or an environment variable, never in Git:

   ```bash
   set -a; source .env; set +a
   ```

5. Always start in simulation mode:

   ```yaml
   app:
     dry_run: true
     require_confirmation: true
   ```

6. Validate the configuration without network access:

   ```bash
   python job_hunter.py --validate-config
   python job_hunter.py --list-providers
   ```

> `config.yaml`, `.env`, `cv.pdf` and `data/` are in `.gitignore`. Never push
> them to GitHub or GitLab.

### Environment variables

The configuration supports `${VAR}` and `${VAR:-default}`, expanded recursively.
The most common ones:

| Variable | Purpose |
| --- | --- |
| `SMTP_USER` / `SMTP_PASSWORD` | SMTP credentials |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | Adzuna provider |
| `JOOBLE_API_KEY` | Jooble provider |
| `SERPAPI_API_KEY` | Legal web search with SerpAPI |

---

## ▶️ Usage

```bash
# Full simulation (recommended first run)
python job_hunter.py

# Force simulation even if the YAML says otherwise
python job_hunter.py --dry-run

# Real send, with an interactive confirmation
python job_hunter.py --send

# Real send without prompting (CI or scheduled jobs)
python job_hunter.py --send --yes

# One-off overrides
python job_hunter.py --keywords "Python" --keywords "Backend" \
  --location "Spain" --limit 10 --max-sends 5 --max-per-company 1

# Only some providers
python job_hunter.py --providers arbeitnow,remotive,ats

# Disable the hidden market for this run
python job_hunter.py --no-hidden-market
```

### Useful commands

| Command | Description |
| --- | --- |
| `--validate-config` | Validate YAML and required data |
| `--show-config` | Show the configuration without secrets |
| `--list-providers` | Show which providers are enabled/available |
| `--log-level DEBUG` | Verbose logs |
| `--version` | Installed version |

### What a run does

1. Loads and validates `config.yaml` (including legacy-format migration).
2. Queries the configured providers for each keyword and location.
3. Deduplicates offers and resolves each company's real domain.
4. Visits the website, discovers contact/careers pages and extracts emails.
5. Scores contacts and discards generic or blocked accounts.
6. Checks history, suppression, limits and quiet hours.
7. Sends (or simulates) the email with the CV attached.
8. Saves the history, the JSON report and the manual-application CSV.

The step-by-step explanation is in **[docs/GUIDE_EN.md](docs/GUIDE_EN.md)**.

---

## 🔌 Providers

| Provider | Key | Notes |
| --- | --- | --- |
| Arbeitnow | No | Public job API |
| Remotive | No | Remote jobs |
| Himalayas | No | Remote jobs |
| Greenhouse | No | `boards-api.greenhouse.io` |
| Lever | No | `api.lever.co` |
| Workable | No | `apply.workable.com` |
| Ashby | No | `api.ashbyhq.com` |
| Personio | No | Public XML per company |
| Adzuna | Yes | Free plan at developer.adzuna.com |
| Jooble | Yes | jooble.org/api/about |
| SerpAPI | Yes | serpapi.com (legal search) |

For ATS, add the companies you care about:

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

For the hidden market, pin companies and queries:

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

## 🧾 History, reports and suppression

- `data/enviados_log.csv`: one row per attempt, with status `enviado`,
  `simulado` or `fallido`.
- `data/reports/report_*.json`: statistics and details of each run.
- `data/reports/manual_apply_*.csv`: offers whose domain could not be resolved.
- `data/do_not_contact.txt`: suppression list. Accepts emails, domains,
  `@domain`, `*.domain` and `*@domain`.

Only `estado == "enviado"` counts as processed. If you run a simulation or a
send fails, the email can be retried on the next run.

---

## 🧪 Development and tests

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

ruff check jobhunter job_hunter.py tests
pytest
```

GitHub CI runs lint and tests on Python 3.11, 3.12 and 3.13. GitLab CI does the
same on its mirror.

---

## 🔁 GitHub ↔ GitLab mirror

The repository is kept in sync in both directions:

- **GitHub → GitLab**: `.github/workflows/mirror-to-gitlab.yml`.
- **GitLab → GitHub**: `.gitlab-ci.yml`.

Both use a SHA guard to avoid loops: if the destination already has the commit,
the job exits without pushing. Credentials live in CI secrets/variables, never
in the code.

- GitHub: `GITLAB_TOKEN` secret (project access token with `write_repository`).
- GitLab: `GITHUB_DEPLOY_KEY` file variable (deploy key with write access to the
  GitHub repo).

Full instructions in **[docs/GUIDE_EN.md](docs/GUIDE_EN.md#github-gitlab-mirror)**.

---

## 🩺 Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Invalid configuration` | Check the highlighted fields; start again from `config.example.yaml` |
| `CV not found` | Add `cv.pdf` or adjust `candidate.cv_path` |
| `SMTPAuthenticationError` | Use an app password, not your normal account password |
| No emails found | Add `company_domains`, enable SerpAPI or check `careers_url` |
| Too many manual applications | Review `manual_apply_*.csv`; add domains to the manual map |
| `robots.txt` blocks access | That is correct behaviour; use the manual CSV or the official site |
| Nothing is sent | Check `dry_run`, limits, quiet hours and suppression |

---

## ⚖️ Legal and ethical use

- Only email professional addresses published for contact purposes.
- Always include an opt-out route and honour removal requests.
- Do not harvest personal data at scale or resell it.
- Respect `robots.txt`, terms of service and applicable law.
- Simulation mode exists so you can review everything before sending.

This software is provided **as is**, without warranty. You are responsible for
how you use it.

---

## 📄 License

MIT. See [LICENSE](LICENSE).

---

## 🌍 Español

Documentación en español: **[README.md](README.md)** y
**[docs/GUIA_ES.md](docs/GUIA_ES.md)**.
