# Fleet Quote Twin

[![E2E Verification](https://github.comlonyoriconsulting-maker/fleet-quote-twin/actions/workflows/ci.yml/badge.svg)](https://github.comlonyoriconsulting-maker/fleet-quote-twin/actions/workflows/ci.yml)
![License](https://shields.io)

**[Open Live App -> https://fleet-quote-twin.streamlit.app](https://fleet-quote-twin.streamlit.app)**

**WhatsApp-native, offline-first safari & fleet quotation engine built for Northern Tanzania tour operators.**  
Turns a raw customer WhatsApp inquiry into a priced PDF + WhatsApp-ready quote in under 3 minutes—with live vehicle telematics risk scoring (`telematics-safety-engine`) embedded on every quote.

## Architecture & Quota Resilience
- **Frontend:** Streamlit (`app.py`)
- **Storage & Cache:** SQLite (`quote_twin.db`) — SHA256 prompt cache (7d TTL), operator CSV lodge rates, and hard daily quota caps (40 LLM calls/day/operator, 80% alert).
- **LLM Failover Chain (Parsing Only):** `freelm/nonstop-router` -> Groq -> Gemini -> Cerebras -> **Deterministic Northern Circuit Regex Gazetteer** (100% offline capable).
- **Pricing Engine (`quote_engine.py`):** 100% deterministic Python (season detection, CSV lodge lookup, TANAPA/NCAA park & crater fees, operator margin). Zero LLM involvement.
- **Fleet & Safety Moat (`fleet_adapter.py`):** Read-only SQLite join against `telematics-safety-engine` to assign the lowest-risk available 4x4 cruiser.
- **Output (`output_gen.py`):** Local `fpdf2` branded PDF + copy-ready WhatsApp plaintext block.

## Sample Quotation Output
```text
*ARUSHA SAFARI FLEET — SAFARI QUOTATION*
Ref: `QT-260715-2PAX` | Season: HIGH
Dates: 2026-07-15 to 2026-07-19 (5D/4N)
Party: 2 Adults, 0 Children (1 Room(s))

*ITINERARY & ACCOMMODATION:*
• Day 1 (2026-07-15): Tarangire — _Tarangire Safari Lodge_ (FB)
• Day 2 (2026-07-16): Serengeti — _Serengeti Serena Safari Lodge_ (FB)
• Day 3 (2026-07-17): Ngorongoro — _Ngorongoro Sopa Lodge_ (FB)
• Day 4 (2026-07-18): Tarangire — _Tarangire Safari Lodge_ (FB)

*ASSIGNED 4x4 FLEET & TELEMATICS SAFETY SCORE:*
• Vehicle: Land Rover Defender 110 P525 V8 (`T234 BCD`)
• Telemetry Safety Rating: *LOW RISK* (Score: 0/100 — verified fuel & speed telemetry)

*PRICE SUMMARY (USD):*
• Total Package: *\$3,861.47*
• Per Adult Sharing: *\$1,930.73*
```

## Quickstart
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. python3 tests/test_e2e.py
streamlit run app.py
```
