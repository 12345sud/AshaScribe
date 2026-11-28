"""ABHA patient lookup, duplicate disambiguation, registration, and visit storage."""

from __future__ import annotations

import random
from datetime import datetime, timezone

from app.database import DataStore
from app.models import (
    CommitVisitRequest,
    PatientCreateRequest,
    PatientSummary,
    VisitRecord,
)
from app.nlp.validator import validate_clinical_extraction


def _doc_to_summary(row: dict, latest: dict | None) -> PatientSummary:
    """Attach most recent visit summary and risk state to a patient record."""
    summary_text = "No visits recorded yet"
    high_risk = False
    if latest:
        date_short = str(latest["visit_date"])[:10]
        parts = [f"Last visit {date_short}"]
        if latest.get("gestational_month"):
            parts.append(f"Mo {latest['gestational_month']}")
        if latest.get("bp_systolic") and latest.get("bp_diastolic"):
            parts.append(f"BP {latest['bp_systolic']}/{latest['bp_diastolic']}")
        if latest.get("hemoglobin_gdl") is not None:
            parts.append(f"Hb {latest['hemoglobin_gdl']}")
        summary_text = " | ".join(parts)
        high_risk = bool(latest.get("high_risk_flag"))

    return PatientSummary(
        abha_id=row["abha_id"],
        name=row["name"],
        age=row["age"],
        gender=row.get("gender") or "Female",
        village=row["village"],
        husband_name=row.get("husband_name", ""),
        phone=row.get("phone", ""),
        last_visit_summary=summary_text,
        high_risk=high_risk,
    )


def list_all_patients(store: DataStore) -> list[PatientSummary]:
    """Return all registered patients ordered by latest activity."""
    rows = store.list_patient_docs()
    latest_map = store.get_latest_visits_by_abha()
    return [_doc_to_summary(r, latest_map.get(r["abha_id"])) for r in rows]


def get_patient_by_abha(store: DataStore, abha_id: str) -> PatientSummary | None:
    """Fetch a single patient by full or partial ABHA ID."""
    row = store.get_patient_doc(abha_id)
    if not row:
        return None
    latest = store.get_latest_visit_doc(row["abha_id"])
    return _doc_to_summary(row, latest)


def search_patients_voice(
    store: DataStore,
    abha_id: str | None = None,
    name: str | None = None,
    village: str | None = None,
    husband_name: str | None = None,
) -> list[PatientSummary]:
    """Resolve spoken patient lookup parameters; returns multiple candidates on ambiguity."""
    rows = store.search_patient_docs(
        abha_id=abha_id,
        name=name,
        village=village,
        husband_name=husband_name,
    )
    if not rows:
        return []
    latest_map = store.get_latest_visits_by_abha()
    return [_doc_to_summary(r, latest_map.get(r["abha_id"])) for r in rows]


def generate_abha_id(store: DataStore) -> str:
    """Generate a unique 14-digit ABHA-formatted health identifier (91-XXXX-XXXX-XXXX)."""
    while True:
        g1 = random.randint(1000, 9999)
        g2 = random.randint(1000, 9999)
        g3 = random.randint(1000, 9999)
        candidate = f"91-{g1}-{g2}-{g3}"
        if not store.abha_exists(candidate):
            return candidate


def create_patient(store: DataStore, req: PatientCreateRequest) -> PatientSummary:
    """Register a new villager in the cloud ABHA registry."""
    abha_id = generate_abha_id(store)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    doc = store.insert_patient_doc(
        {
            "abha_id": abha_id,
            "name": req.name.strip(),
            "age": req.age,
            "gender": req.gender.strip() or "Female",
            "village": req.village.strip(),
            "husband_name": req.husband_name.strip(),
            "phone": req.phone.strip(),
            "created_at": now_iso,
        }
    )
    return _doc_to_summary(doc, None)


def get_patient_visits(store: DataStore, abha_id: str) -> list[VisitRecord]:
    """Return full longitudinal visit history for a patient without paper files."""
    rows = store.list_visit_docs(abha_id)
    return [
        VisitRecord(
            id=int(r["id"]),
            abha_id=r["abha_id"],
            visit_date=r["visit_date"],
            gestational_month=r.get("gestational_month"),
            bp_systolic=r.get("bp_systolic"),
            bp_diastolic=r.get("bp_diastolic"),
            hemoglobin_gdl=r.get("hemoglobin_gdl"),
            ifa_tablets=r.get("ifa_tablets"),
            tt_injection=bool(r.get("tt_injection")),
            weight_kg=r.get("weight_kg"),
            symptoms=list(r.get("symptoms", [])),
            high_risk_flag=bool(r.get("high_risk_flag")),
            risk_reasons=list(r.get("risk_reasons", [])),
            referral_sent=bool(r.get("referral_sent")),
            family_voice_script=r.get("family_voice_script"),
            raw_transcript=r.get("raw_transcript"),
            synced_from_offline=bool(r.get("synced_from_offline")),
        )
        for r in rows
    ]


