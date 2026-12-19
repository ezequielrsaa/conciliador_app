# Conciliador MP vs Reporte BC

Concilia los cobros de Mercado Pago con el reporte del sistema de Sport Club, guarda el histórico y muestra un tablero con alertas.

- Contexto, decisiones y comandos: [`CLAUDE.md`](CLAUDE.md)
- Qué está hecho y qué sigue: [`docs/plan.md`](docs/plan.md)
- Reglas de la conciliación: [`docs/logica-conciliacion.md`](docs/logica-conciliacion.md)
- Diseño: [`docs/diseno/`](docs/diseno/)
- Conectar a Supabase: [`docs/supabase.md`](docs/supabase.md)

Inicio rápido:

```bash
cd backend
pip install -r requirements.txt
python -m pytest -q
uvicorn app.main:app --reload
```

'''
para usar base local con docker 
docker run -d --name conciliador-dev -e POSTGRES_PASSWORD=test -p 5545:5432 postgres:16

DATABASE_URL=postgresql://postgres:test@127.0.0.1:5545/postgres
''' 
