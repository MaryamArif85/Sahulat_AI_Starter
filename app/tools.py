import sqlite3
from app.database import get_conn, query, DB_PATH, find_policy_file


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    if not _table_exists(conn, table_name):
        return set()
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(r[1]).lower() for r in rows}


def search_providers(service_keyword: str = "", area: str = "", limit: int = 5) -> dict:
    conn = get_conn()
    try:
        if not _table_exists(conn, "providers"):
            return {"ok": False, "error": "providers table not found", "providers": []}

        p_cols = _table_columns(conn, "providers")
        s_cols = _table_columns(conn, "services")
        has_services = _table_exists(conn, "services") and "service_id" in p_cols and "service_id" in s_cols

        sql = (
            "SELECT p.*, s.service_name, s.base_price, s.min_price, s.max_price "
            "FROM providers p LEFT JOIN services s ON p.service_id = s.service_id WHERE 1=1"
            if has_services
            else "SELECT p.* FROM providers p WHERE 1=1"
        )
        params: list = []

        kw = (service_keyword or "").strip().lower()
        if kw:
            clauses = []
            if has_services:
                clauses.append("LOWER(COALESCE(s.service_name, '')) LIKE ?")
                params.append(f"%{kw}%")
            for col in ("service_type", "category", "specialty", "specialization", "role", "service_id"):
                if col in p_cols:
                    clauses.append(f"LOWER(COALESCE(p.{col}, '')) LIKE ?")
                    params.append(f"%{kw}%")
            if clauses:
                sql += " AND (" + " OR ".join(clauses) + ")"

        loc = (area or "").strip().lower()
        if loc:
            loc_clauses = []
            for col in ("area", "areas_served", "location", "city", "zone"):
                if col in p_cols:
                    loc_clauses.append(f"LOWER(COALESCE(p.{col}, '')) LIKE ?")
                    params.append(f"%{loc}%")
            if loc_clauses:
                sql += " AND (" + " OR ".join(loc_clauses) + ")"

        sql += " LIMIT ?"
        params.append(limit)
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        if not rows and (kw or loc):
            fallback_sql = (
                "SELECT p.*, s.service_name, s.base_price, s.min_price, s.max_price "
                "FROM providers p LEFT JOIN services s ON p.service_id = s.service_id LIMIT ?"
                if has_services
                else "SELECT p.* FROM providers p LIMIT ?"
            )
            rows = [dict(r) for r in conn.execute(fallback_sql, (limit,)).fetchall()]

        return {"ok": True, "providers": rows}
    except sqlite3.Error as exc:
        return {"ok": False, "error": f"DB error in search_providers: {exc}", "providers": []}
    finally:
        conn.close()


def find_open_slot(
    provider_id: str,
    preferred_date: str = "2026-12-07",
    preferred_slot: str = "09:00",
) -> tuple[str, str] | None:
    conn = get_conn()
    try:
        candidates: list[tuple[str, str]] = [(preferred_date, preferred_slot)]

        if _table_exists(conn, "provider_availability"):
            rows = conn.execute(
                "SELECT * FROM provider_availability WHERE UPPER(COALESCE(provider_id, '')) = UPPER(?) LIMIT 25",
                (provider_id,),
            ).fetchall()
            for r in rows:
                d = dict(r)
                status_val = str(
                    d.get("status") or d.get("is_available") or d.get("available") or "available"
                ).lower()
                if status_val in {"booked", "unavailable", "false", "0", "no"}:
                    continue
                dt_val = str(
                    d.get("date") or d.get("available_date") or d.get("slot_date") or preferred_date
                ).strip()
                tm_val = str(
                    d.get("slot") or d.get("time_slot") or d.get("start_time") or d.get("time") or preferred_slot
                ).strip()
                if dt_val and (dt_val, tm_val) not in candidates:
                    candidates.append((dt_val, tm_val))

        for d_str in ("2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"):
            for t_str in ("09:00", "10:00", "11:00", "14:00", "16:00"):
                if (d_str, t_str) not in candidates:
                    candidates.append((d_str, t_str))

        for dt_str, tm_str in candidates:
            sched = f"{dt_str} {tm_str}".strip()
            conflict = conn.execute(
                "SELECT 1 FROM bookings WHERE UPPER(COALESCE(provider_id, '')) = UPPER(?) "
                "AND scheduled_for = ? AND LOWER(COALESCE(status, '')) != 'cancelled'",
                (provider_id, sched),
            ).fetchone()
            if not conflict:
                return dt_str, tm_str

        return None
    finally:
        conn.close()


def check_availability(provider_id: str, date: str = "2026-12-07", slot: str = "09:00") -> dict:
    open_slot = find_open_slot(provider_id, date, slot)
    if open_slot:
        chosen_date, chosen_slot = open_slot
        return {
            "ok": True,
            "available": True,
            "date": chosen_date,
            "slot": chosen_slot,
            "reason": f"Open slot found at {chosen_date} {chosen_slot}.",
        }
    return {
        "ok": True,
        "available": False,
        "reason": f"No open slot found for provider {provider_id}.",
    }


