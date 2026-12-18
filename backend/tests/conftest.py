import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.config  # noqa: E402,F401  (carga ../.env: CONCILIADOR_DATOS, TEST_DATABASE_URL)
