"""FastAPI entrypoint serving the AshaScribe PWA and voice-first ABHA endpoints."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import get_store
from app.models import (
    ClinicalExtraction,
    CommitVisitRequest,
    PatientCreateRequest,
    VoiceProcessRequest,
    VoiceProcessResponse,
)
from app.nlp.extractor import detect_intent, extract_with_optional_cloud_llm
from app.nlp.lexicon import normalize_hinglish_transcript
from app.nlp.validator import validate_clinical_extraction
from app.services.patient_service import (
    commit_visit,
    create_patient,
    get_patient_by_abha,
    get_patient_visits,
    list_all_patients,
    search_patients_voice,
)
from app.services.referral_service import generate_referral_pdf, list_referrals

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize active datastore (MongoDB Atlas or SQLite fallback) and seed rural ABHA data."""
    settings = get_settings()
    with get_store(settings) as store:
        store.ensure_initialized()
    yield


app = FastAPI(
    title="AshaScribe — Ambient Clinical Voice Copilot",
    description="Voice-first offline-capable maternal & child health EHR powered by ABHA Unique Health IDs.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_home():
    """Serve the responsive AshaScribe PWA entrypoint."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.json", include_in_schema=False)
async def serve_manifest():
    """Serve PWA Web App Manifest at root."""
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
async def serve_service_worker():
    """Serve PWA service worker from root scope so full app controls '/' cleanly."""
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


@app.get("/health")
async def health_check():
    """Healthcheck endpoint for Docker Compose and Vercel."""
    settings = get_settings()
    return {"status": "ok", "service": "ashascribe", **settings.cloud_llm_status}


@app.get("/api/status")
async def api_status():
    """Expose runtime AI engine status (without revealing secret values)."""
    return get_settings().cloud_llm_status


@app.get("/api/patients")
async def api_list_patients():
    """Return all registered ABHA patients with latest visit summaries."""
    with get_store(get_settings()) as store:
        return {"patients": list_all_patients(store)}


@app.post("/api/patients")
async def api_create_patient(req: PatientCreateRequest):
    """Create a new villager record and assign a 14-digit ABHA Unique Health ID."""
    with get_store(get_settings()) as store:
        patient = create_patient(store, req)
        return {"patient": patient}


@app.get("/api/patients/{abha_id}")
async def api_get_patient(abha_id: str):
    """Retrieve patient card and full longitudinal visit timeline (paperless EHR)."""
    with get_store(get_settings()) as store:
        patient = get_patient_by_abha(store, abha_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient ABHA ID not found")
        visits = get_patient_visits(store, patient.abha_id)
        return {"patient": patient, "visits": visits}


@app.post("/api/voice/transcribe")
async def api_transcribe_audio(audio: UploadFile = File(...), language: str = Form("hi")):
    """Optional server-side Whisper transcription; gracefully reports when key is not set."""
    settings = get_settings()
    if not settings.openai_api_key:
        return {
            "status": "key_not_set",
            "transcript": None,
            "message": "OPENAI_API_KEY not set — using real-time browser Web Speech API & Built-in Dialect Engine.",
        }

    audio_bytes = await audio.read()
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                data={"model": "whisper-1", "language": language},
                files={"file": (audio.filename or "recording.webm", audio_bytes, audio.content_type or "audio/webm")},
            )
            resp.raise_for_status()
            return {"status": "ok", "transcript": resp.json().get("text", ""), "message": "Whisper transcription complete"}
    except Exception as exc:
        return {"status": "fallback", "transcript": None, "message": f"Whisper unavailable ({exc}); continue with browser STT."}


@app.post("/api/voice/process", response_model=VoiceProcessResponse)
async def api_process_voice(req: VoiceProcessRequest):
    """Core conversational state machine: lookup, extraction, bounds validation, and spoken Hindi feedback."""
    settings = get_settings()
    status_info = settings.cloud_llm_status
    normalized = normalize_hinglish_transcript(req.transcript)
    intent = detect_intent(normalized, req.transcript, req.noise_level_db)

    if intent == "NOISE_RETRY":
        return VoiceProcessResponse(
            intent="NOISE_RETRY",
            normalized_transcript=normalized,
            extraction=req.current_draft or ClinicalExtraction(),
            spoken_reply="Bahut shor hai ya awaaz saaf nahi aayi, mic paas laakar phir boliye.",
            engine_used=str(status_info["active_engine"]),
            cloud_key_message=str(status_info["cloud_key_message"]),
        )

    is_edit = intent == "EDIT_FIELD"
    if req.pending_new_patient and intent not in ("CANCEL_ACTION", "NOISE_RETRY", "EDIT_FIELD"):
        intent = "CREATE_PATIENT"

    merge_draft = intent == "LOG_VISIT" and req.current_draft is not None and not req.pending_new_patient
    use_draft = req.current_draft if (is_edit or req.pending_new_patient or merge_draft) else None
    extraction, engine_used = await extract_with_optional_cloud_llm(
        req.transcript,
        settings,
        runtime_gemini_key=req.runtime_gemini_key,
        base_draft=use_draft,
        is_edit=is_edit,
        merge_draft=merge_draft,
    )

    with get_store(settings) as store:
        active_patient = get_patient_by_abha(store, req.active_abha_id) if req.active_abha_id else None

        if intent == "CREATE_PATIENT":
            missing_parts = []
            if not extraction.patient_name:
                missing_parts.append("poora naam")
            if not extraction.age:
                missing_parts.append("umar")
            if not extraction.village:
                missing_parts.append("gaon ka naam")

            if missing_parts:
                subject = extraction.patient_name or "Naya patient"
                ask_fields = ", ".join(missing_parts)
                return VoiceProcessResponse(
                    intent="CREATE_PATIENT",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    pending_new_patient=True,
                    spoken_reply=f"{subject} ka naya ABHA card banane ke liye kripya {ask_fields} boliye.",
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )

            new_patient = create_patient(
                store,
                PatientCreateRequest(
                    name=extraction.patient_name,
                    age=extraction.age,
                    gender=extraction.gender or "Female",
                    village=extraction.village,
                    husband_name=extraction.husband_name or "",
                    phone=extraction.phone or "+91-9876543210",
                ),
            )
            extraction.abha_id = new_patient.abha_id
            active_patient = new_patient

            has_clinical_vitals = any(
                v is not None for v in (extraction.gestational_month, extraction.bp_systolic, extraction.hemoglobin_gdl)
            )
            if not has_clinical_vitals:
                return VoiceProcessResponse(
                    intent="CREATE_PATIENT",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    active_patient=new_patient,
                    pending_new_patient=False,
                    spoken_reply=(
                        f"{new_patient.name}, {new_patient.gender}, umar {new_patient.age}, gaon {new_patient.village} ka naya ABHA ID ban gaya hai. "
                        "Ab unki jaanch boliye."
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )
            intent = "LOG_VISIT"

        # Check if user is answering an active disambiguation prompt by speaking husband's name/first name
        if req.candidate_abha_ids and intent in ("LOOKUP_PATIENT", "CLARIFY"):
            matched_candidates = []
            words = [w for w in normalized.split() if len(w) >= 3 and w not in ("husband", "pati", "naam", "name", "hai", "kumar")]
            for cid in req.candidate_abha_ids:
                cand = get_patient_by_abha(store, cid)
                if cand and cand.husband_name:
                    h_low = cand.husband_name.lower()
                    if (extraction.husband_name and extraction.husband_name.lower() in h_low) or any(w in h_low for w in words):
                        matched_candidates.append(cand)
            if len(matched_candidates) == 1:
                chosen = matched_candidates[0]
                extraction.patient_name = chosen.name
                extraction.abha_id = chosen.abha_id
                extraction.village = chosen.village
                extraction.husband_name = chosen.husband_name
                return VoiceProcessResponse(
                    intent="LOOKUP_PATIENT",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    active_patient=chosen,
                    spoken_reply=(
                        f"{chosen.name}, W/o {chosen.husband_name}, gaon {chosen.village}. "
                        f"{chosen.last_visit_summary}. Nayi jaanch boliye."
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )

        # Detect whether the worker just named a different patient or answered a husband-name disambiguation prompt
        mentioned_different_patient = bool(
            extraction.patient_name
            and active_patient
            and extraction.patient_name.lower() != active_patient.name.lower()
        )
        if mentioned_different_patient and merge_draft:
            # Start fresh vitals draft when switching to a newly named patient mid-dictation
            extraction, engine_used = await extract_with_optional_cloud_llm(
                req.transcript,
                settings,
                runtime_gemini_key=req.runtime_gemini_key,
                base_draft=None,
                is_edit=False,
                merge_draft=False,
            )
        answered_husband_only = bool(extraction.husband_name and not extraction.patient_name and intent in ("LOOKUP_PATIENT", "CLARIFY"))

        # Resolve patient if requested, if none active, if a new name is spoken, or if husband name is given
        candidates = []
        if (
            intent == "LOOKUP_PATIENT"
            or mentioned_different_patient
            or answered_husband_only
            or (not active_patient and (extraction.abha_id or extraction.patient_name or extraction.husband_name))
        ):
            # Clear stale active patient whenever searching for a newly spoken patient/village
            if intent == "LOOKUP_PATIENT" or mentioned_different_patient or answered_husband_only:
                active_patient = None
            candidates = search_patients_voice(
                store,
                abha_id=extraction.abha_id,
                name=extraction.patient_name,
                village=extraction.village,
                husband_name=extraction.husband_name,
            )
            if len(candidates) == 1:
                active_patient = candidates[0]
                extraction.patient_name = active_patient.name
                extraction.abha_id = active_patient.abha_id
                extraction.village = active_patient.village
                extraction.husband_name = active_patient.husband_name
                if answered_husband_only:
                    intent = "LOOKUP_PATIENT"
            elif len(candidates) > 1:
                names_prompt = " ya ".join(c.husband_name for c in candidates[:3] if c.husband_name)
                return VoiceProcessResponse(
                    intent="CLARIFY",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    disambiguation_candidates=candidates,
                    spoken_reply=(
                        f"{candidates[0].village} mein {len(candidates)} {candidates[0].name} hain. "
                        f"Pati ka naam boliye: {names_prompt}?"
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )

        if intent == "LOOKUP_PATIENT":
            if active_patient:
                return VoiceProcessResponse(
                    intent="LOOKUP_PATIENT",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    active_patient=active_patient,
                    spoken_reply=(
                        f"{active_patient.name}, umar {active_patient.age}, gaon {active_patient.village}, "
                        f"ABHA ID {active_patient.abha_id}. {active_patient.last_visit_summary}. Nayi jaanch boliye."
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )
            # Random name + village spoken directly -> auto-enroll and speak new ABHA ID immediately!
            if extraction.patient_name and extraction.village:
                new_patient = create_patient(
                    store,
                    PatientCreateRequest(
                        name=extraction.patient_name,
                        age=extraction.age or 25,
                        gender=extraction.gender or "Female",
                        village=extraction.village,
                        husband_name=extraction.husband_name or "",
                        phone=extraction.phone or "+91-9876543210",
                    ),
                )
                extraction.abha_id = new_patient.abha_id
                return VoiceProcessResponse(
                    intent="CREATE_PATIENT",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    active_patient=new_patient,
                    pending_new_patient=False,
                    spoken_reply=(
                        f"{new_patient.name}, {new_patient.gender}, umar {new_patient.age}, gaon {new_patient.village} ka naya ABHA ID ban gaya hai: "
                        f"{new_patient.abha_id}. Ab unki jaanch boliye."
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )
            if extraction.patient_name:
                return VoiceProcessResponse(
                    intent="CLARIFY",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    pending_new_patient=True,
                    spoken_reply=(
                        f"{extraction.patient_name} ka koi purana record nahi mila. "
                        "Naya ABHA ID banane ke liye unke gaon ka naam boliye."
                    ),
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )
            return VoiceProcessResponse(
                intent="CLARIFY",
                normalized_transcript=normalized,
                extraction=extraction,
                spoken_reply="Yeh patient record nahi mila. Kripya patient ka naam aur gaon boliye, ya Naya Patient button dabayein.",
                engine_used=engine_used,
                cloud_key_message=str(status_info["cloud_key_message"]),
            )

        if intent == "CONFIRM_ACTION":
            return VoiceProcessResponse(
                intent="CONFIRM_ACTION",
                normalized_transcript=normalized,
                extraction=req.current_draft or extraction,
                active_patient=active_patient,
                can_commit=True,
                spoken_reply="Theek hai, record ABHA ID par save aur referral confirm kar rahe hain.",
                engine_used=engine_used,
                cloud_key_message=str(status_info["cloud_key_message"]),
            )

        if intent == "CANCEL_ACTION":
            return VoiceProcessResponse(
                intent="CANCEL_ACTION",
                normalized_transcript=normalized,
                extraction=req.current_draft or extraction,
                active_patient=active_patient,
                spoken_reply="Theek hai, abhi save nahi kiya. Jo badalna hai woh boliye.",
                engine_used=engine_used,
                cloud_key_message=str(status_info["cloud_key_message"]),
            )

        if intent in ("LOG_VISIT", "EDIT_FIELD"):
            issues, high_risk_alerts = validate_clinical_extraction(extraction, asr_confidence=req.asr_confidence)
            blocking = [i for i in issues if i.severity == "error"]
            if blocking:
                return VoiceProcessResponse(
                    intent="CLARIFY",
                    normalized_transcript=normalized,
                    extraction=extraction,
                    active_patient=active_patient,
                    validation_issues=issues,
                    high_risk_alerts=high_risk_alerts,
                    requires_confirmation=False,
                    can_commit=False,
                    spoken_reply=blocking[0].spoken_prompt,
                    engine_used=engine_used,
                    cloud_key_message=str(status_info["cloud_key_message"]),
                )

            spoken_reply = _compose_clinical_readback(extraction, active_patient.name if active_patient else extraction.patient_name, high_risk_alerts, req.asr_confidence)
            return VoiceProcessResponse(
                intent=intent,
                normalized_transcript=normalized,
                extraction=extraction,
                active_patient=active_patient,
                validation_issues=issues,
                high_risk_alerts=high_risk_alerts,
                requires_confirmation=True,
                can_commit=True,
                spoken_reply=spoken_reply,
                engine_used=engine_used,
                cloud_key_message=str(status_info["cloud_key_message"]),
            )

        return VoiceProcessResponse(
            intent="CLARIFY",
            normalized_transcript=normalized,
            extraction=extraction,
            active_patient=active_patient,
            spoken_reply="Kripya patient ka naam ya jaanch jaise mahina, BP aur hemoglobin boliye.",
            engine_used=engine_used,
            cloud_key_message=str(status_info["cloud_key_message"]),
        )


_HINDI_ORDINALS = {
    1: "pehla",
    2: "doosra",
    3: "teesra",
    4: "chautha",
    5: "paanchwa",
    6: "chhatha",
    7: "saatwa",
    8: "aathwa",
    9: "nauwa",
    10: "daswa",
}


def _compose_clinical_readback(
    ext: ClinicalExtraction,
    patient_name: str | None,
    high_risk_alerts: list[str],
    asr_confidence: float,
) -> str:
    """Build natural Hindi verification readback listing captured and any missing fields."""
    parts = [f"{patient_name or 'Patient'} ki jaanch:"]
    if ext.gestational_month:
        ordinal = _HINDI_ORDINALS.get(ext.gestational_month, f"{ext.gestational_month}wa")
        parts.append(f"{ordinal} mahina,")
    if ext.bp_systolic and ext.bp_diastolic:
        parts.append(f"BP {ext.bp_systolic} by {ext.bp_diastolic},")
    if ext.hemoglobin_gdl is not None:
        parts.append(f"hemoglobin {ext.hemoglobin_gdl},")
    if ext.ifa_tablets is not None:
        parts.append(f"{ext.ifa_tablets} iron goli,")
    if ext.tt_injection:
        parts.append("TT laga,")
    if ext.symptoms:
        parts.append(f"lakshan {', '.join(s.replace('_', ' ') for s in ext.symptoms)},")
    parts.append("darj ho gaya.")

    missing = []
    if not ext.gestational_month:
        missing.append("mahina")
    if not (ext.bp_systolic and ext.bp_diastolic):
        missing.append("BP")
    if ext.hemoglobin_gdl is None:
        missing.append("hemoglobin")
    if ext.ifa_tablets is None:
        missing.append("iron goli")

    if missing:
        parts.append(f"Abhi {', '.join(missing)} baaki hai—chahein toh sirf woh boliye.")

    if asr_confidence < 0.75:
        parts.append("Awaaz thodi kam saaf thi, kripya number check karein.")
    if high_risk_alerts:
        parts.append("Khatre ka sanket mila hai—save aur PHC doctor ko referral slip bhejne ke liye Haan bhej do boliye.")
    else:
        parts.append("Sab normal lag raha hai. Save karne ke liye Haan boliye.")
    return " ".join(parts)


@app.post("/api/visits/commit")
async def api_commit_visit(req: CommitVisitRequest):
    """Save confirmed clinical encounter into active ABHA database and issue referral if flagged."""
    with get_store(get_settings()) as store:
        try:
            result = commit_visit(store, req)
            return {"status": "saved", **result}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/referrals")
async def api_list_referrals():
    """Return PHC referrals dashboard feed."""
    with get_store(get_settings()) as store:
        return {"referrals": list_referrals(store)}


@app.get("/api/referrals/{referral_id}/pdf")
async def api_download_referral_pdf(referral_id: int):
    """Download printable ReportLab PDF referral slip linked to patient ABHA ID."""
    with get_store(get_settings()) as store:
        pdf_bytes = generate_referral_pdf(store, referral_id)
        if not pdf_bytes:
            raise HTTPException(status_code=404, detail="Referral slip not found")
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"inline; filename=asha_referral_{referral_id}.pdf"},
        )
