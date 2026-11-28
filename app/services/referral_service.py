"""PHC referral listings and ReportLab ABDM PDF referral slip generator."""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle


def list_referrals(conn: sqlite3.Connection) -> list[dict]:
    """Return all PHC referrals newest-first joined with patient details."""
    rows = conn.execute(
        """
        SELECT r.*, p.name AS patient_name, p.village, p.age, p.husband_name, p.phone
        FROM referrals r
        JOIN patients p ON p.abha_id = r.abha_id
        ORDER BY r.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _format_timestamp(iso_str: str) -> str:
    """Convert ISO timestamp to clean human-readable Indian date/time."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", ""))
        return dt.strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return iso_str


def _format_symptoms(raw_json: str) -> str:
    """Format JSON symptom tags cleanly without brackets or underscores."""
    try:
        items = json.loads(raw_json or "[]")
        if not items:
            return "None reported"
        return ", ".join(s.replace("_", " ").title() for s in items)
    except Exception:
        return raw_json or "None reported"


def _draw_qr_matrix(c: canvas.Canvas, x: float, y: float, size: float, seed_text: str) -> None:
    """Draw a deterministic ABHA verification matrix badge (no external QR library needed)."""
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    cells = 9
    cell_size = size / cells
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.roundRect(x - 2 * mm, y - 2 * mm, size + 4 * mm, size + 4 * mm, 2 * mm, fill=True, stroke=True)

    c.setFillColor(colors.HexColor("#0F172A"))
    for row in range(cells):
        for col in range(cells):
            is_corner = (row < 3 and col < 3) or (row < 3 and col >= cells - 3) or (row >= cells - 3 and col < 3)
            bit_idx = (row * cells + col) % len(digest)
            filled = is_corner or (digest[bit_idx] % 2 == 0)
            if filled:
                c.rect(x + col * cell_size, y + (cells - 1 - row) * cell_size, cell_size - 0.3, cell_size - 0.3, fill=True, stroke=False)


