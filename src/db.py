"""Load the synthetic CSVs into SQLite and create the KPI views from sql/."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from generate import DATA_END

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "processed" / "huddle.db"
SQL = ROOT / "sql"
TABLES = ["clinics", "providers", "patients", "slots", "appointments"]


def read_sql(name: str) -> str:
    return (SQL / name).read_text()


def connect(path: Path = DB) -> sqlite3.Connection:
    return sqlite3.connect(path)


def query(con: sqlite3.Connection, name: str, **params) -> pd.DataFrame:
    return pd.read_sql_query(read_sql(name), con, params=params or None)


def build(raw: Path = RAW, db: Path = DB) -> Path:
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    with connect(db) as con:
        con.executescript(read_sql("schema.sql"))
        for t in TABLES:
            df = pd.read_csv(raw / f"{t}.csv", dtype=str if t != "appointments" else None)
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
            con.executemany(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            df[cols].astype(object).where(df[cols].notna(), None).itertuples(index=False, name=None))
        con.execute("INSERT INTO meta VALUES ('data_end', ?)", (DATA_END,))
        con.executescript(read_sql("kpi_daily.sql"))
        n = con.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    print(f"[db] built {db.relative_to(ROOT)} ({n:,} appointments) with view kpi_daily")
    return db


if __name__ == "__main__":
    build()
