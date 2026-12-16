from pathlib import Path
from typing import Dict, Any
from fpdf import FPDF

def format_whatsapp_quote(quote: Dict[str, Any], operator_name: str = "Arusha Safari Fleet") -> str:
    b = quote["breakdown"]
    v = quote["vehicles"][0] if quote["vehicles"] else {"plate_number": "TBD", "make_model": "4x4 Land Cruiser", "risk_score": 0, "risk_level": "LOW"}

    lines = [
        f"*{operator_name.upper()} — SAFARI QUOTATION*",
        f"Ref: `{quote['quote_ref']}` | Season: {quote['season']}",
        f"Dates: {quote['start_date']} to {quote['end_date']} ({quote['days']}D/{quote['nights']}N)",
        f"Party: {quote['adults']} Adults, {quote['children']} Children ({quote['rooms']} Room(s))",
        "",
        "*ITINERARY & ACCOMMODATION:*",
    ]
    for item in quote["itinerary"]:
        lines.append(f"• Day {item['day']} ({item['date']}): {item['park']} — _{item['lodge']}_ ({item['meal_plan']})")

    lines.extend(["", "*ASSIGNED 4x4 FLEET & TELEMATICS SAFETY SCORE:*"])
    vehicles = quote.get("vehicles") or [v]
    for veh in vehicles:
        lines.append(
            f"• {veh['make_model']} (`{veh['plate_number']}`) — *{veh['risk_level']} RISK* (Score: {veh['risk_score']}/100, {veh.get('risk_source', 'sample data')})"
        )

    lines.extend([
        "",
        "*PRICE SUMMARY (USD):*",
        f"• Total Package: *${b['grand_total_usd']:,.2f}*",
        f"• Per Adult Sharing: *${b['per_adult_usd']:,.2f}*",
        f"• 30% Booking Deposit: *${b.get('deposit_30pct_usd', round(b['grand_total_usd']*0.3, 2)):,.2f}*",
        f"• Verify Bank Wire Seal: {quote.get('wire_verify_url', 'https://workers.dev')}",
        "_(Includes private 4x4 safari cruiser, English-speaking driver-guide, TANAPA/NCAA park & crater fees, and accommodation as listed.)_",
    ])
    if quote.get("warnings"):
        lines.extend(["", "*NOTES / ASSUMPTIONS:*"])
        for w in quote["warnings"]:
            lines.append(f"• {w}")
    return "\n".join(lines)

def generate_pdf_quote(quote: Dict[str, Any], out_path: Path, operator_name: str = "Arusha Safari Fleet") -> Path:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Header
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, f"{operator_name} - Safari Quotation", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Ref: {quote['quote_ref']}  |  Dates: {quote['start_date']} to {quote['end_date']} ({quote['days']}D/{quote['nights']}N)  |  Season: {quote['season']}", ln=True)
    pdf.cell(0, 6, f"Guests: {quote['adults']} Adults, {quote['children']} Children  |  Rooms: {quote['rooms']}", ln=True)
    pdf.ln(4)

    # Vehicle & Safety Moat Box
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Assigned Fleet & Telematics Safety Verification", ln=True)
    pdf.set_font("Helvetica", "", 10)
    for veh in (quote.get("vehicles") or [quote["vehicles"][0]]):
        pdf.cell(0, 6, f"Vehicle: {veh['make_model']} ({veh['plate_number']}) | Safety Rating: {veh['risk_level']} RISK (Score {veh['risk_score']}/100)", ln=True)
    pdf.ln(4)

    # Itinerary Table
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(15, 7, "Day", border=1)
    pdf.cell(28, 7, "Date", border=1)
    pdf.cell(35, 7, "Park", border=1)
    pdf.cell(82, 7, "Lodge / Camp", border=1)
    pdf.cell(30, 7, "Est. USD", border=1, ln=True)

    pdf.set_font("Helvetica", "", 9)
    for item in quote["itinerary"]:
        day_total = item["lodge_cost_usd"] + item["park_fees_usd"]
        pdf.cell(15, 7, str(item["day"]), border=1)
        pdf.cell(28, 7, item["date"], border=1)
        pdf.cell(35, 7, item["park"], border=1)
        pdf.cell(82, 7, f"{item['lodge'][:38]} ({item['meal_plan']})", border=1)
        pdf.cell(30, 7, f"${day_total:,.2f}", border=1, ln=True)

    pdf.ln(5)
    b = quote["breakdown"]
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, f"Total Package Price: USD ${b['grand_total_usd']:,.2f}  (${b['per_adult_usd']:,.2f} per adult)  |  30% Deposit: ${b.get('deposit_30pct_usd', round(b['grand_total_usd']*0.3, 2)):,.2f}", ln=True)
    if quote.get("wire_verify_url"):
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5, f"Verify USD Wire Account (LERO Muhuri): {quote['wire_verify_url']}", ln=True)
    if quote.get("warnings"):
        pdf.ln(3)
        pdf.set_font("Helvetica", "I", 9)
        for w in quote["warnings"]:
            pdf.cell(0, 5, f"Note: {w}", ln=True)

    pdf.output(str(out_path))
    return out_path
