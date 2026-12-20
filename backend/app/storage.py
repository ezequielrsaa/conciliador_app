"""Guardado de los .xlsx originales en Supabase Storage (bucket privado)."""
from __future__ import annotations

from urllib.parse import quote

import httpx

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def headers_clave_secreta(key: str) -> dict[str, str]:
    """Headers de la API de Supabase para el backend (Storage y administración de Auth).

    Clave nueva (sb_secret_...): va solo en el header apikey, porque no es un JWT.
    Clave legacy service_role (un JWT, empieza con "eyJ"): también va como Bearer.
    """
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


class ArchivoNoGuardado(Exception):
    """El original no está en Storage."""


class StorageSupabase:
    def __init__(self, supabase_url: str, service_role_key: str, bucket: str = "reportes"):
        self.base = supabase_url.rstrip("/")
        self.bucket = bucket
        self.headers = headers_clave_secreta(service_role_key)

    def subir(self, ruta: str, contenido: bytes, tipo: str = TIPO_XLSX) -> str:
        url = f"{self.base}/storage/v1/object/{self.bucket}/{quote(ruta)}"
        r = httpx.post(
            url, content=contenido, timeout=120,
            headers={**self.headers, "Content-Type": tipo, "x-upsert": "true"},
        )
        r.raise_for_status()
        return ruta

    def bajar(self, ruta: str) -> bytes:
        r = httpx.get(f"{self.base}/storage/v1/object/{self.bucket}/{quote(ruta)}", headers=self.headers, timeout=120)
        if r.status_code in (400, 404):     # Storage responde 400 con "not_found" en el cuerpo
            raise ArchivoNoGuardado(ruta)
        r.raise_for_status()
        return r.content


class StorageNulo:
    """Para desarrollo y tests: no guarda nada."""

    def bajar(self, ruta: str) -> bytes:
        raise ArchivoNoGuardado(ruta)

    def subir(self, ruta: str, contenido: bytes, tipo: str = TIPO_XLSX) -> str:
        return ruta
