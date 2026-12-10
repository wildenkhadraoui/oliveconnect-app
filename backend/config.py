from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SCHEMA_DIR = ROOT / "schemas"
FRONTEND_DIR = ROOT / "frontend"


def load_dotenv():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.split("#", 1)[0].strip().strip('"').strip("'"))


load_dotenv()
# BaseX garde ses fichiers dans le projet, séparément de toute autre instance
# installée sur l'ordinateur (par exemple celle d'un autre projet).
BASEX_HOST = os.environ.get("BASEX_HOST", "127.0.0.1")
BASEX_PORT = int(os.environ.get("BASEX_PORT", "1984"))
BASEX_USER = os.environ.get("BASEX_USER", "admin")
BASEX_PASSWORD = os.environ.get("BASEX_PASSWORD", "")
BASEX_DB = os.environ.get("BASEX_DB", "oliveconnect")
BASEX_PATH = Path(os.environ.get("BASEX_PATH", DATA_DIR / "basex-instance"))
if not BASEX_PATH.is_absolute():
    BASEX_PATH = ROOT / BASEX_PATH
BASEX_PATH = BASEX_PATH.resolve()
BASEX_INSTALL_DIR = Path(os.environ.get("BASEX_INSTALL_DIR", r"C:\basex"))
DB_PATH = Path(os.environ.get("OLIVECONNECT_DB", DATA_DIR / "oliveconnect.sqlite3"))
# Bascule à `basex` seulement après le portage de toutes les routes métier.
# La migration en cours permet déjà de tester l'identité indépendamment.
STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "sqlite").strip().lower()
if STORAGE_BACKEND not in {"sqlite", "basex"}:
    raise RuntimeError("STORAGE_BACKEND doit valoir sqlite ou basex.")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8080"))
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
DEMO_MODE = os.environ.get("DEMO_MODE", "0") == "1"
if DEMO_MODE and HOST.lower() not in {"127.0.0.1", "localhost", "::1"}:
    raise RuntimeError("DEMO_MODE is available only when HOST is bound to localhost.")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
AUTO_SYNC = os.environ.get("AUTO_SYNC", "1") != "0"
