"""Generate AshaScribe Round 2 Pitch Deck PDF with 100% selectable, readable text."""

from __future__ import annotations

from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph


SLIDES = [
    {
        "kicker": "SCALER x WISPR FLOW HACKATHON | BUILD FOR BHARAT — HEALTHCARE ACCESS",
        "title": "AshaScribe: Ambient Clinical Voice Copilot & Paperless ABHA Health Registry",
        "bullets": [
            "Replacing 3–4 hours of daily mobile typing for India's 1M+ ASHA & ANM frontline workers with 15-second Hinglish speech.",
            "Eliminating lost physical medical reports for 850M+ rural citizens by linking every spoken checkup to a 14-digit ABHA Unique Health ID.",
            "Built for real village constraints: works offline in 2G dead zones, catches noisy/misheard clinical numbers, and dispatches instant PHC referrals.",
            "Team: Saarth's Team (Sudhanshu Bhagat & Saarth Yawale) | Extension of Round 1 Idea | Live App: https://asha-scribe.vercel.app",
        ],
        "footer_note": "Slide 1 of 10  |  AshaScribe  |  Voice-First Rural Healthcare",
    },
    {
        "kicker": "1. PROBLEM & URGENCY",
        "title": "Rural Healthcare Workers Are Buried in Typing; Patients Lose Paper Reports",
        "bullets": [
            "Data-Entry Burnout: After 8 hours walking door-to-door conducting antenatal checks and vaccinations, ASHAs spend 3–4 unpaid hours nightly tapping complex English dropdowns in Anmol and RCH apps on cheap 5-inch phones.",
            "Physical Constraints: During exams, an ASHA's hands hold crying infants, weighing slings, or BP cuffs inside dimly lit homes—typing on glass screens is physically impossible.",
            "Lost Paper Prescriptions: Rural families frequently tear, wet, or misplace handwritten diagnostic slips, forcing repeat lab tests, blind hospital visits, and missed high-risk pregnancy alerts.",
            "Delayed Emergency Triage: Severe anemia (Hb < 10 g/dL) or gestational hypertension sits unflagged in paper registers for 4–7 days instead of triggering immediate doctor care.",
        ],
        "footer_note": "Slide 2 of 10  |  Problem Definition",
    },
    {
        "kicker": "2. WHO IT IS FOR & ADDRESSABLE MARKET (BHARAT)",
        "title": "Serving 1M+ Frontline Workers, 850M Rural Citizens & 30K+ PHC Doctors",
        "bullets": [
            "Primary Daily Users: ~1,000,000 active ASHA workers and ~220,000+ rural ANMs across 180,000+ Ayushman Arogya Mandirs (Sub-Centres) and 600,000 villages (MoHFW / NHM Data).",
            "High Smartphone Readiness: Unlike unorganized manual labor, ASHAs already carry government-issued Android phones for Poshan Tracker and Anmol—zero new hardware barrier.",
            "End Beneficiaries: ~850 million rural citizens, including ~26 million pregnant women and newborns tracked annually for immunization and maternal safety.",
            "Downstream Clinical Consumers: 30,000+ Primary Health Centre (PHC) and Community Health Centre doctors who receive instant longitudinal history via ABHA ID without paper files.",
        ],
        "footer_note": "Slide 3 of 10  |  Target Users & Market Size",
    },
    {
        "kicker": "3. THE VOICE-FIRST SOLUTION (END-TO-END FLOW)",
        "title": "From One Spoken Sentence to Auto-Filled Anmol Form, ABHA History & Referral",
        "bullets": [
            "Step 1 — Blank Card & Voice Lookup / Enrollment: Starts on a clean Name, Age, Village, Gender card; worker speaks a new patient's details to mint a 14-digit ABHA ID or says 'Sunita Devi ka record kholo, Rampur' (husband-name disambiguation on duplicates).",
            "Step 2 — Ambient Hinglish & Devanagari Dictation: Worker speaks naturally while examining: 'Teesra mahina chal raha hai, BP 120 by 80 normal hai, hemoglobin 9.2 aaya, 30 iron folic goli di, ulti ki shikayat hai.' Supports multi-turn missing-field dictation.",
            "Step 3 — Extraction & NHM Triage: Parses Hindi ordinals ('daswa mahina' -> Month 10), fractions ('saadhe nau' -> 9.5), and phonetic drift ('himogolobin' -> Hb) into strict JSON; flags Hb < 10.0 or BP >= 140/90 as high risk.",
            "Step 4 — Spoken Confirmation & Execution: Speaks back summary in 0.9x Hindi; supports inline voice fixes ('Hb 9.2 nahi 10.2 hai'). On 'Haan bhej do', saves to MongoDB Atlas / SQLite, generates a PHC Referral PDF, and creates a spoken family dosage note.",
        ],
        "footer_note": "Slide 4 of 10  |  Core Voice-First Workflow",
    },
    {
        "kicker": "4. WHY VOICE COMES FIRST (NOT A CHATBOT ADD-ON)",
        "title": "Speaking Replaces 15 Minutes of Tapping English Forms with 15 Seconds of Speech",
        "bullets": [
            "Hands Occupied & Dim Lighting: Holding a baby or pumping a manual BP cuff leaves zero fingers free for touchscreens.",
            "Vernacular Dialect Reality: Rural ASHAs think and speak in Bhojpuri, Awadhi, Bundelkhandi, Marathi, and code-switched Hinglish—typing Devanagari or English clinical spellings is 5–8x slower.",
            "Safety Through Auditory Confirmation: AshaScribe repeats every extracted vital back aloud, allowing eyes-free verification without squinting at tiny text.",
            "Accessible to Illiterate Families: Patients don't have to decipher cursive prescriptions—they receive a clear spoken Hindi voice note explaining medicine dosage and danger signs.",
        ],
        "footer_note": "Slide 5 of 10  |  Why Voice-First Is Essential",
    },
    {
        "kicker": "5. HANDLING REAL-WORLD FAILURES & CLINICAL SAFETY",
        "title": "Engineered for Village Noise, Accents, Typos, Duplicate Names & Dead Zones",
        "bullets": [
            "Crying Babies & Pressure Cookers: Browser WebRTC noise suppression + Voice Activity Detection with a 2.5-second silence patience window prevents mid-sentence cutoffs; low SNR triggers a polite retry prompt.",
            "Physiological Sanity Bounds: Deterministic safety layer rejects misheard extremes (e.g., Hb 19.2 vs 9.2, BP 120/180, month 14) and asks aloud for clarification—never silently saves dangerous numbers.",
            "Low Confidence & Duplicate Safety: Drops below 0.75 ASR confidence trigger mandatory read-back; duplicate names in the same village force husband-name disambiguation.",
            "Zero-Network Village Fallback: Offline 2G/dead-zone mode queues both new villager enrollments and clinical visits safely in browser IndexedDB (v2) with local extraction and auto-syncs to MongoDB Atlas / SQLite when signal returns.",
        ],
        "footer_note": "Slide 6 of 10  |  Safety & Reliability Architecture",
    },
    {
        "kicker": "6. TECHNICAL ARCHITECTURE & PROTOTYPE STACK",
        "title": "Responsive Web/PWA + Dual MongoDB Atlas / Zero-Key SQLite Stack",
        "bullets": [
            "Responsive Web & Installable PWA (Mobile <=768px + Desktop 2-Column Portal): HTML/CSS/JS with manifest.json & service worker, WebRTC noise filtering, Web Speech API (hi-IN), 0.9x Hindi TTS, and IndexedDB v2 offline queue.",
            "Backend API (Python FastAPI + Dual MongoDB Atlas / SQLite + ReportLab): REST endpoints for intent classification, Hinglish/Devanagari lexicon normalization, NHM validation guardrails, ABHA ID minting, and ABDM PDF referral slips.",
            "Hybrid Zero-Key & Cloud Deployment: Boots cleanly via 'docker compose up' with ZERO secret keys (automatic SQLite fallback), and persists live on Vercel (https://asha-scribe.vercel.app) backed by MongoDB Atlas.",
            "Verified Automated Testing: 12-case pytest suite validating Devanagari/Hinglish parsing, incremental dictation, inline edits, physiological bounds, duplicate disambiguation, MongoDB/SQLite parity, and ReportLab PDF slips.",
        ],
        "footer_note": "Slide 7 of 10  |  System Architecture",
    },
    {
        "kicker": "7. THIRD-PARTY DEPENDENCIES, COSTS & MITIGATION RISKS",
        "title": "Transparent Analysis of Models, Voice Providers & Failure Fallbacks",
        "bullets": [
            "Speech-to-Text (Web Speech API / Optional Wispr Flow or Whisper): Cost ~$0.006/min for cloud Whisper; zero cost for browser Web Speech API. Risk: Latency/cost spikes in scale or weak 2G connectivity. Mitigation: Hybrid client-first capture + compressed audio queuing in IndexedDB.",
            "LLM Entity Extraction (Optional Gemini 2.0 Flash / Built-in Dialect Lexicon): Cost ~$0.08 per 1M input tokens (< INR 0.02 per visit). Risk: API outage, rate limits, or hallucinated medical digits. Mitigation: Built-in zero-cost deterministic Python lexicon extractor works 100% offline as instant fallback, wrapped in strict physiological range guardrails.",
            "Text-to-Speech (Browser SpeechSynthesis / Optional Sarvam Bulbul or ElevenLabs): Free native OS voices on Android; optional Bhashini/Sarvam neural TTS (~INR 0.50/min) for hyper-natural Bhojpuri/Marathi. Risk: Voice API downtime. Mitigation: Always-available device TTS fallback.",
            "ABDM / Anmol Portal Integration (API Setu / Sandbox): Risk: Lengthy government certification timelines to write directly to live NHM servers. Mitigation: Phase 1 exports ABDM-compliant FHIR JSON & printable ReportLab PDFs alongside copy-ready Anmol summaries.",
        ],
        "footer_note": "Slide 8 of 10  |  Dependencies, Unit Economics & Risks",
    },
    {
        "kicker": "8. GO-TO-MARKET & LAUNCH PLAN",
        "title": "From a 100-ASHA District Pilot to State-Wide NHM Deployment",
        "bullets": [
            "Phase 1 (Weeks 1–4 — Controlled Field Pilot): Partner with 1–2 Primary Health Centres and local health NGOs across 100 ASHAs in Warangal / Wardha / Sitapur blocks; run parallel voice logging alongside existing registers to validate 95%+ vital extraction accuracy.",
            "Phase 2 (Months 2–4 — District & NGO Scale): Onboard District Medical Officers with a real-time high-risk maternal dashboard and ABHA QR cards; target reducing per-visit logging from 12 min to <45 sec and cutting referral delays from 4–7 days to <5 minutes.",
            "Phase 3 (Months 5–12 — State NHM & ABDM Integration): Apply for ABDM Sandbox certification to push verified voice-captured FHIR records directly into state Anmol/RCH portals, monetizing via B2G state SaaS contracts (~INR 50–100/worker/month) and NGO maternal-health grants.",
            "Bottom-Up Viral Adoption: Workers adopt AshaScribe voluntarily because it gives them back 15+ hours every week—turning unpaid midnight data entry into instant daytime voice summaries.",
        ],
        "footer_note": "Slide 9 of 10  |  Go-To-Market & Launch Roadmap",
    },
    {
        "kicker": "9. MEASURABLE IMPACT & SUMMARY",
        "title": "Every Second Saved in Rural Paperwork Saves Lives During Pregnancy",
        "bullets": [
            "85%+ Reduction in Administrative Burden: Slashes 3–4 hours of nightly mobile typing to under 20 minutes of daytime conversational voice notes.",
            "100% Paperless Continuity via ABHA ID: Villagers never lose lab slips or prescriptions again; PHC doctors access complete maternal vitals instantly.",
            "Faster Life-Saving Triage: Flags moderate/severe anemia (Hb < 10.0) and preeclampsia risk (BP >= 140/90) at the village doorstep within seconds.",
            "Ready for Finale Development (Round 3): Next milestones include integrating Wispr Flow / Bhashini native regional ASR models for Marathi, Bhojpuri & Telugu, WhatsApp Business voice-note dispatch, and ABDM Sandbox connector.",
        ],
        "footer_note": "Slide 10 of 10  |  Thank You — AshaScribe Team",
    },
]