def create_booking(
    customer_id: str = "C00248",
    provider_id: str = "P0001",
    service_id: str = "S001",
    date: str = "2026-12-07",
    slot: str = "09:00",
    amount: int = 1500,
) -> dict:
    conn = get_conn()
    try:
        if not _table_exists(conn, "bookings"):
            return {"ok": False, "error": "bookings table not found"}

        scheduled_for = f"{date} {slot}".strip()
        conflict = conn.execute(
            "SELECT booking_id FROM bookings WHERE provider_id = ? AND scheduled_for = ? "
            "AND LOWER(COALESCE(status, '')) != 'cancelled'",
            (provider_id, scheduled_for),
        ).fetchone()
        if conflict:
            return {"ok": False, "error": f"Slot {scheduled_for} is already booked for {provider_id}."}

        b_cols = _table_columns(conn, "bookings")
        cols = ["customer_id", "provider_id", "service_id", "scheduled_for", "status"]
        vals: list = [customer_id, provider_id, service_id, scheduled_for, "Confirmed"]

        for amt_col in ("amount", "price", "total_amount", "fee"):
            if amt_col in b_cols:
                cols.append(amt_col)
                vals.append(amount)
                break

        placeholders = ", ".join("?" for _ in cols)
        col_sql = ", ".join(cols)
        cur = conn.cursor()
        cur.execute(f"INSERT INTO bookings ({col_sql}) VALUES ({placeholders})", vals)
        rowid = cur.lastrowid
        bid = f"B{rowid:06d}"
        if "booking_id" in b_cols:
            cur.execute("UPDATE bookings SET booking_id = ? WHERE rowid = ?", (bid, rowid))
        conn.commit()
        return {"ok": True, "booking_id": bid, "scheduled_for": scheduled_for, "amount": amount}
    except sqlite3.Error as exc:
        conn.rollback()
        return {"ok": False, "error": f"DB error in create_booking: {exc}"}
    finally:
        conn.close()


def cancel_booking(booking_id: str) -> dict:
    conn = get_conn()
    try:
        if not _table_exists(conn, "bookings"):
            return {"ok": False, "error": "bookings table not found"}

        cleaned = str(booking_id or "").strip().upper()
        candidates = {cleaned}
        if cleaned.isdigit():
            candidates.add(f"B{int(cleaned):06d}")

        cur = conn.cursor()
        for cand in candidates:
            row = cur.execute(
                "SELECT booking_id, status FROM bookings WHERE UPPER(COALESCE(booking_id, '')) = ?",
                (cand,),
            ).fetchone()
            if row:
                cur.execute("UPDATE bookings SET status = 'Cancelled' WHERE booking_id = ?", (row["booking_id"],))
                conn.commit()
                return {"ok": True, "booking_id": row["booking_id"], "status": "Cancelled"}

        return {"ok": False, "error": f"Booking '{booking_id}' not found."}
    except sqlite3.Error as exc:
        conn.rollback()
        return {"ok": False, "error": f"DB error in cancel_booking: {exc}"}
    finally:
        conn.close()


def wallet_charge(
    customer_id: str = "C00248",
    amount: int = 1500,
    session_spend: dict | None = None,
) -> dict:
    if amount <= 0:
        return {"ok": False, "error": "Charge amount must be positive."}

    if session_spend is not None:
        current_total = session_spend.get("total", 0)
        limit = session_spend.get("limit", 10000)
        if current_total + amount > limit:
            return {
                "ok": False,
                "error": f"Session spend cap exceeded (Rs {current_total + amount} > Rs {limit} cap).",
            }

    conn = get_conn()
    try:
        if not _table_exists(conn, "customers"):
            return {"ok": False, "error": "customers table not found"}

        c_cols = _table_columns(conn, "customers")
        bal_col = next((c for c in ("wallet_balance", "balance", "wallet") if c in c_cols), None)

        if bal_col:
            row = conn.execute(
                f"SELECT {bal_col} FROM customers WHERE customer_id = ?",
                (customer_id,),
            ).fetchone()
            if row and row[0] is not None:
                bal = float(row[0])
                if bal < amount:
                    return {
                        "ok": False,
                        "error": f"Insufficient wallet balance (Rs {bal:.0f} available, Rs {amount} needed).",
                    }
                conn.execute(
                    f"UPDATE customers SET {bal_col} = ? WHERE customer_id = ?",
                    (bal - amount, customer_id),
                )
                conn.commit()

        if session_spend is not None:
            session_spend["total"] = session_spend.get("total", 0) + amount

        return {"ok": True, "charged": amount, "customer_id": customer_id}
    except sqlite3.Error as exc:
        conn.rollback()
        return {"ok": False, "error": f"DB error in wallet_charge: {exc}"}
    finally:
        conn.close()


def get_customer_bookings(customer_id: str = "C00248", limit: int = 5) -> list[dict]:
    conn = get_conn()
    try:
        if not _table_exists(conn, "bookings"):
            return []
        rows = conn.execute(
            "SELECT * FROM bookings WHERE customer_id = ? ORDER BY rowid DESC LIMIT ?",
            (customer_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def retrieve_policy_chunks(question: str, top_k: int = 2) -> list[str]:
    policy_path = find_policy_file()
    if not policy_path:
        return []
    text = policy_path.read_text(encoding="utf-8")
    sections = [s.strip() for s in text.split("\n\n") if s.strip()]
    if not sections:
        return []

    q_words = {
        w.strip("?.,!").lower()
        for w in question.lower().split()
        if len(w.strip("?.,!")) > 2
    }
    synonyms = {
        "waapsi": "refund",
        "wapsi": "refund",
        "paise": "refund",
        "refund": "refund",
        "cancel": "cancellation",
        "mansookh": "cancellation",
        "charges": "fee",
        "fees": "fee",
        "payment": "payment",
        "wallet": "wallet",
        "doctor": "health",
        "daktar": "health",
        "home": "service",
        "late": "delay",
    }
    expanded = set(q_words)
    for w in list(q_words):
        if w in synonyms:
            expanded.add(synonyms[w])

    scored: list[tuple[int, str]] = []
    for sec in sections:
        low = sec.lower()
        score = sum(1 for tok in expanded if tok in low)
        if score > 0:
            scored.append((score, sec))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [sec[:600] for _, sec in scored[:top_k]]
