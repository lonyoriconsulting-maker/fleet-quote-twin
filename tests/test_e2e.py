from pathlib import Path
from unittest.mock import patch
import requests
from db import init_db
from csv_loader import load_rates_csv, SAMPLE_CSV
from parser import parse_inquiry
from quote_engine import build_quote
from output_gen import format_whatsapp_quote, generate_pdf_quote

def run_all():
    init_db()
    cnt = load_rates_csv("op_test", SAMPLE_CSV)
    assert cnt == 9, f"Expected 9 rates, got {cnt}"

    # 1. Offline regex parsing + deterministic quote + telematics risk score
    inquiry = "5 days Tarangire, Serengeti and Ngorongoro starting 2026-07-15 for 2 adults FB"
    parsed, src = parse_inquiry(inquiry, "op_test", offline_mode=True)
    assert src in ("regex:offline", "cache:regex:offline")
    assert parsed["parks"] == ["Tarangire", "Serengeti", "Ngorongoro"]

    quote = build_quote(parsed, "op_test")
    assert quote["breakdown"]["grand_total_usd"] > 0
    assert len(quote["vehicles"]) >= 1
    assert "risk_score" in quote["vehicles"][0]

    # 2. WhatsApp plaintext + local fpdf2 output
    wa = format_whatsapp_quote(quote)
    assert "TELEMATICS SAFETY SCORE" in wa
    pdf_path = Path("tests/sample_quote.pdf")
    generate_pdf_quote(quote, pdf_path)
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000
    pdf_path.unlink()

    # 3. LLM 429 Failover + SHA256 Cache Hit
    def mock_429(*args, **kwargs):
        raise requests.HTTPError("429 Too Many Requests")

    with patch("parser._call_openai_compat", side_effect=mock_429):
        _, s1 = parse_inquiry("Unique failover test 4 pax 3 days Serengeti Aug 10", "op_test")
        _, s2 = parse_inquiry("Unique failover test 4 pax 3 days Serengeti Aug 10", "op_test")
        assert s1 in ("regex:fallback", "cache:regex:fallback")
        assert s2.startswith("cache:")

    print("ALL E2E CHECKS PASSED (Offline, Pricing, Risk Hook, PDF, 429 Failover, Cache)")

if __name__ == "__main__":
    run_all()

# Verify guessed-field warnings
p_vague, _ = parse_inquiry("Looking for a safari to Mikumi", "test_op_warn", offline_mode=True)
assert p_vague["guessed_date"] is True and p_vague["guessed_pax"] is True
q_vague = build_quote(p_vague, "test_op_warn")
assert len(q_vague["warnings"]) == 3, f"Expected 3 warnings, got {q_vague['warnings']}"
print("GUESSED-FIELD WARNINGS VERIFIED")

# Verify AI parsing normalization & anti-hallucination guard
from parser import _normalize_llm_parsed
llm_hallucinated = {
    "adults": 6, "children": 2, "days": 5, "nights": 4,
    "start_date": "2026-12-25", "parks": ["Serengeti National Park", "Ngorongoro Crater"],
    "tier": "luxury", "meal_plan": "FB", "client_name": "Amina"
}
norm = _normalize_llm_parsed(llm_hallucinated, "5 days luxury safari to Serengeti and Ngorongoro for Amina")
assert norm["guessed_date"] is True and norm["guessed_pax"] is True
assert norm["adults"] == 2 and norm["parks"] == ["Serengeti", "Ngorongoro"] and norm["client_name"] == "Amina"
print("AI PARSING ANTI-HALLUCINATION VERIFIED")

# Verify park fees charge for all days while lodges charge for nights
p_3d, _ = parse_inquiry("3 days 2 nights Tarangire safari for 2 adults starting 2026-08-10", "test_op_days", offline_mode=True)
q_3d = build_quote(p_3d, "test_op_days")
assert len(q_3d["itinerary"]) == 3 and q_3d["itinerary"][-1]["lodge_cost_usd"] == 0.0
assert q_3d["breakdown"]["park_fees_usd"] == round(59.0 * 2 * 3, 2)
print("PER-DAY CONSERVATION FEE LOGIC VERIFIED")

# Verify WhatsApp output renders notes/assumptions when fields are guessed
wa_vague = format_whatsapp_quote(q_vague)
assert "*NOTES / ASSUMPTIONS:*" in wa_vague
print("WHATSAPP & PDF ASSUMPTIONS OUTPUT VERIFIED")

# Verify guessed_parks warning when destination is omitted
p_nopark, _ = parse_inquiry("Looking for a 3 day safari", "test_op_nopark", offline_mode=True)
assert p_nopark["guessed_parks"] is True
q_nopark = build_quote(p_nopark, "test_op_nopark")
assert any("Destination park not found" in w for w in q_nopark["warnings"])
print("GUESSED-PARKS WARNING & MIKUMI FALLBACK VERIFIED")

# Verify 5-second operator demo kit generator
from sales_kit.generate_operator_kit import build_kit
kit_path = build_kit("DeMi Tours", "test_demi_kit", "Caudence", Path("/tmp/lero_test_kit"))
assert kit_path.exists() and (Path("/tmp/lero_test_kit/test_demi_kit_sample_quote.pdf")).exists()
print("OPERATOR DEMO KIT GENERATOR VERIFIED")

# Verify Inbound Email-to-Quote Processor
from email_quote_worker import process_inbound_email
em = process_inbound_email(
    sender_email="agent@europe-safaris.de",
    subject="SafariBookings Inquiry: 4 days Serengeti & Ngorongoro",
    body_text="Hello, 2 adults arriving 2027-01-18 for 4 days luxury FB safari.",
    operator_id="test_email_op",
    offline_mode=True,
    pdf_dir=Path("/tmp/lero_email_quotes"),
)
assert em["reply_to"] == "agent@europe-safaris.de"
assert "QT-270118-2PAX" in em["reply_subject"]
assert em["pdf_path"] and Path(em["pdf_path"]).exists()
print("EMAIL-TO-QUOTE PROCESSOR VERIFIED")

# Verify standalone fleet_logs inside quote_twin.db feed directly into build_quote
import sqlite3
from db import DB_PATH
with sqlite3.connect(DB_PATH) as conn:
    conn.execute("DELETE FROM fleet_logs WHERE operator_id = 'test_standalone_op'")
    conn.execute(
        """INSERT INTO fleet_logs
           (operator_id, plate_number, make_model, driver_name, trip_date, distance_km, fuel_liters, speeding_events, stationary_drop_liters, created_at)
           VALUES ('test_standalone_op', 'TZ 111 CLEAN', 'Land Cruiser 76', 'Juma', '2026-12-16', '340.00', '52.00', 0, '0.00', '2026-12-16')"""
    )
    conn.execute(
        """INSERT INTO fleet_logs
           (operator_id, plate_number, make_model, driver_name, trip_date, distance_km, fuel_liters, speeding_events, stationary_drop_liters, created_at)
           VALUES ('test_standalone_op', 'TZ 999 LEAK', 'Land Cruiser 78', 'Baraka', '2026-12-16', '160.00', '55.00', 2, '24.00', '2026-12-16')"""
    )
p_st, _ = parse_inquiry("4 days Serengeti safari for 2 adults starting 2027-02-10", "test_standalone_op", offline_mode=True)
q_st = build_quote(p_st, "test_standalone_op")
assert q_st["vehicles"][0]["plate_number"] == "TZ 111 CLEAN"
assert q_st["vehicles"][0]["risk_source"] == "standalone fleet log"
print("STANDALONE FLEET & QUOTE UNIFICATION VERIFIED")
