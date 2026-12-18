"""Carga meses ya conciliados como histórico inicial (por defecto oct y nov 2026).

Uso (desde backend/, con DATABASE_URL, SUCURSAL_ID y CONCILIADOR_DATOS en ../.env):
    python -m scripts.cargar_historico
    python -m scripts.cargar_historico --reemplazar          # vuelve a cargar meses existentes
    python -m scripts.cargar_historico --mes 2026-12 "MP.xlsx" "BC.xlsx"
"""
import argparse
import os
import time
from pathlib import Path

from app.config import get_settings
from app.db import ArchivoRepetido, MesYaCargado, Repositorio
from app.servicios import cargar_conciliacion
from app.storage import StorageNulo, StorageSupabase

# Mes -> (archivo MP, archivo BC), relativos a CONCILIADOR_DATOS (C:\DEV\sp_conciliacion)
MESES = {
    "2026-10": ("OCT/PROCESADOR MP COMISION CADENA 0 10-2026.xlsx", "OCT/REPORTE BC 10-26.xlsx"),
    "2026-11": ("PROCESADOR MP COMISION CADENA 0 11-2026.xlsx", "REPORTE BC 11-2026.xlsx"),
}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--reemplazar", action="store_true")
    p.add_argument("--mes", nargs=3, metavar=("AAAA-MM", "ARCHIVO_MP", "ARCHIVO_BC"))
    a = p.parse_args()

    s = get_settings()
    if not (s.database_url and s.sucursal_id):
        raise SystemExit("Faltan DATABASE_URL y/o SUCURSAL_ID en .env")
    repo = Repositorio(s.database_url)
    storage = (StorageSupabase(s.supabase_url, s.supabase_service_role_key, s.storage_bucket)
               if s.supabase_url and s.supabase_service_role_key else StorageNulo())
    if isinstance(storage, StorageNulo):
        print("AVISO: falta SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY en .env; "
              "los Excel originales NO se van a subir a Storage.")

    if a.mes:
        meses = {a.mes[0]: (Path(a.mes[1]), Path(a.mes[2]))}
    else:
        base = Path(os.environ.get("CONCILIADOR_DATOS", ""))
        meses = {m: (base / mp, base / bc) for m, (mp, bc) in MESES.items()}

    for mes, (f_mp, f_bc) in meses.items():
        t = time.time()
        try:
            c = cargar_conciliacion(
                repo, storage, s.sucursal_id,
                mp=(f_mp.name, f_mp.read_bytes()), bc=(f_bc.name, f_bc.read_bytes()),
                periodo=mes, reemplazar=a.reemplazar,
            )
        except (MesYaCargado, ArchivoRepetido) as ex:
            print(f"{mes}: salteado ({ex})")
            continue
        print(f"{mes}: OK en {time.time() - t:.0f}s — {c['mp_cantidad']} cobros MP, "
              f"{c['cant_falta_en_bc']} faltan en BC, {c['cant_alerta_comision']} alertas, "
              f"exceso ${c['exceso_comision']:,}")


if __name__ == "__main__":
    main()
