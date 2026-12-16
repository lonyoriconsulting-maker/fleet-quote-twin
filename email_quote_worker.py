#!/usr/bin/env python3
"""
Email-to-Quote Processor for SafariBookings & Overseas Agent Inquiries.
Turns a forwarded email subject + body into a priced PDF quote, WhatsApp/Email reply,
and LERO Muhuri 30% deposit verification URL.
"""
from pathlib import Path
from typing import Dict, Any, Optional
from db import init_db
from parser import parse_inquiry
from quote_engine import build_quote
from output_gen import format_whatsapp_quote, generate_pdf_quote

def process_inbound_email(
    sender_email: str,
    subject: str,
    body_text: str,
    operator_id: str = "arusha_demo",
    operator_name: str = "Arusha Safari Fleet",
    margin_pct: float = 18.0,
    offline_mode: bool = False,
    pdf_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    init_db()
    combined_inquiry = f"{subject.strip()}\n{body_text.strip()}".strip()
    parsed, parser_source = parse_inquiry(combined_inquiry, operator_id, offline_mode=offline_mode)
    quote = build_quote(parsed, operator_id, margin_pct=margin_pct)
    reply_body = format_whatsapp_quote(quote, operator_name=operator_name)

    pdf_path = None
    if pdf_dir is not None:
        pdf_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = str(generate_pdf_quote(quote, pdf_dir / f"{quote['quote_ref']}.pdf", operator_name=operator_name))

    return {
        "reply_to": sender_email.strip(),
        "reply_subject": f"Re: {subject.strip()} [{quote['quote_ref']}]",
        "parser_source": parser_source,
        "quote_ref": quote["quote_ref"],
        "grand_total_usd": quote["breakdown"]["grand_total_usd"],
        "deposit_30pct_usd": quote["breakdown"]["deposit_30pct_usd"],
        "wire_verify_url": quote["wire_verify_url"],
        "warnings": quote["warnings"],
        "reply_body": reply_body,
        "pdf_path": pdf_path,
    }
