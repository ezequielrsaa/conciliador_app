"""Configuración leída de variables de entorno (y de ../.env si existe)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:  # python-dotenv es opcional
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    supabase_url: str | None
    supabase_service_role_key: str | None
    storage_bucket: str
    # Hasta tener login (etapa 6), la API trabaja con esta sucursal o la del header X-Sucursal-Id.
    sucursal_id: str | None


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or None,
        supabase_url=(os.environ.get("SUPABASE_URL") or "").rstrip("/") or None,
        supabase_service_role_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or None,
        storage_bucket=os.environ.get("STORAGE_BUCKET", "reportes"),
        sucursal_id=os.environ.get("SUCURSAL_ID") or None,
    )
