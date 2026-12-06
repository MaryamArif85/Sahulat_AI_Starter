import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "sahulat.db"
POLICY_PATHS = [
    BASE_DIR / "Sahulat_Data_Pack" / "clean" / "sahulat_policies_faq.md",
    BASE_DIR / "Sahulat_Data_Pack" / "sahulat_policies_faq.md",
    BASE_DIR / "sahulat_policies_faq.md",
]


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql: str, params: tuple = ()) -> list[dict]:
    conn = get_conn()
    try:
        cur = conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def find_policy_file() -> Path | None:
    for p in POLICY_PATHS:
        if p.exists():
            return p
    return None