def build_deck(output_path: Path) -> None:
    """Render clean, wide-format presentation PDF where every word is selectable text."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    page_w, page_h = landscape(A4)
    c = canvas.Canvas(str(output_path), pagesize=(page_w, page_h))
    c.setTitle("AshaScribe Pitch Deck — Scaler x Wispr Flow Hackathon")
    c.setAuthor("Saarth's Team (Sudhanshu Bhagat & Saarth Yawale)")

    title_style = ParagraphStyle(
        "SlideTitle",
        fontName="Helvetica-Bold",
        fontSize=21,
        leading=26,
        textColor=colors.HexColor("#0F172A"),
    )
    bullet_style = ParagraphStyle(
        "SlideBullet",
        fontName="Helvetica",
        fontSize=12.5,
        leading=18,
        textColor=colors.HexColor("#1E293B"),
    )

    for idx, slide in enumerate(SLIDES):
        # Top teal header accent
        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.rect(0, page_h - 22 * mm, page_w, 22 * mm, fill=True, stroke=False)
        c.setFillColor(colors.HexColor("#F59E0B"))
        c.rect(0, page_h - 23.5 * mm, page_w, 1.5 * mm, fill=True, stroke=False)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(18 * mm, page_h - 13.5 * mm, slide["kicker"])

        # Title block
        p_title = Paragraph(slide["title"], title_style)
        tw, th = p_title.wrap(page_w - 36 * mm, 35 * mm)
        title_y = page_h - 32 * mm - th
        p_title.drawOn(c, 18 * mm, title_y)

        # Bullets inside clean subtle cards
        cur_y = title_y - 10 * mm
        for b in slide["bullets"]:
            p_b = Paragraph(f"&bull;&nbsp;&nbsp;{b}", bullet_style)
            bw, bh = p_b.wrap(page_w - 44 * mm, 45 * mm)
            card_h = bh + 7 * mm
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.roundRect(18 * mm, cur_y - card_h, page_w - 36 * mm, card_h, 3 * mm, fill=True, stroke=True)
            p_b.drawOn(c, 22 * mm, cur_y - bh - 3.5 * mm)
            cur_y -= card_h + 4.5 * mm

        # Footer
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 9)
        c.drawString(18 * mm, 10 * mm, slide["footer_note"])
        c.showPage()

    c.save()


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "AshaScribe_Pitch_Deck.pdf"
    build_deck(out)
    print(f"Generated: {out} ({out.stat().st_size} bytes)")
