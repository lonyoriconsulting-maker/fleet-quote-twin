import sqlite3
import tempfile
from datetime import date, timedelta
from pathlib import Path
import streamlit as st
from fpdf import FPDF
from db import init_db, DB_PATH
from csv_loader import load_rates_csv, SAMPLE_CSV
from parser import parse_inquiry, get_quota_status
from quote_engine import build_quote
from fleet_adapter import score_standalone_fleet
from output_gen import format_whatsapp_quote, generate_pdf_quote

st.set_page_config(page_title="Fleet Quote Twin", layout="wide")
init_db()

st.title("Fleet Quote Twin - Arusha Safari & Fleet Quoting")

# Sidebar: Operator Switcher, Offline Toggle, Quota Monitor
with st.sidebar:
    st.header("Operator Context")
    operator_id = st.text_input("Operator ID", value="op_demo")
    operator_name = st.text_input("Company Name", value="Arusha Safari Fleet")
    margin_pct = st.slider("Markup Margin (%)", min_value=5, max_value=40, value=15)
    offline_mode = st.toggle("Offline Mode (Regex + SQLite Only)", value=False)

    st.divider()
    quota = get_quota_status(operator_id)
    st.metric("Daily LLM Parse Quota", f"{quota['used']} / {quota['cap']}")
    if quota["exhausted"]:
        st.error("Daily LLM cap reached (40/40). Locked to offline regex.")
    elif quota["alert"]:
        st.warning("80% daily LLM quota reached (32/40).")

tab_quote, tab_fleet, tab_onboard, tab_usage, tab_billing = st.tabs([
    "1. Generate Quote (<5m)",
    "2. 4x4 Fleet & Fuel Watch",
    "3. Operator Onboarding",
    "4. Usage & Quota Dashboard",
    "5. Pricing & Manual Invoice",
])

# --- TAB 1: QUOTE GENERATOR ---
with tab_quote:
    inquiry = st.text_area(
        "Paste Customer WhatsApp Inquiry",
        height=130,
        placeholder="e.g., Hi! Looking for 5 days safari starting Jul 15 for 2 adults and 1 child. Tarangire, Serengeti and Ngorongoro crater. Midrange FB.",
    )

    if st.button("Generate Quote (<5 min)", type="primary", disabled=not inquiry.strip()):
        parsed, source = parse_inquiry(inquiry, operator_id, offline_mode=offline_mode)
        quote = build_quote(parsed, operator_id, margin_pct=float(margin_pct))
        wa_text = format_whatsapp_quote(quote, operator_name=operator_name)

        st.caption(f"Parser source: `{source}` | Season: `{quote['season']}` | Ref: `{quote['quote_ref']}`")
        for w in quote.get("warnings", []):
            st.warning(w)

        col1, col2 = st.columns(2)
        with col1:
            st.subheader("WhatsApp Ready Block (Click top-right icon to copy)")
            st.code(wa_text, language="markdown")

            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                pdf_path = generate_pdf_quote(quote, Path(tmp.name), operator_name=operator_name)
            with open(pdf_path, "rb") as f:
                st.download_button(
                    label="Download Branded PDF Quote",
                    data=f.read(),
                    file_name=f"{quote['quote_ref']}.pdf",
                    mime="application/pdf",
                )

        with col2:
            st.subheader("Assigned 4x4 & Telematics Safety Score")
            for v in quote["vehicles"]:
                st.info(f"**{v['make_model']}** (`{v['plate_number']}`) - **{v['risk_level']} RISK** ({v['risk_score']}/100)")

            st.subheader("Deterministic Price Breakdown (USD)")
            b = quote["breakdown"]
            st.write(f"- **4x4 Fleet:** ${b['vehicle_total_usd']:,.2f}")
            st.write(f"- **Lodges:** ${b['lodge_total_usd']:,.2f}")
            st.write(f"- **Park & Crater Fees:** ${b['park_fees_usd']:,.2f}")
            st.write(f"- **Operator Margin ({margin_pct}%):** ${b['margin_usd']:,.2f}")
            st.success(f"**Grand Total:** \${b['grand_total_usd']:,.2f}  |  **Per Adult:** \${b['per_adult_usd']:,.2f}  |  **30% Deposit:** \${b.get('deposit_30pct_usd', 0):,.2f}")
            if quote.get("wire_verify_url"):
                st.link_button("Verify 30% Deposit Wire Seal (LERO Muhuri)", quote["wire_verify_url"])

