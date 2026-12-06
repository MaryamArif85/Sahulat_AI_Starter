import time
import streamlit as st
from app.agents import orchestrator, reset_session_state, TRACE, MEMORY, SESSION_SPEND
from app.database import query
import sqlite3
from pathlib import Path
import sys
import subprocess

DB_PATH = Path(__file__).resolve().parent / "sahulat.db"
need_seed = True
if DB_PATH.exists():
    try:
        _c = sqlite3.connect(DB_PATH)
        _r = _c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bookings'").fetchone()
        _c.close()
        if _r:
            need_seed = False
    except Exception:
        pass
if need_seed:
    if DB_PATH.exists():
        DB_PATH.unlink()
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "app" / "db_setup.py")], check=False)

st.set_page_config(page_title="Sahulat AI - Concierge", page_icon="🏠", layout="wide")
st.title("🏠 Sahulat AI — One App for Everyday Services")
st.caption("Home Services • Health • Policy | English / Roman Urdu | FemHack Final-Year Build")
with st.sidebar:
    st.header("🔍 Live Trace — Real Agent Steps")
    st.caption("Backed by agents.TRACE + trace.log (PII masked)")
    if TRACE:
        for t in TRACE[-12:]:
            st.code(f"{t['agent']} | {t['action']}\n{t['detail'][:120]}")
    else:
        st.info("No traces yet. Send a message or click a sample prompt.")

    st.divider()
    st.header("🛡️ Guardrails & Session Memory")
    st.write(f"💳 Session Spend: **Rs {SESSION_SPEND['total']} / Rs {SESSION_SPEND['limit']}**")
    st.write("✅ Explicit YES confirmation before booking/charge")
    st.write("✅ PII masked (phone/CNIC/email) in logs")
    st.write("✅ Refuses unsafe / out-of-scope requests")
    st.write(f"📍 Area: **{MEMORY.get('area') or 'Not set'}** | Pref: **{MEMORY.get('preference') or 'None'}**")

    col_a, col_b = st.columns(2)
    if col_a.button("🗑️ Clear Chat"):
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "Assalam-o-Alaikum! Main Sahulat AI hoon. Electrician, doctor ya policy ke baray mein poochhein.",
            }
        ]
        st.rerun()
    if col_b.button("🔄 Reset Session"):
        reset_session_state(MEMORY.get("customer_id", "C00248"))
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "Session reset. Area, preference, and spend counter cleared.",
            }
        ]
        st.rerun()

if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": "Assalam-o-Alaikum! Main Sahulat AI hoon. Aap electrician book karna chahte hain, doctor appointment, ya policy poochna hai?",
        }
    ]

if "last_meta" not in st.session_state:
    st.session_state.last_meta = None

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if st.session_state.last_meta:
    st.caption(st.session_state.last_meta)

c1, c2, c3, c4 = st.columns(4)
if c1.button("🔧 Book Electrician"):
    st.session_state.pending = "book electrician in Clifton"
if c2.button("🩺 Book Doctor"):
    st.session_state.pending = "dentist on 2026-12-08 in Clifton"
if c3.button("📋 My Booking"):
    st.session_state.pending = "my booking"
if c4.button("💰 Refund Policy"):
    st.session_state.pending = "what is refund policy?"

prompt = st.chat_input("Type in English or Roman Urdu... e.g. mujhe electrician chahiye")
if st.session_state.get("pending"):
    prompt = st.session_state.pending
    st.session_state.pending = None

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    start = time.perf_counter()
    response = orchestrator(prompt)
    latency_ms = round((time.perf_counter() - start) * 1000, 1)
    st.session_state.messages.append({"role": "assistant", "content": response})
    st.session_state.last_meta = f"⏱️ Latency: {latency_ms} ms | Traced ✅ | See sidebar + trace.log"
    st.rerun()

st.divider()
st.subheader("📦 Persistent Booking History — survives restart (SQLite)")
try:
    rows = query(
        "SELECT booking_id, customer_id, service_id, provider_id, scheduled_for, status "
        "FROM bookings ORDER BY rowid DESC LIMIT 5"
    )
    if rows:
        st.dataframe(rows, use_container_width=True)
    else:
        st.write("No bookings found.")
except Exception as exc:
    st.error(f"DB error: {exc}")
