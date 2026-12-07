from fpdf import FPDF

pdf = FPDF()
pdf.add_page()
pdf.set_auto_page_break(auto=True, margin=15)

# Header
pdf.set_font("Helvetica", "B", 16)
pdf.cell(0, 10, "FLEET QUOTE TWIN - BY LERO SYSTEMS (ARUSHA)", ln=True)
pdf.set_font("Helvetica", "I", 11)
pdf.cell(0, 7, "Turn WhatsApp Safari Inquiries into Priced PDF + WhatsApp Quotes in <3 Minutes", ln=True)
pdf.ln(5)

# Section 1: Problem
pdf.set_font("Helvetica", "B", 12)
pdf.cell(0, 8, "1. THE PROBLEM", ln=True)
pdf.set_font("Helvetica", "", 10)
problems = [
    "- Agents expect quotes in minutes; Excel + Word + lodge PDFs take 30-60 minutes per inquiry.",
    "- Slow replies lose bookings to faster operators.",
    "- Unreliable office internet stalls cloud-only tools."
]
for p in problems:
    pdf.cell(0, 6, p, ln=True)
pdf.ln(4)

# Section 2: How it works
pdf.set_font("Helvetica", "B", 12)
pdf.cell(0, 8, "2. HOW FLEET QUOTE TWIN WORKS", ln=True)
pdf.set_font("Helvetica", "", 10)
steps = [
    "1. Paste raw WhatsApp inquiry -> extracts pax, dates, parks, and room plan automatically.",
    "2. Checks your 4x4 fleet availability & pulls your exact seasonal lodge rates from CSV.",
    "3. Outputs a branded PDF + copy-ready WhatsApp quote with verified Telematics Safety Rating.",
    "4. Works 100% OFFLINE when office internet goes down."
]
for s in steps:
    pdf.cell(0, 6, s, ln=True)
pdf.ln(4)

# Section 3: Plans
pdf.set_font("Helvetica", "B", 12)
pdf.cell(0, 8, "3. PLANS & FOUNDING CLIENT OFFER (TZS)", ln=True)
pdf.set_font("Helvetica", "", 10)
plans = [
    "- Starter: TZS 150,000/mo (50 quotes/mo, 10 lodges, WhatsApp quote text)",
    "- Operator (Recommended): TZS 350,000/mo (200 quotes/mo, branded PDF, Telematics Risk Score)",
    "- Fleet Bundle: TZS 500,000/mo (Operator + Fleet Ops OS + Fuel/Driver Analytics)",
    "- Setup Fee: TZS 200,000 (Founding Clients: TZS 100,000 one-time + 1st Month FREE)"
]
for pl in plans:
    pdf.cell(0, 6, pl, ln=True)
pdf.ln(6)

# Footer
pdf.set_font("Helvetica", "B", 10)
pdf.cell(0, 7, "Contact: Lonyori Ole-Meiludie | WhatsApp: +255 704 661 822 | Arusha, Tanzania", ln=True)

pdf.output("sales_kit/Fleet_Quote_Twin_Brief.pdf")
print("OK: Saved sales_kit/Fleet_Quote_Twin_Brief.pdf")
