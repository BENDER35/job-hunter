# Didactic guide: 🤖 Job Hunter

[Español](README.md) · [English](README_EN.md) · [Bable/Asturianu](README_AST.md) · [Guía ES](GUIA_DIDACTICA.md) · [Guía EN](GUIA_DIDACTICA_EN.md) · [Guía AST](GUIA_DIDACTICA_AST.md)

## Goal

Learn how to use `job_hunter.py` step by step, understand each option and verify the result.

## Before you start

Búsqueda de empleo semi-automatizada con envío controlado y trazable de candidaturas.

## Step 1. Prepare the environment

```bash
git clone https://github.com/BENDER35/job-hunter.git
cd job-hunter
chmod +x job_hunter.py
```

## Step 2. Test safely

Run the help or dry-run mode first (if available) and read the output:

```bash
./job_hunter.py --help
```

## Step 3. Run a real case

```bash
Requisitos: **Python 3.11 o superior** y una cuenta SMTP.
También puedes instalarlo como comando:
```

## Step 4. Verify

- Check the generated files and terminal output.
- Run `git status` to confirm no unexpected changes.
- If something fails, rerun with `--help` and review the requirements.

## Exercises

1. Run the script with each main option and note the differences.
2. Change one parameter and explain how the result changes.
3. Restore the initial state with `git checkout -- .`.

## Troubleshooting

| Symptom | Action |
|---|---|
| `Permission denied` | `chmod +x job_hunter.py` |
| Missing Python module | `python3 -m pip install <module>` |
| Mirror not syncing | Check `GITLAB_TOKEN` / `GH_TOKEN` secrets |

## Glossary

- **script**: file with instructions to automate a task.
- **mirror**: identical copy of the repository on another platform.
- **dry-run**: simulation that changes nothing.

For more context: Búsqueda de empleo semi-automatizada con envío controlado y trazable de candidaturas..

## Appendix: Windows

1. Install WSL2 with `wsl --install` and work from the Ubuntu distribution.
2. To sync mirrors from PowerShell, set `GITLAB_TOKEN` or `GH_TOKEN` and run the corresponding `.ps1` in `scripts/`.
3. Verify with `git status` and `git ls-remote` on both platforms.
