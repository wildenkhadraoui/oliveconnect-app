"""Vérifie la connexion à l'instance BaseX isolée d'OliveConnect."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config
from backend.basex_db import BaseXDB


def main():
    if not config.BASEX_PASSWORD:
        raise SystemExit("BASEX_PASSWORD manque dans .env.")
    BaseXDB.initialize()
    with BaseXDB() as db:
        result = db.query("declare variable $db external; db:list($db)", db=config.BASEX_DB)
        print(f"Connexion BaseX réussie. Base active : {config.BASEX_DB}.")
        print(f"Documents visibles : {len(result)}")


if __name__ == "__main__":
    main()
