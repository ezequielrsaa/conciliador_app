"""Corre la conciliación sobre dos archivos y muestra el resumen.

Uso (desde backend/):
    python -m scripts.conciliar_cli "PROCESADOR MP ... .xlsx" "REPORTE BC ... .xlsx" [--excel salida.xlsx]
"""
import argparse
import json

import pandas as pd

from app.conciliacion import conciliar_archivos


def main() -> None:
    p = argparse.ArgumentParser(description="Conciliación MP vs Reporte BC")
    p.add_argument("archivo_mp")
    p.add_argument("archivo_bc")
    p.add_argument("--tolerancia", type=float, default=0.01)
    p.add_argument("--excel", help="Exporta las excepciones a este .xlsx")
    a = p.parse_args()

    r = conciliar_archivos(a.archivo_mp, a.archivo_bc, a.tolerancia)
    resumen = r.to_dict()
    excepciones = resumen.pop("excepciones")
    print(json.dumps(resumen, ensure_ascii=False, indent=2, default=str))
    print(f"\nExcepciones: {len(excepciones)}")

    if a.excel:
        with pd.ExcelWriter(a.excel) as w:
            pd.DataFrame(excepciones).to_excel(w, sheet_name="Excepciones", index=False)
            pd.DataFrame(resumen["por_negocio"]).to_excel(w, sheet_name="Por negocio", index=False)
        print(f"Excel: {a.excel}")


if __name__ == "__main__":
    main()
