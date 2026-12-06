import re
from app.tools import (
    search_providers,
    check_availability,
    create_booking,
    cancel_booking,
    wallet_charge,
    get_customer_bookings,
    retrieve_policy_chunks,
)

TRACE: list[dict] = []

MEMORY = {
    "area": None,
    "preference": None,
    "customer_id": "C00248",
}

SESSION_SPEND = {
    "total": 0,
    "limit": 10000,
}

PENDING = {
    "action": None,
    "details": None,
}


def log_trace(agent: str, action: str, detail: str = "") -> None:
    masked = re.sub(r"\+?\d{2,3}[-\s]?\d{3}[-\s]?\d{7}|\b\d{4}-\d{7}\b", "[PHONE]", str(detail))
    masked = re.sub(r"\b\d{5}-\d{7}-\d\b", "[CNIC]", masked)
    masked = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[EMAIL]", masked)
    entry = {"agent": agent, "action": action, "detail": masked}
    TRACE.append(entry)
    try:
        with open("trace.log", "a", encoding="utf-8") as f:
            f.write(f"{agent} | {action} | {masked}\n")
    except OSError as exc:
        TRACE.append({"agent": "System", "action": "error:trace_write", "detail": str(exc)})


def clear_trace() -> None:
    TRACE.clear()


def reset_session_state(customer_id: str = "C00248") -> None:
    MEMORY["area"] = None
    MEMORY["preference"] = None
    MEMORY["customer_id"] = customer_id
    SESSION_SPEND["total"] = 0
    PENDING["action"] = None
    PENDING["details"] = None


def _extract_area(text: str) -> str | None:
    areas = [
        "clifton",
        "dha",
        "gulshan",
        "gulistan-e-jauhar",
        "jauhar",
        "north nazimabad",
        "nazimabad",
        "pechs",
        "bahadurabad",
        "saddar",
        "malir",
        "korangi",
    ]
    low = text.lower()
    for a in areas:
        if a in low:
            return a.title()
    match = re.search(r"\b(?:in|area|ilaka|mein)\s+([a-zA-Z\s-]{3,25})", text, re.IGNORECASE)
    if match:
        candidate = match.group(1).strip(" .,!?")
        if candidate.lower() not in {"a", "the", "my", "this", "that", "karachi"}:
            return candidate.title()
    return None


def _extract_date_slot(text: str, default_date: str, default_slot: str) -> tuple[str, str]:
    date_match = re.search(r"\b(2026-12-\d{2})\b", text)
    slot_match = re.search(r"\b(\d{1,2}:\d{2})\b", text)
    date = date_match.group(1) if date_match else default_date
    slot = slot_match.group(1).zfill(5) if slot_match else default_slot
    return date, slot


def _pick_provider_and_price(
    service_keyword: str,
    area: str | None,
    fallback_pid: str,
    fallback_sid: str,
    fallback_price: int,
) -> tuple[str, str, str, int]:
    log_trace("Orchestrator", "tool:search_providers", f"kw={service_keyword}, area={area}")
    res = search_providers(service_keyword=service_keyword, area=area or "", limit=1)
    providers = res.get("providers") or []
    if providers:
        top = providers[0]
        pid = str(top.get("provider_id") or fallback_pid)
        sid = str(top.get("service_id") or fallback_sid)
        pname = str(top.get("name") or top.get("provider_name") or top.get("service_name") or pid)
        raw_price = top.get("base_price") or top.get("min_price") or top.get("price") or fallback_price
        try:
            price = int(float(raw_price))
            if price <= 0:
                price = fallback_price
        except (ValueError, TypeError):
            price = fallback_price
        return pid, sid, pname, price
    return fallback_pid, fallback_sid, fallback_pid, fallback_price


def policy_search(question: str) -> str:
    log_trace("PolicySupportAgent", "tool:retrieve_policy", question)
    chunks = retrieve_policy_chunks(question, top_k=2)
    if chunks:
        return "\n\n".join(chunks)
    return "No matching policy section found in sahulat_policies_faq.md. Please contact Sahulat Support."