# --- TAB 2: OPERATOR ONBOARDING (RATE CARD + FLEET RATES) ---
with tab_onboard:
    st.subheader(f"Onboard Operator: `{operator_id}`")
    c1, c2 = st.columns(2)

    with c1:
        st.markdown("**Step A: Upload Lodge Rate Card (CSV)**")
        st.download_button("Download Blank Lodge CSV Template", data=SAMPLE_CSV, file_name="lodge_rates_template.csv", mime="text/csv")
        uploaded_csv = st.file_uploader("Upload Operator Lodge CSV", type=["csv"])
        if uploaded_csv is not None:
            try:
                cnt = load_rates_csv(operator_id, uploaded_csv.getvalue().decode("utf-8"))
                st.success(f"Loaded {cnt} lodge rates for {operator_id}.")
            except Exception as e:
                st.error(str(e))
        if st.button("Seed Sample Northern Circuit Rates"):
            cnt = load_rates_csv(operator_id, SAMPLE_CSV)
            st.success(f"Seeded {cnt} sample rates for {operator_id}.")

    with c2:
        st.markdown("**Step B: Register 4x4 Daily Rate Override**")
        with st.form("veh_rate_form"):
            plate = st.text_input("Plate Number (must match telematics-safety-engine)", value="T234 BCD")
            v_class = st.selectbox("Vehicle Class", ["4x4_extended", "4x4_standard"])
            seats = st.number_input("Passenger Seats", min_value=4, max_value=9, value=7)
            daily_usd = st.number_input("Daily Vehicle Rate (USD)", min_value=100.0, max_value=600.0, value=240.0)
            if st.form_submit_button("Save Vehicle Rate"):
                with sqlite3.connect(DB_PATH) as conn:
                    conn.execute(
                        """INSERT OR REPLACE INTO vehicle_rates (plate_number, operator_id, vehicle_class, seats, daily_rate_usd)
                           VALUES (?, ?, ?, ?, ?)""",
                        (plate.strip(), operator_id, v_class, int(seats), float(daily_usd)),
                    )
                st.success(f"Saved {plate.strip()} @ ${daily_usd}/day for {operator_id}.")

# --- TAB 3: USAGE & QUOTA DASHBOARD ---
with tab_usage:
    st.subheader("Quota & Offline Resilience Telemetry")
    with sqlite3.connect(DB_PATH) as conn:
        rate_cnt = conn.execute("SELECT COUNT(*) FROM lodge_rates WHERE operator_id = ?", (operator_id,)).fetchone()[0]
        cache_cnt = conn.execute("SELECT COUNT(*) FROM prompt_cache").fetchone()[0]
        logs = conn.execute("SELECT operator_id, log_date, calls_used FROM quota_log ORDER BY log_date DESC LIMIT 14").fetchall()

    m1, m2, m3 = st.columns(3)
    m1.metric("Active Lodge Rates", rate_cnt)
    m2.metric("Cached Inquiries (Zero LLM Cost)", cache_cnt)
    m3.metric("Today's LLM Quota Used", f"{quota['used']} / {quota['cap']} ({int((quota['used']/quota['cap'])*100)}%)")

    if logs:
        st.table([{"Operator": r[0], "Date": r[1], "LLM Calls": r[2], "Cap": 40} for r in logs])
    else:
        st.info("No LLM calls consumed yet - offline regex & prompt cache handling 100% of load.")

# --- TAB 4: LOCKED PRICING & MANUAL INVOICE (FIRST 3 CLIENTS) ---
with tab_billing:
    st.subheader("Fleet Quote Twin - Plans (TZS)")
    st.table([
        {"Tier": "Starter", "Monthly (TZS)": "150,000", "Includes": "50 quotes/mo, 10 lodges, WhatsApp text output"},
        {"Tier": "Operator (Recommended)", "Monthly (TZS)": "350,000", "Includes": "200 quotes/mo, PDF branding, Telematics risk score on quote"},
        {"Tier": "Fleet Bundle", "Monthly (TZS)": "500,000", "Includes": "Operator + fleet-ops-os + fleet-performance dashboards"},
    ])
    st.caption("Setup Fee: TZS 200,000 (Founding Clients: TZS 100,000 + 1 month free for case-study quote).")

    st.divider()
    st.subheader("Generate Manual Proforma Invoice (PDF)")
    col_a, col_b = st.columns(2)
    with col_a:
        client_biz = st.text_input("Operator Business Name", value="Kilimanjaro Trails & Safaris Ltd")
        plan_choice = st.selectbox("Plan", ["Operator (TZS 350,000/mo)", "Starter (TZS 150,000/mo)", "Fleet Bundle (TZS 500,000/mo)"])
        founding_offer = st.checkbox("Apply Founding Client Offer (TZS 100,000 Setup + 1st Month Free)", value=True)
    with col_b:
        plan_map = {"Starter (TZS 150,000/mo)": 150000, "Operator (TZS 350,000/mo)": 350000, "Fleet Bundle (TZS 500,000/mo)": 500000}
        monthly_tzs = plan_map[plan_choice]
        setup_tzs = 100000 if founding_offer else 200000
        due_now_tzs = setup_tzs if founding_offer else (setup_tzs + monthly_tzs)
        st.metric("Total Due Now (TZS)", f"TZS {due_now_tzs:,}")

        inv_pdf = FPDF()
        inv_pdf.add_page()
        inv_pdf.set_font("Helvetica", "B", 15)
        inv_pdf.cell(0, 10, "LERO SYSTEMS / CONSULTING - PROFORMA INVOICE", ln=True)
        inv_pdf.set_font("Helvetica", "", 10)
        inv_pdf.cell(0, 6, f"Date: {date.today().isoformat()}  |  Due: {(date.today() + timedelta(days=7)).isoformat()}  |  Arusha, Tanzania", ln=True)
        inv_pdf.cell(0, 6, f"Bill To: {client_biz}", ln=True)
        inv_pdf.ln(5)
        inv_pdf.cell(0, 7, f"Plan: {plan_choice}", ln=True)
        inv_pdf.cell(0, 7, f"Onboarding & Rate Card Setup: TZS {setup_tzs:,}", ln=True)
        if founding_offer:
            inv_pdf.cell(0, 7, f"Founding Client Promotion: 1st Month ({monthly_tzs:,} TZS) Waived", ln=True)
        inv_pdf.set_font("Helvetica", "B", 12)
        inv_pdf.ln(3)
        inv_pdf.cell(0, 8, f"TOTAL DUE NOW: TZS {due_now_tzs:,}", ln=True)
        inv_pdf.set_font("Helvetica", "", 9)
        inv_pdf.ln(4)
        inv_pdf.cell(0, 6, "Payment via Bank Transfer / Lipa Namba on confirmation. Contact: +255 704 661 822", ln=True)

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_inv:
            inv_pdf.output(tmp_inv.name)
        with open(tmp_inv.name, "rb") as f_inv:
            st.download_button("Download Proforma Invoice PDF", data=f_inv.read(), file_name=f"LERO_Invoice_{client_biz[:15].replace(' ', '_')}.pdf", mime="application/pdf")


