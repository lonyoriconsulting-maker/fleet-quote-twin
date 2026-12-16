import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Any, Tuple
import requests

DB_PATH = Path(__file__).parent / "quote_twin.db"
DAILY_CAP = 40
ALERT_THRESHOLD = int(DAILY_CAP * 0.8)  # 32 calls
CACHE_TTL_SEC = 7 * 86400               # 7 days for static inquiry parses

PARK_GAZETTEER = {
    "serengeti": "Serengeti",
    "ngorongoro": "Ngorongoro",
    "crater": "Ngorongoro",
    "tarangire": "Tarangire",
    "manyara": "Manyara",
    "arusha": "Arusha",
    "kilimanjaro": "Kilimanjaro",
    "ndutu": "Ndutu",
    "mikumi": "Mikumi",
    "ruaha": "Ruaha",
    "nyerere": "Nyerere",
    "selous": "Nyerere",
}

def _cache_key(inquiry: str, operator_id: str) -> str:
    norm = " ".join(inquiry.lower().split())
    return hashlib.sha256(f"{operator_id}:{norm}".encode()).hexdigest()

def get_quota_status(operator_id: str) -> Dict[str, Any]:
    today = date.today().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT calls_used FROM quota_log WHERE operator_id = ? AND log_date = ?",
            (operator_id, today),
        ).fetchone()
    used = row[0] if row else 0
    return {
        "used": used,
        "cap": DAILY_CAP,
        "alert": used >= ALERT_THRESHOLD,
        "exhausted": used >= DAILY_CAP,
    }

def _increment_quota(operator_id: str) -> None:
    today = date.today().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """INSERT INTO quota_log (operator_id, log_date, calls_used) VALUES (?, ?, 1)
               ON CONFLICT(operator_id, log_date) DO UPDATE SET calls_used = calls_used + 1""",
            (operator_id, today),
        )

