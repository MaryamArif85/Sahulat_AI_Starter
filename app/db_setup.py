import sqlite3
import pandas as pd
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "Sahulat_Data_Pack"
CLEAN = DATA / "clean"
MESSY = DATA / "messy"
DB_PATH = BASE / "sahulat.db"

def load_csv(name, folder=CLEAN, table=None):
    path = folder / name
    df = pd.read_csv(path)
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    df.to_sql(table or path.stem, conn, if_exists="replace", index=False)
    print(f"{table or path.stem}: {len(df)} rows from {name}")
    return df

conn = sqlite3.connect(DB_PATH)

# --- Clean ---
load_csv("customers.csv")
load_csv("bookings.csv")
load_csv("payments.csv")
load_csv("services.csv")
load_csv("reviews.csv")
load_csv("providers.csv")
load_csv("provider_availability.csv")

# --- XLSX (headers have spaces / caps) ---
for xlsx, table in [("bookings_lookup.xlsx", "bookings_lookup"),
                    ("customer_requests.xlsx", "customer_requests")]:
    df = pd.read_excel(CLEAN / xlsx)
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    df.to_sql(table, conn, if_exists="replace", index=False)
    print(f"{table}: {len(df)} rows from {xlsx}")

# --- Messy -> separate tables ---
load_csv("customers_messy.csv", folder=MESSY)
load_csv("bookings_messy.csv", folder=MESSY)
load_csv("payments_messy.csv", folder=MESSY)

# --- Indexes for agent queries ---
cur = conn.cursor()
for sql in [
    "CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings(customer_id)",
    "CREATE INDEX IF NOT EXISTS idx_bookings_provider_sched ON bookings(provider_id, scheduled_for)",
    "CREATE INDEX IF NOT EXISTS idx_payments_booking ON payments(booking_id)",
    "CREATE INDEX IF NOT EXISTS idx_lookup_booking ON bookings_lookup(booking_id)",
]:
    cur.execute(sql)

conn.commit()
conn.close()
print(f"\nDone -> {DB_PATH}")