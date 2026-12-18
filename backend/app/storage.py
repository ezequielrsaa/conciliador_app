"""Guardado de los .xlsx originales en Supabase Storage (bucket privado)."""
from __future__ import annotations

from urllib.parse import quote

import httpx

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class StorageSupabase:
    def __init__(self, supabase_url: str, service_role_key: str, bucket: str = "reportes"):
        self.base = supabase_url.rstrip("/")
        self.bucket = bucket
        # Clave nueva (sb_secret_...): va solo en el header apikey, porque no es un JWT.
        # Clave legacy service_role (un JWT, empieza con "eyJ"): también va como Bearer.
        self.headers = {"apikey": service_role_key}
        if service_role_key.startswith("eyJ"):
            self.headers["Authorization"] = f"Bearer {service_role_key}"

    def subir(self, ruta: str, contenido: bytes, tipo: str = TIPO_XLSX) -> str:
        url = f"{self.base}/storage/v1/object/{self.bucket}/{quote(ruta)}"
        r = httpx.post(
            url, content=contenido, timeout=120,
            headers={**self.headers, "Content-Type": tipo, "x-upsert": "true"},
        )
        r.raise_for_status()
        return ruta


class StorageNulo:
    """Para desarrollo y tests: no guarda nada."""

    def subir(self, ruta: str, contenido: bytes, tipo: str = TIPO_XLSX) -> str:
        return ruta