def build_family_voice_script(patient_name: str, extraction_dict: dict, high_risk_reasons: list[str]) -> str:
    """Compose a simple spoken Hindi dosage & care voice note for the patient's family."""
    parts = [f"Namaste {patient_name} ji ke parivar, aaj ki swasthya jaanch ABHA ID par save ho gayi hai."]
    if extraction_dict.get("bp_systolic") and extraction_dict.get("bp_diastolic"):
        parts.append(f"Blood pressure {extraction_dict['bp_systolic']} by {extraction_dict['bp_diastolic']} aaya hai.")
    if extraction_dict.get("hemoglobin_gdl") is not None:
        parts.append(f"Hemoglobin {extraction_dict['hemoglobin_gdl']} hai.")
    if extraction_dict.get("ifa_tablets"):
        dose_text = "do" if (extraction_dict.get("hemoglobin_gdl") or 11.0) < 10.0 else "ek"
        parts.append(f"Roz khana khane ke baad {dose_text} laal iron goli nimbu paani ke saath leni hai.")
    if high_risk_reasons:
        parts.append("Khaas dhyan: doctor ki jaanch ke liye najdeeki PHC kendra jaldi jaayein.")
    return " ".join(parts)


def commit_visit(store: DataStore, req: CommitVisitRequest) -> dict:
    """Persist verified visit to active ABHA database and optionally trigger PHC referral."""
    patient = get_patient_by_abha(store, req.abha_id)
    if not patient:
        raise ValueError(f"Patient ABHA ID {req.abha_id} not found")

    issues, risk_reasons = validate_clinical_extraction(req.extraction, asr_confidence=0.99)
    blocking = [i for i in issues if i.severity == "error"]
    if blocking:
        raise ValueError(blocking[0].message)

    is_high_risk = len(risk_reasons) > 0
    visit_ts = req.offline_recorded_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    voice_script = (
        build_family_voice_script(patient.name, req.extraction.model_dump(), risk_reasons)
        if req.send_family_voice_note
        else None
    )

    visit_id = store.insert_visit_doc(
        {
            "abha_id": patient.abha_id,
            "visit_date": visit_ts,
            "gestational_month": req.extraction.gestational_month,
            "bp_systolic": req.extraction.bp_systolic,
            "bp_diastolic": req.extraction.bp_diastolic,
            "hemoglobin_gdl": req.extraction.hemoglobin_gdl,
            "ifa_tablets": req.extraction.ifa_tablets,
            "tt_injection": bool(req.extraction.tt_injection),
            "weight_kg": req.extraction.weight_kg,
            "symptoms": list(req.extraction.symptoms),
            "high_risk_flag": is_high_risk,
            "risk_reasons": list(risk_reasons),
            "referral_sent": bool(req.trigger_referral),
            "family_voice_script": voice_script,
            "raw_transcript": req.raw_transcript or req.extraction.notes,
            "synced_from_offline": bool(req.synced_from_offline),
        }
    )

    referral_id = None
    sms_payload = None
    if req.trigger_referral:
        urgency = "URGENT" if any("CRITICAL" in r or "Hypertension" in r for r in risk_reasons) else "HIGH"
        reason_str = "; ".join(risk_reasons) if risk_reasons else "ASHA Requested Clinical Review"
        sms_payload = (
            f"ABHA {patient.abha_id} | {patient.name} (W/o {patient.husband_name or 'N/A'}), {patient.village} | "
            f"Mo {req.extraction.gestational_month or '-'} | "
            f"BP {req.extraction.bp_systolic or '-'}/{req.extraction.bp_diastolic or '-'}, "
            f"Hb {req.extraction.hemoglobin_gdl or '-'} g/dL | Alert: {reason_str}"
        )
        referral_id = store.insert_referral_doc(
            {
                "visit_id": visit_id,
                "abha_id": patient.abha_id,
                "phc_name": f"PHC {patient.village} Maternal Unit",
                "urgency": urgency,
                "reason": reason_str,
                "sms_payload": sms_payload,
                "created_at": visit_ts,
            }
        )

    return {
        "visit_id": visit_id,
        "abha_id": patient.abha_id,
        "high_risk_flag": is_high_risk,
        "risk_reasons": risk_reasons,
        "referral_id": referral_id,
        "sms_payload": sms_payload,
        "family_voice_script": voice_script,
    }
