#!/usr/bin/env python3
"""
5-Second Monday 21 Dec Operator Demo Kit Generator.
Usage:
  PYTHONPATH=. .venv/bin/python sales_kit/generate_operator_kit.py --operator "DeMi Tours" --slug demi_tours --contact "Caudence"
"""
import argparse
from pathlib import Path
from db import init_db
from csv_loader import load_rates_csv, SAMPLE_CSV
from parser import parse_inquiry
from quote_engine import build_quote
from output_gen import format_whatsapp_quote, generate_pdf_quote

SAMPLE_INQUIRY = (
    "Hi! Looking for 5 days safari starting Jul 15 for 2 adults and 1 child. "
    "Tarangire, Serengeti and Ngorongoro crater. Midrange FB."
)

def build_kit(operator_name: str, operator_slug: str, contact_name: str, out_dir: Path) -> Path:
    init_db()
    load_rates_csv(operator_slug, SAMPLE_CSV)
    parsed, _ = parse_inquiry(SAMPLE_INQUIRY, operator_slug, offline_mode=True)
    quote = build_quote(parsed, operator_slug, margin_pct=18.0)

    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = generate_pdf_quote(
        quote,
        out_dir / f"{operator_slug}_sample_quote.pdf",
        operator_name=operator_name,
    )
    wa_quote = format_whatsapp_quote(quote, operator_name=operator_name)

    pitch_msg = (
        f"Habari {contact_name}, I'm Lonyori from LERO Systems here in Arusha. "
        f"I built a custom 3-minute WhatsApp Safari Quoting & USD Wire-Protection demo for *{operator_name}* "
        f"(calculates TANAPA/NCAA park & crater fees, assigns your safest 4x4 cruiser, and attaches a tamper-proof deposit seal).\n\n"
        f"• Live Quoting App: https://streamlit.app"
        f"• 30% Deposit Wire Verification Link ({quote['quote_ref']}): {quote['wire_verify_url']}\n\n"
        f"Can I drop by your Arusha office for 10 minutes on Monday to show you on your phone?"
    )

    md_path = out_dir / f"{operator_slug}_monday_kit.md"
    md_path.write_text(
        f"# {operator_name} — Monday 21 Dec Outreach & Demo Kit\n\n"
        f"## 1. Ready-to-Send WhatsApp Outreach Message\n```text\n{pitch_msg}\n```\n\n"
        f"## 2. Live 3-Minute Demo Output ({quote['quote_ref']})\n```text\n{wa_quote}\n```\n\n"
        f"## 3. Branded Sample PDF\nSaved at: `{pdf_path}`\n",
        encoding="utf-8",
    )
    return md_path

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--operator", required=True, help="Operator display name, e.g. 'DeMi Tours'")
    ap.add_argument("--slug", required=True, help="Operator DB ID, e.g. 'demi_tours'")
    ap.add_argument("--contact", default="Team", help="Director or manager name")
    ap.add_argument("--out", default="sales_kit/generated", help="Output directory")
    args = ap.parse_args()
    kit_md = build_kit(args.operator, args.slug, args.contact, Path(args.out))
    print(f"GENERATED DEMO KIT: {kit_md}")
    print(kit_md.read_text(encoding="utf-8"))
