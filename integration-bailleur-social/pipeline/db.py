"""Connexion à SQL Server et exécution de scripts T-SQL découpés en lots (séparateur GO)."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pymssql

BASE = os.environ.get("MSSQL_DATABASE", "patrimoine")


def connecter(base: str = BASE, tentatives: int = 40):
    derniere = None
    for _ in range(tentatives):
        try:
            return pymssql.connect(
                server=os.environ.get("MSSQL_HOST", "localhost"),
                port=os.environ.get("MSSQL_PORT", "1433"),
                user=os.environ.get("MSSQL_USER", "sa"),
                password=os.environ["MSSQL_PASSWORD"],
                database=base,
                autocommit=True,
                charset="UTF-8",
            )
        except pymssql.Error as e:
            derniere = e
            time.sleep(3)
    raise RuntimeError(f"SQL Server injoignable : {derniere}")


def lots(script: str) -> list[str]:
    """Découpe un script T-SQL sur les lignes « GO » (insensible à la casse), sans lot vide."""
    morceaux = re.split(r"^\s*GO\s*;?\s*$", script, flags=re.IGNORECASE | re.MULTILINE)
    return [m.strip() for m in morceaux if m.strip()]


def executer_script(conn, chemin: Path) -> None:
    with conn.cursor() as cur:
        for lot in lots(chemin.read_text(encoding="utf-8")):
            cur.execute(lot)


def requete(conn, sql: str, params: tuple | None = None) -> list[dict]:
    with conn.cursor(as_dict=True) as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def valeur(conn, sql: str, params: tuple | None = None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]