def generate_referral_pdf(conn: sqlite3.Connection, referral_id: int) -> bytes | None:
    """Render a clean, wrapped, hospital-grade ABDM PHC Referral Slip PDF."""
    row = conn.execute(
        """
        SELECT r.*, p.name AS patient_name, p.age, p.gender, p.village, p.husband_name, p.phone,
               v.gestational_month, v.bp_systolic, v.bp_diastolic, v.hemoglobin_gdl,
               v.ifa_tablets, v.tt_injection, v.weight_kg, v.symptoms_json
        FROM referrals r
        JOIN patients p ON p.abha_id = r.abha_id
        JOIN visits v ON v.id = r.visit_id
        WHERE r.id = ?
        """,
        (referral_id,),
    ).fetchone()

    if not row:
        return None

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    margin = 16 * mm
    usable_w = width - 2 * margin
    c.setTitle(f"ABDM Referral #{referral_id} — {row['patient_name']}")

    # Top Header Banner
    c.setFillColor(colors.HexColor("#0F4C5C"))
    c.rect(0, height - 34 * mm, width, 34 * mm, fill=True, stroke=False)
    c.setFillColor(colors.HexColor("#F59E0B"))
    c.rect(0, height - 35.5 * mm, width, 1.5 * mm, fill=True, stroke=False)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(margin, height - 14 * mm, "AshaScribe | ABDM Maternal Referral Slip")
    c.setFont("Helvetica", 9.5)
    c.drawString(
        margin,
        height - 22 * mm,
        f"Referral ID: #AS-{referral_id:04d}   |   Issued: {_format_timestamp(row['created_at'])}",
    )
    c.drawString(margin, height - 28 * mm, f"Destination Facility: {row['phc_name']}")

    # Urgency Pill on right side of top area
    is_urgent = row["urgency"] == "URGENT"
    pill_color = colors.HexColor("#B91C1C") if is_urgent else colors.HexColor("#D97706")
    c.setFillColor(pill_color)
    c.roundRect(width - margin - 48 * mm, height - 25 * mm, 48 * mm, 9 * mm, 2 * mm, fill=True, stroke=False)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(width - margin - 24 * mm, height - 22 * mm, f"PRIORITY: {row['urgency']}")

    # Patient Identity Section + QR Verification Badge
    y_top = height - 44 * mm
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.roundRect(margin, y_top - 34 * mm, usable_w, 34 * mm, 3 * mm, fill=True, stroke=True)

    c.setFillColor(colors.HexColor("#0F4C5C"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin + 5 * mm, y_top - 7 * mm, "PATIENT DIGITAL IDENTITY (ABHA CLOUD RECORD)")

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin + 5 * mm, y_top - 14.5 * mm, f"ABHA Unique Health ID:  {row['abha_id']}")
    c.setFont("Helvetica", 10)
    gender_val = row["gender"] if "gender" in row.keys() and row["gender"] else "Female"
    c.drawString(
        margin + 5 * mm,
        y_top - 21.5 * mm,
        f"Patient: {row['patient_name']} ({row['age']} yrs, {gender_val})   |   W/o: {row['husband_name'] or 'N/A'}",
    )
    c.drawString(
        margin + 5 * mm,
        y_top - 28 * mm,
        f"Village: {row['village']}   |   Family Phone: {row['phone']}",
    )

    _draw_qr_matrix(c, width - margin - 26 * mm, y_top - 28 * mm, 20 * mm, f"{row['abha_id']}:{referral_id}")

    # Clinical Vitals Table (4 color-coded KPI cells)
    y_vitals = y_top - 43 * mm
    c.setFillColor(colors.HexColor("#0F4C5C"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, y_vitals, "VOICE-CAPTURED ANTENATAL VITALS (ANMOL / RCH)")

    bp_text = f"{row['bp_systolic']}/{row['bp_diastolic']} mmHg" if row["bp_systolic"] else "Not recorded"
    hb_text = f"{row['hemoglobin_gdl']} g/dL" if row["hemoglobin_gdl"] is not None else "Not recorded"
    mo_text = f"Month {row['gestational_month']}" if row["gestational_month"] else "-"
    ifa_text = f"{row['ifa_tablets'] or 0} Tablets"
    tt_text = "Given" if row["tt_injection"] else "Not given"

    vitals_data = [
        ["Gestational Stage", "Blood Pressure", "Hemoglobin (Hb)", "IFA & TT Dose"],
        [mo_text, bp_text, hb_text, f"{ifa_text} | TT: {tt_text}"],
    ]
    tbl = Table(vitals_data, colWidths=[usable_w * 0.22, usable_w * 0.25, usable_w * 0.25, usable_w * 0.28])
    tbl_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9.5),
        ("BACKGROUND", (0, 1), (-1, 1), colors.white),
        ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#0F172A")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 11),
        ("GRID", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]
    if (row["bp_systolic"] or 0) >= 140 or (row["bp_diastolic"] or 0) >= 90:
        tbl_style.append(("BACKGROUND", (1, 1), (1, 1), colors.HexColor("#FEE2E2")))
        tbl_style.append(("TEXTCOLOR", (1, 1), (1, 1), colors.HexColor("#991B1B")))
    if row["hemoglobin_gdl"] is not None and row["hemoglobin_gdl"] < 10.0:
        tbl_style.append(("BACKGROUND", (2, 1), (2, 1), colors.HexColor("#FEE2E2")))
        tbl_style.append(("TEXTCOLOR", (2, 1), (2, 1), colors.HexColor("#991B1B")))

    tbl.setStyle(TableStyle(tbl_style))
    tw, th = tbl.wrapOn(c, usable_w, 50 * mm)
    tbl_y = y_vitals - 4 * mm - th
    tbl.drawOn(c, margin, tbl_y)

    # Reported Symptoms Box (Wrapped cleanly via Paragraph)
    sym_style = ParagraphStyle("Sym", fontName="Helvetica", fontSize=10, leading=14, textColor=colors.HexColor("#1E293B"))
    sym_para = Paragraph(f"<b>Reported Symptoms:</b>  {_format_symptoms(row['symptoms_json'])}", sym_style)
    sw, sh = sym_para.wrap(usable_w - 10 * mm, 30 * mm)
    sym_y = tbl_y - 6 * mm - (sh + 8 * mm)
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.roundRect(margin, sym_y, usable_w, sh + 8 * mm, 2.5 * mm, fill=True, stroke=True)
    sym_para.drawOn(c, margin + 5 * mm, sym_y + 4 * mm)

    # Clinical Risk Trigger & SMS Alert Box (Wrapped cleanly with ZERO overflow!)
    alert_style = ParagraphStyle("Alert", fontName="Helvetica", fontSize=10, leading=14.5, textColor=colors.HexColor("#7F1D1D"))
    alert_html = (
        f"<b>Clinical Risk Trigger:</b><br/>{row['reason']}<br/><br/>"
        f"<b>Dispatched PHC SMS Alert:</b><br/>{row['sms_payload']}"
    )
    alert_para = Paragraph(alert_html, alert_style)
    aw, ah = alert_para.wrap(usable_w - 12 * mm, 70 * mm)
    box_h = ah + 10 * mm
    alert_y = sym_y - 8 * mm - box_h

    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#EF4444"))
    c.roundRect(margin, alert_y, usable_w, box_h, 3 * mm, fill=True, stroke=True)
    alert_para.drawOn(c, margin + 6 * mm, alert_y + 5 * mm)

    # PHC Doctor Action Checklist
    checklist_style = ParagraphStyle("Chk", fontName="Helvetica", fontSize=9.5, leading=14, textColor=colors.HexColor("#334155"))
    checklist_html = (
        "<b>PHC Receiving Officer Recommended Actions (NHM Guidelines):</b><br/>"
        "&bull; Verify longitudinal ABHA record at PHC terminal using ID above (no paper history required).<br/>"
        "&bull; Assess for preeclampsia / severe anemia; initiate IV Iron Sucrose or antihypertensive protocol as indicated.<br/>"
        "&bull; Confirm follow-up date back to village ASHA worker via SMS / RCH portal sync."
    )
    chk_para = Paragraph(checklist_html, checklist_style)
    cw, ch = chk_para.wrap(usable_w - 10 * mm, 50 * mm)
    chk_y = alert_y - 8 * mm - (ch + 8 * mm)
    c.setFillColor(colors.HexColor("#F0FDF4"))
    c.setStrokeColor(colors.HexColor("#86EFAC"))
    c.roundRect(margin, chk_y, usable_w, ch + 8 * mm, 2.5 * mm, fill=True, stroke=True)
    chk_para.drawOn(c, margin + 5 * mm, chk_y + 4 * mm)

    # Signature & Footer
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.line(margin, 28 * mm, margin + 60 * mm, 28 * mm)
    c.line(width - margin - 60 * mm, 28 * mm, width - margin, 28 * mm)
    c.setFillColor(colors.HexColor("#475569"))
    c.setFont("Helvetica", 8.5)
    c.drawString(margin, 23 * mm, "ASHA / ANM Field Signature (Voice Verified)")
    c.drawString(width - margin - 60 * mm, 23 * mm, "PHC Medical Officer Signature & Stamp")

    c.setFillColor(colors.HexColor("#64748B"))
    c.setFont("Helvetica-Oblique", 8.5)
    c.drawString(margin, 12 * mm, "Auto-generated by AshaScribe Clinical Voice Copilot • Aligned with NHM & Ayushman Bharat Digital Mission (ABDM).")
    c.showPage()
    c.save()
    return buf.getvalue()
