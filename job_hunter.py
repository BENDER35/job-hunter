#!/usr/bin/env python3
"""Punto de entrada compatible con la versión anterior de Job Hunter.

Toda la lógica vive en el paquete :mod:`jobhunter`. Este archivo se mantiene
para que ``python job_hunter.py`` siga funcionando exactamente igual.
"""

from __future__ import annotations

from jobhunter.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