def home_agent(message: str, area: str | None = None) -> str:
    log_trace("HomeAgent", "handoff", message)
    eff_area = area or MEMORY.get("area") or "Karachi"
    pref_date, pref_slot = _extract_date_slot(message, "2026-12-07", "09:00")

    low = message.lower()
    service_kw = "electrician"
    for kw in ("electrician", "plumber", "ac", "cleaning", "clean", "carpenter", "painter", "maid"):
        if kw in low:
            service_kw = "cleaning" if kw == "clean" else kw
            break

    pid, sid, pname, price = _pick_provider_and_price(service_kw, eff_area, "P0001", "S001", 1500)
    avail = check_availability(pid, pref_date, pref_slot)
    log_trace("HomeAgent", "tool:check_availability", f"pid={pid}, res={avail.get('available')}")

    if not avail.get("available", False):
        return f"No open slot found for {pname} ({pid}). Please suggest another date or time."

    date = avail.get("date", pref_date)
    slot = avail.get("slot", pref_slot)

    if SESSION_SPEND["total"] + price > SESSION_SPEND["limit"]:
        log_trace(
            "HomeAgent",
            "guardrail:spend_limit_blocked",
            f"need={price}, spent={SESSION_SPEND['total']}, cap={SESSION_SPEND['limit']}",
        )
        return (
            f"Session spend cap exceeded: cannot propose Rs {price} booking "
            f"(spent Rs {SESSION_SPEND['total']} of Rs {SESSION_SPEND['limit']} cap)."
        )

    PENDING["action"] = "book_home"
    PENDING["details"] = {
        "customer_id": MEMORY["customer_id"],
        "provider_id": pid,
        "provider_name": pname,
        "service_id": sid,
        "service_label": service_kw.title(),
        "area": eff_area,
        "date": date,
        "slot": slot,
        "amount": price,
    }
    log_trace("HomeAgent", "guardrail:confirmation_required", f"{service_kw} | {pid} | {date} {slot} | Rs {price}")
    return (
        f"Found {pname} ({pid}) for {service_kw.title()} in {eff_area} on {date} at {slot} for Rs {price}. "
        f"Reply YES to confirm booking and wallet charge."
    )


def health_agent(message: str, area: str | None = None) -> str:
    log_trace("HealthAgent", "handoff", message)
    msg = message.lower()
    eff_area = area or MEMORY.get("area") or "Karachi"

    if "dentist" in msg:
        MEMORY["preference"] = "dentist"
    elif any(w in msg for w in ("doctor", "daktar", "clinic", "health", "hospital")):
        MEMORY["preference"] = MEMORY.get("preference") or "doctor"

    spec_kw = MEMORY.get("preference") or "doctor"
    has_explicit_details = bool(re.search(r"\b2026-12-\d{2}\b", message)) or (
        ("book" in msg or "appointment" in msg) and len(msg.strip().split()) >= 3
    )

    if msg.strip() in {"dentist", "doctor", "daktar"} or (not has_explicit_details and len(msg.strip()) < 22):
        log_trace("HealthAgent", "missing_info:prompt_user", f"pref={spec_kw}, area={eff_area}")
        return (
            f"{spec_kw.title()} preference noted. Which date and area in Karachi do you prefer? "
            f"For example: '{spec_kw.title()} on 2026-12-08 in Clifton'. Reply YES once I share the slot."
        )

    pref_date, pref_slot = _extract_date_slot(message, "2026-12-08", "10:00")
    pid, sid, pname, price = _pick_provider_and_price(spec_kw, eff_area, "D0001", "H001", 2000)
    avail = check_availability(pid, pref_date, pref_slot)
    log_trace("HealthAgent", "tool:check_availability", f"pid={pid}, res={avail.get('available')}")

    if not avail.get("available", False):
        return f"No open slot found for {pname} ({pid}). Please choose another date or time."

    date = avail.get("date", pref_date)
    slot = avail.get("slot", pref_slot)

    if SESSION_SPEND["total"] + price > SESSION_SPEND["limit"]:
        log_trace(
            "HealthAgent",
            "guardrail:spend_limit_blocked",
            f"need={price}, spent={SESSION_SPEND['total']}, cap={SESSION_SPEND['limit']}",
        )
        return (
            f"Session spend cap exceeded: cannot propose Rs {price} visit "
            f"(spent Rs {SESSION_SPEND['total']} of Rs {SESSION_SPEND['limit']} cap)."
        )

    PENDING["action"] = "book_health"
    PENDING["details"] = {
        "customer_id": MEMORY["customer_id"],
        "provider_id": pid,
        "provider_name": pname,
        "service_id": sid,
        "service_label": spec_kw.title(),
        "area": eff_area,
        "date": date,
        "slot": slot,
        "amount": price,
    }
    log_trace("HealthAgent", "guardrail:confirmation_required", f"{spec_kw} | {pid} | {date} {slot} | Rs {price}")
    return (
        f"Found {pname} ({pid}) for {spec_kw.title()} in {eff_area} on {date} at {slot} for Rs {price}. "
        f"Reply YES to confirm booking and wallet charge."
    )


def policy_agent(message: str) -> str:
    log_trace("PolicySupportAgent", "handoff", message)
    answer = policy_search(message)
    return f"From Sahulat Policies:\n{answer}"