# --- TAB 5 (SHOWN AS TAB 2): STANDALONE 4x4 FLEET & FUEL WATCH ---
with tab_fleet:
    st.subheader("Standalone 4x4 Land Cruiser Fuel & Safety Watch")
    st.caption("Toyota 4.2L Diesel Land Cruiser baseline: 5.5–7.0 km/L · Flags < 4.2 km/L or stationary siphoning >= 10L")

    fc1, fc2 = st.columns(2)
    with fc1:
        st.markdown("**Log Safari Trip & Fuel Burn**")
        with st.form("fleet_log_form"):
            f_plate = st.text_input("Vehicle Plate", value="TZ 402 DQA")
            f_model = st.text_input("Vehicle Model", value="Toyota Land Cruiser 70-Series")
            f_driver = st.text_input("Driver Name", value="Juma Mollel")
            f_date = st.date_input("Trip Date", value=date.today())
            f_km = st.number_input("Distance Driven (km)", min_value=1.0, max_value=3000.0, value=335.0)
            f_liters = st.number_input("Diesel Burned (Liters)", min_value=1.0, max_value=500.0, value=54.0)
            f_speeding = st.number_input("Speeding Events (>80 km/h)", min_value=0, max_value=50, value=0)
            f_drop = st.number_input("Stationary Fuel Drop (Liters)", min_value=0.0, max_value=200.0, value=0.0)
            if st.form_submit_button("Save Trip & Update Vehicle Risk Score"):
                with sqlite3.connect(DB_PATH) as conn:
                    conn.execute(
                        """INSERT INTO fleet_logs
                           (operator_id, plate_number, make_model, driver_name, trip_date, distance_km, fuel_liters, speeding_events, stationary_drop_liters, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (operator_id, f_plate.strip().upper(), f_model.strip(), f_driver.strip(), f_date.isoformat(),
                         f"{f_km:.2f}", f"{f_liters:.2f}", int(f_speeding), f"{f_drop:.2f}", date.today().isoformat()),
                    )
                st.success(f"Logged {f_plate.strip().upper()} ({f_km:.0f} km / {f_liters:.1f} L) into standalone quote_twin.db.")

    with fc2:
        st.markdown("**Live Fleet Scorecard & WhatsApp Owner Brief**")
        fleet_rows = score_standalone_fleet(operator_id)
        if not fleet_rows:
            st.info("No trips logged yet for this operator. Log a trip on the left to compute live fuel & risk scores.")
        else:
            st.table([
                {
                    "Plate": r["plate_number"],
                    "Driver": r["driver_name"],
                    "Avg km/L": r["avg_kml"],
                    "Est. Loss (TZS)": f"{r['est_loss_tzs']:,}",
                    "Safety": f"{r['risk_level']} ({r['risk_score']}/100)",
                }
                for r in fleet_rows
            ])
            total_tzs = sum(r["est_loss_tzs"] for r in fleet_rows)
            brief_lines = [
                f"*LERO FLEET WATCH — {operator_name.upper()} ({date.today().isoformat()})*",
                f"Vehicles Tracked: {len(fleet_rows)} | Est. Preventable Diesel Loss: *TZS {total_tzs:,}*",
                "",
            ]
            for r in fleet_rows:
                brief_lines.append(
                    f"• `{r['plate_number']}` ({r['driver_name']}): {r['avg_kml']} km/L — *{r['risk_level']} RISK* ({r['risk_score']}/100)"
                )
            st.code("\n".join(brief_lines), language="markdown")
