# 🏠 Sahulat AI — One App for Everyday Services

**Agentic AI Platform | Team: Sahulat AI**

**GitHub Repo:** https://github.com/MaryamArif85/Sahulat_AI_Starter
**Live Demo:** https://sahulataistarter-byjnspwdxzjyjgvfhkuupv.streamlit.app/

## 📸 Live Demo Screenshots

### 1. Home Page + Booking History
![Home](images/ui-home.png)

### 2. Agent Finding Electrician in Clifton
![Booking Search](images/ui-booking-search.png)

### 3. Booking Confirmed - B008074
![Booking Confirmed](images/ui-booking-confirmed.png)

## Problem
Karachi households juggle 5+ apps for electrician, plumber, doctor, and payments. Roman Urdu users are often ignored, and booking flows suffer from failures, lack of memory, and missing execution traces.

## Solution
A WhatsApp-style AI concierge supporting both English and Roman Urdu:
- **Orchestrator + 3 Specialist Agents:** `HomeAgent`, `HealthAgent`, and `PolicyAgent` (plus booking support lookup)
- **Persistent SQLite Bookings:** Booking records survive app restarts
- **Cloud-ready:** On Streamlit Cloud, `sahulat.db` auto-seeds from CSVs on first run via `db_setup.py`
- **Guardrails:** Confirmation required before payment, Rs 10,000 session spend limit, PII masking, and prompt/safety refusal checks
- **Full Tracing:** Real-time trace visibility in the sidebar and persisted to `trace.log`

## Architecture

```mermaid
flowchart TD
    U[User - Streamlit Chat] --> O[Orchestrator]
    O -->|confirm YES| PENDING[PENDING Confirmation]
    O -->|book/electrician/plumber| H[HomeAgent]
    O -->|doctor/dentist/clinic| HE[HealthAgent]
    O -->|policy/refund| PO[PolicyAgent]
    O -->|my booking| S[Support - get_bookings]
    H --> T1[tools: search_providers, check_avail, create_booking, wallet_charge]
    HE --> T1
    PO --> T2[tools: policy_search - grounded in .md]
    O --> M[MEMORY: area, preference]
    O --> TR[TRACE: agents.TRACE + trace.log]
```

## How to Run

### Local Setup

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
python eval.py  # 10/10 expected
```

### Docker

```bash
docker build -t sahulat-ai .
docker run -p 8501:8501 sahulat-ai
# Open http://localhost:8501
```

## Evaluation (`eval.py`)

| Metric | Result |
| :--- | :--- |
| **Pass Rate** | `10/10 = 100%` |
| **Happy Paths** | `5/5` |
| **Missing Info / Conflict** | `3/3` |
| **Adversarial / Edge** | `2/2` |
| **Avg Latency** | `~0.04s` |
| **Cost** | `Rs 0` (no LLM API) |

## Guardrails
- **Confirmation Gate:** Explicit confirmation (`YES`) required before finalizing booking or charging the wallet.
- **Session Spend Limit:** Capped at Rs 10,000 per session.
- **Unsafe Request Refusal:** Blocks unsafe requests such as hacking, OTP/password harvesting, or fraud.
- **PII Masking:** Masks sensitive details (e.g., phone numbers `XXXX-XXXXXXX` $\rightarrow$ `[PHONE]`, CNICs $\rightarrow$ `[CNIC]`).
- **Grounded Policy Responses:** Policy answers are grounded strictly in `sahulat_policies_faq.md`.

## Tech Choices
- **Custom Deterministic Orchestrator (No LangGraph):** Chosen for zero API cost, low latency (`~0.04s`), and deterministic behavior while preserving clean agent routing, handoffs, and tracing.
- **SQLite:** Provides persistent, auditable booking storage across sessions and restarts.