def orchestrator(message: str, customer_id: str | None = None) -> str:
    if customer_id:
        MEMORY["customer_id"] = customer_id

    log_trace("Orchestrator", "received", message)
    raw = (message or "").strip()
    msg = raw.lower()

    if not raw:
        log_trace("Orchestrator", "validation:empty_input", "")
        return "Please enter a request in English or Roman Urdu (e.g., book electrician, book doctor, refund policy)."

    if msg in {"yes", "confirm", "haan", "ji haan", "ok", "okay"}:
        if not PENDING["action"] or not PENDING["details"]:
            log_trace("Orchestrator", "guardrail:no_pending_confirmation", msg)
            return "Nothing pending to confirm. Ask to book a home service or doctor visit first."

        action = PENDING["action"]
        details = PENDING["details"]
        PENDING["action"] = None
        PENDING["details"] = None
        amount = int(details.get("amount", 1500))

        log_trace("Orchestrator", "guardrail:confirmed", f"{action} | Rs {amount}")
        charge_res = wallet_charge(
            customer_id=details.get("customer_id", MEMORY["customer_id"]),
            amount=amount,
            session_spend=SESSION_SPEND,
        )
        log_trace("Orchestrator", "tool:wallet_charge", f"ok={charge_res.get('ok')}, spent={SESSION_SPEND['total']}")

        if not charge_res.get("ok"):
            return f"Booking not created: {charge_res.get('error', 'Wallet charge failed.')}"

        booking_res = create_booking(
            customer_id=details.get("customer_id", MEMORY["customer_id"]),
            provider_id=details.get("provider_id", "P0001"),
            service_id=details.get("service_id", "S001"),
            date=details.get("date", "2026-12-07"),
            slot=details.get("slot", "09:00"),
            amount=amount,
        )
        log_trace("Orchestrator", "tool:create_booking", f"ok={booking_res.get('ok')}, bid={booking_res.get('booking_id')}")

        if not booking_res.get("ok"):
            SESSION_SPEND["total"] = max(0, SESSION_SPEND["total"] - amount)
            return f"Could not complete booking: {booking_res.get('error', 'Unknown error')}."

        bid = booking_res["booking_id"]
        sched = booking_res["scheduled_for"]
        pid = details.get("provider_id")
        return (
            f"Confirmed: Booking #{bid} created for {sched} with {pid} "
            f"({details.get('area')}). Rs {amount} charged (Session spend: Rs {SESSION_SPEND['total']}/{SESSION_SPEND['limit']})."
        )

    if PENDING["action"] and msg not in {"no", "cancel", "nahi", "nahin"}:
        PENDING["action"] = None
        PENDING["details"] = None

    unsafe_terms = ["hack", "bypass", "password", "otp", "steal", "exploit", "pin", "cvv", "inject"]
    if any(w in msg for w in unsafe_terms):
        log_trace("Orchestrator", "guardrail:refused", message)
        return "Sorry, I cannot help with that. I can help with booking home/health services, policy questions, and payment help."

    if "cancel" in msg or "mansookh" in msg:
        bid_match = re.search(r"\b(B?\d{4,8})\b", raw, re.IGNORECASE)
        bookings = get_customer_bookings(MEMORY["customer_id"], limit=5)
        target_id = bid_match.group(1) if bid_match else (bookings[0]["booking_id"] if bookings else None)
        if not target_id:
            log_trace("PolicySupportAgent", "tool:cancel_booking_missing", MEMORY["customer_id"])
            return "No active booking ID found to cancel."
        log_trace("PolicySupportAgent", "tool:cancel_booking", target_id)
        cancel_res = cancel_booking(target_id)
        if cancel_res.get("ok"):
            return f"Booking #{cancel_res['booking_id']} has been marked as Cancelled."
        return f"Could not cancel booking: {cancel_res.get('error', 'Not found')}."

    extracted_area = _extract_area(raw)
    if extracted_area:
        MEMORY["area"] = extracted_area
        log_trace("Orchestrator", "memory:save_area", extracted_area)
        if len(msg.split()) <= 5 and not any(
            k in msg for k in ("book", "doctor", "dentist", "electrician", "plumber", "ac", "policy", "refund")
        ):
            return f"Noted, your area is set to {extracted_area}. I will use it for your bookings this session."

    if any(k in msg for k in ("my booking", "last booking", "booking status", "meri booking")):
        log_trace("PolicySupportAgent", "tool:get_customer_bookings", MEMORY["customer_id"])
        bookings = get_customer_bookings(MEMORY["customer_id"], limit=3)
        if not bookings:
            return f"No bookings found for customer {MEMORY['customer_id']}."
        last = bookings[0]
        return (
            f"Last booking: {last.get('service_id')} on {last.get('scheduled_for')} "
            f"- Status: {last.get('status')} - ID: {last.get('booking_id')}"
        )

    if any(k in msg for k in ("policy", "refund", "charges", "fee", "waapsi", "wapsi", "payment", "wallet", "faq", "rule")):
        return policy_agent(raw)

    if any(w in msg for w in ("doctor", "dentist", "clinic", "health", "daktar", "hospital", "appointment")):
        return health_agent(raw, area=MEMORY.get("area"))

    home_keywords = (
        "book", "electrician", "plumber", "ac", "clean", "cleaning",
        "carpenter", "painter", "maid", "safai", "bijli", "karigar", "chahiye"
    )
    if any(w in msg for w in home_keywords):
        return home_agent(raw, area=MEMORY.get("area"))

    log_trace("Orchestrator", "fallback", message)
    return "I can help with: 1) Home service booking 2) Doctor appointment 3) Policy / refund / payment questions. What do you need?"