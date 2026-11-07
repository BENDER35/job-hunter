# Job Hunter v1.0.0

Primera versión estable de la refactorización completa.

## Novedades

- Arquitectura modular en el paquete `jobhunter/`, con `job_hunter.py` como
  punto de entrada compatible.
- Búsqueda mediante APIs públicas y ATS: Arbeitnow, Remotive, Himalayas,
  Greenhouse, Lever, Workable, Ashby y Personio.
- Proveedores opcionales con clave: Adzuna, Jooble y SerpAPI.
- Eliminado el scraping directo de Google; la búsqueda web usa SerpAPI de forma
  legal y estructurada.
- Resolución del dominio real de la empresa con mapa manual, enlaces de la
  oferta, JSON-LD, SerpAPI y heurística verificada.
- Extracción robusta de emails (`mailto:`, texto, `data-email`, JSON-LD,
  subpáginas) con puntuación de relevancia.
- Envío SMTP moderno con `EmailMessage`, StartTLS/SSL, timeouts, reintentos,
  `Message-ID`, `Date`, `Reply-To` y aviso de privacidad.
- Historial CSV con estados: solo `enviado` cuenta como procesado; `simulado` y
  `fallido` se pueden reintentar.
- Límites por ejecución, día y empresa; horario silencioso; lista de supresión;
  bloqueo contra ejecuciones simultáneas.
- Informes JSON por ejecución y CSV de candidaturas manuales.
- Validación de configuración con Pydantic v2, expansión de variables de entorno
  y migración automática del formato antiguo.
- CLI con `--dry-run`, `--send`, `--validate-config`, `--list-providers`,
  `--show-config`, `--providers`, `--keywords`, `--location`, etc.
- Suite de pruebas con `pytest` y lint con `ruff`.
- CI en GitHub Actions y GitLab CI.
- Espejo automático bidireccional GitHub ↔ GitLab con guardia por SHA.
- Documentación en español e inglés, incluida una guía didáctica.

## Seguridad

- `dry_run` activo por defecto.
- Confirmación interactiva antes de envíos reales.
- `config.yaml`, `.env`, `cv.pdf` y `data/` excluidos de Git.
- Respeto de `robots.txt`, límites de peticiones y lista de supresión.

## Instalación

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp .env.example .env
python job_hunter.py --validate-config
python job_hunter.py --dry-run
```

## Requisitos

- Python 3.11+
- Cuenta SMTP (Gmail, Outlook, etc.)

## Licencia

MIT.