def parse_with_regex(inquiry: str) -> Dict[str, Any]:
    """100% offline deterministic parser for Northern Tanzania safari inquiries."""
    text = inquiry.lower()

    # Pax extraction
    adults = 2
    children = 0
    guessed_pax = True
    m_pax = re.search(r"(\d+)\s*(?:pax|adults?|people|guests?|persons?)", text)
    if m_pax:
        adults = int(m_pax.group(1))
        guessed_pax = False
    elif m_sw := re.search(r"\b(?:watu|wageni|watu wazima)\s+(\d+)", text):
        adults = int(m_sw.group(1))
        guessed_pax = False
    m_child = re.search(r"(\d+)\s*(?:kids?|children|child)", text)
    if m_child:
        children = int(m_child.group(1))
        guessed_pax = False

    # Days / nights extraction
    days = 4
    m_days = re.search(r"(\d+)\s*(?:days?|d\b)", text)
    m_nights = re.search(r"(\d+)\s*(?:nights?|n\b)", text)
    if m_days:
        days = int(m_days.group(1))
    elif m_nights:
        days = int(m_nights.group(1)) + 1
    elif m_siku := re.search(r"\bsiku\s+(\d+)", text):
        days = int(m_siku.group(1))

    # Start date extraction (YYYY-MM-DD or DD/MM/YYYY or Month DD)
    start_dt = date.today() + timedelta(days=14)
    guessed_date = True
    m_iso = re.search(r"(202\d-\d{2}-\d{2})", text)
    if m_iso:
        start_dt = date.fromisoformat(m_iso.group(1))
        guessed_date = False
    else:
        # English and Swahili month prefixes; "10 January 2027" and "January 10, 2027"
        months = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
                  "sep": 9, "oct": 10, "nov": 11, "dec": 12, "machi": 3, "aprili": 4, "mei": 5,
                  "juni": 6, "julai": 7, "agosti": 8, "okt": 10, "des": 12}
        mon = (r"(january|february|march|april|may|june|july|august|september|october|november|december|"
               r"januari|februari|machi|aprili|mei|juni|julai|agosti|septemba|oktoba|novemba|desemba|"
               r"jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\b")
        day = r"(\d{1,2})(?:st|nd|rd|th)?\b"
        year = r"(?:[\s,]+(202\d))?"
        m_dm = re.search(rf"\b{day}\s+(?:of\s+)?{mon}{year}", text)
        m_md = re.search(rf"\b{mon}\s+{day}{year}", text)
        found = None
        if m_dm:
            found = (m_dm.group(1), m_dm.group(2), m_dm.group(3))
        elif m_md:
            found = (m_md.group(2), m_md.group(1), m_md.group(3))
        if found:
            d, name, yr = found
            month = months.get(name) or months[name[:3]]
            start_dt = date(int(yr or date.today().year), month, int(d))
            if not yr and start_dt < date.today():
                start_dt = start_dt.replace(year=start_dt.year + 1)
            guessed_date = False

    # Parks ordered by appearance in text
    found_parks = []
    for kw, canonical in PARK_GAZETTEER.items():
        idx = text.find(kw)
        if idx != -1:
            found_parks.append((idx, canonical))
    found_parks.sort(key=lambda x: x[0])
    parks = []
    for _, p in found_parks:
        if p not in parks:
            parks.append(p)
    guessed_parks = False
    if not parks:
        parks = ["Serengeti", "Ngorongoro"]
        guessed_parks = True

    # Tier / meal plan
    tier = "midrange"
    if any(w in text for w in ["luxury", "5 star", "five star", "tented camp", "high end"]):
        tier = "luxury"
    elif any(w in text for w in ["budget", "camping", "basic"]):
        tier = "budget"

    meal_plan = "AI" if "all inclusive" in text else ("HB" if "half board" in text else "FB")
    rooms = max(1, (adults + 1) // 2)

    return {
        "adults": adults,
        "children": children,
        "days": days,
        "nights": max(1, days - 1),
        "start_date": start_dt.isoformat(),
        "parks": parks,
        "tier": tier,
        "rooms": rooms,
        "room_type": "double" if adults >= 2 else "single",
        "meal_plan": meal_plan,
        "client_name": "Valued Guest",
        "guessed_pax": guessed_pax,
        "guessed_date": guessed_date,
        "guessed_parks": guessed_parks,
    }

def _normalize_llm_parsed(raw: Dict[str, Any], inquiry: str) -> Dict[str, Any]:
    baseline = parse_with_regex(inquiry)
    adults = baseline["adults"] if baseline["guessed_pax"] else int(raw.get("adults") or baseline["adults"])
    children = baseline["children"] if baseline["guessed_pax"] else int(raw.get("children") or 0)
    days = max(1, int(raw.get("days") or baseline["days"]))
    nights = max(1, int(raw.get("nights") or (days - 1)))

    start_date = baseline["start_date"]
    if not baseline["guessed_date"] and raw.get("start_date"):
        try:
            start_date = date.fromisoformat(str(raw["start_date"])[:10]).isoformat()
        except ValueError:
            start_date = baseline["start_date"]

    norm_parks = []
    for p in (raw.get("parks") or []):
        p_low = str(p).lower()
        matched = next((canon for kw, canon in PARK_GAZETTEER.items() if kw in p_low), None)
        if matched and matched not in norm_parks:
            norm_parks.append(matched)
    if not norm_parks:
        norm_parks = baseline["parks"]

    tier = str(raw.get("tier") or baseline["tier"]).lower()
    if tier not in ("budget", "midrange", "luxury"):
        tier = baseline["tier"]

    meal_plan = str(raw.get("meal_plan") or baseline["meal_plan"]).upper()
    if meal_plan not in ("FB", "HB", "AI"):
        meal_plan = baseline["meal_plan"]

    rooms = max(1, int(raw.get("rooms") or ((adults + 1) // 2)))
    room_type = str(raw.get("room_type") or ("double" if adults >= 2 else "single")).lower()
    if room_type not in ("double", "single", "triple"):
        room_type = "double" if adults >= 2 else "single"

    return {
        "adults": max(1, adults),
        "children": max(0, children),
        "days": days,
        "nights": nights,
        "start_date": start_date,
        "parks": norm_parks,
        "tier": tier,
        "rooms": rooms,
        "room_type": room_type,
        "meal_plan": meal_plan,
        "client_name": str(raw.get("client_name") or "Valued Guest").strip() or "Valued Guest",
        "guessed_pax": baseline["guessed_pax"],
        "guessed_date": baseline["guessed_date"],
        "guessed_parks": baseline["guessed_parks"] and norm_parks == baseline["parks"],
    }

def _call_openai_compat(url: str, api_key: str, model: str, inquiry: str) -> Dict[str, Any]:
    prompt = (
        f"Today is {date.today().isoformat()}. Extract safari inquiry fields as strict JSON ONLY with keys: "
        "adults(int|null), children(int|null), days(int|null), nights(int|null), start_date(YYYY-MM-DD|null), "
        "parks(list of strings), tier('budget'|'midrange'|'luxury'), rooms(int|null), "
        "room_type('double'|'single'|'triple'), meal_plan('FB'|'HB'|'AI'), client_name(str). "
        "Do NOT guess missing start_date or guest counts; return null if omitted. "
        f"Inquiry: {inquiry}"
    )
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        },
        timeout=8,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return _normalize_llm_parsed(json.loads(content), inquiry)

def parse_inquiry(inquiry: str, operator_id: str, offline_mode: bool = False) -> Tuple[Dict[str, Any], str]:
    """Returns (parsed_dict, source_label). Cache -> LLM Chain -> Regex Fallback."""
    key = _cache_key(inquiry, operator_id)
    now = int(time.time())

    # 1. Check SQLite prompt cache
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT parsed_json, parser_used, created_at, ttl_seconds FROM prompt_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
    if row and (now - row[2]) < row[3]:
        return json.loads(row[0]), f"cache:{row[1]}"

    quota = get_quota_status(operator_id)
    if offline_mode or quota["exhausted"]:
        parsed = parse_with_regex(inquiry)
        source = "regex:offline" if offline_mode else "regex:quota_cap"
    else:
        # 2. Ordered LLM Failover Chain (LLM used ONLY for parsing)
        providers = [
            ("freelm", os.getenv("FREELM_BASE_URL", ""), os.getenv("FREELM_API_KEY", ""), os.getenv("FREELM_MODEL", "default")),
            ("groq", "https://groq.com", os.getenv("GROQ_API_KEY", ""), "llama-3.1-8b-instant"),
            ("gemini", "https://googleapis.com", os.getenv("GEMINI_API_KEY", ""), "gemini-2.5-flash"),
            ("cerebras", "https://cerebras.ai", os.getenv("CEREBRAS_API_KEY", ""), "llama3.1-8b"),
        ]
        parsed = None
        source = "regex:fallback"
        for name, url, api_key, model in providers:
            if not url or not api_key:
                continue
            try:
                parsed = _call_openai_compat(url, api_key, model, inquiry)
                _increment_quota(operator_id)
                source = f"llm:{name}"
                break
            except Exception:
                continue

        if parsed is None:
            parsed = parse_with_regex(inquiry)

    # 3. Store in SQLite cache
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO prompt_cache (cache_key, parsed_json, parser_used, created_at, ttl_seconds)
               VALUES (?, ?, ?, ?, ?)""",
            (key, json.dumps(parsed), source, now, CACHE_TTL_SEC),
        )
    return parsed, source
