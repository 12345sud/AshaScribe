"""ABHA patient lookup, duplicate disambiguation, registration, and visit storage."""

from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime, timezone

from app.models import (
    CommitVisitRequest,
    PatientCreateRequest,
    PatientSummary,
    VisitRecord,
)
from app.nlp.validator import validate_clinical_extraction


def _row_to_summary(conn: sqlite3.Connection, row: sqlite3.Row) -> PatientSummary:
    """Attach most recent visit summary and risk state to a patient record."""
    latest = conn.execute(
        "SELECT visit_date, gestational_month, bp_systolic, bp_diastolic, hemoglobin_gdl, high_risk_flag "
        "FROM visits WHERE abha_id = ? ORDER BY visit_date DESC, id DESC LIMIT 1",
        (row["abha_id"],),
    ).fetchone()

    summary_text = "No visits recorded yet"
    high_risk = False
    if latest:
        date_short = latest["visit_date"][:10]
        parts = [f"Last visit {date_short}"]
        if latest["gestational_month"]:
            parts.append(f"Mo {latest['gestational_month']}")
        if latest["bp_systolic"] and latest["bp_diastolic"]:
            parts.append(f"BP {latest['bp_systolic']}/{latest['bp_diastolic']}")
        if latest["hemoglobin_gdl"] is not None:
            parts.append(f"Hb {latest['hemoglobin_gdl']}")
        summary_text = " | ".join(parts)
        high_risk = bool(latest["high_risk_flag"])

    return PatientSummary(
        abha_id=row["abha_id"],
        name=row["name"],
        age=row["age"],
        gender=row["gender"] if "gender" in row.keys() and row["gender"] else "Female",
        village=row["village"],
        husband_name=row["husband_name"],
        phone=row["phone"],
        last_visit_summary=summary_text,
        high_risk=high_risk,
    )


def list_all_patients(conn: sqlite3.Connection) -> list[PatientSummary]:
    """Return all registered patients ordered by latest activity."""
    rows = conn.execute("SELECT * FROM patients ORDER BY name ASC, village ASC").fetchall()
    return [_row_to_summary(conn, r) for r in rows]


def get_patient_by_abha(conn: sqlite3.Connection, abha_id: str) -> PatientSummary | None:
    """Fetch a single patient by full or partial ABHA ID."""
    clean = abha_id.strip()
    row = conn.execute("SELECT * FROM patients WHERE abha_id = ?", (clean,)).fetchone()
    if not row and len(clean) == 4 and clean.isdigit():
        row = conn.execute("SELECT * FROM patients WHERE abha_id LIKE ?", (f"%{clean}%",)).fetchone()
    return _row_to_summary(conn, row) if row else None


def search_patients_voice(
    conn: sqlite3.Connection,
    abha_id: str | None = None,
    name: str | None = None,
    village: str | None = None,
    husband_name: str | None = None,
) -> list[PatientSummary]:
    """Resolve spoken patient lookup parameters; returns multiple candidates on ambiguity."""
    if abha_id:
        clean = abha_id.strip()
        rows = conn.execute("SELECT * FROM patients WHERE abha_id = ? OR abha_id LIKE ?", (clean, f"%{clean}%")).fetchall()
        if rows:
            return [_row_to_summary(conn, r) for r in rows]

    clauses: list[str] = []
    params: list[str] = []
    if name:
        clauses.append("LOWER(name) LIKE ?")
        params.append(f"%{name.strip().lower()}%")
    if village:
        clauses.append("LOWER(village) LIKE ?")
        params.append(f"%{village.strip().lower()}%")
    if husband_name:
        clauses.append("LOWER(husband_name) LIKE ?")
        params.append(f"%{husband_name.strip().lower()}%")

    if not clauses:
        return []

    sql = f"SELECT * FROM patients WHERE {' AND '.join(clauses)} ORDER BY name ASC"
    rows = conn.execute(sql, tuple(params)).fetchall()

    return [_row_to_summary(conn, r) for r in rows]


def generate_abha_id(conn: sqlite3.Connection) -> str:
    """Generate a unique 14-digit ABHA-formatted health identifier (91-XXXX-XXXX-XXXX)."""
    while True:
        g1 = random.randint(1000, 9999)
        g2 = random.randint(1000, 9999)
        g3 = random.randint(1000, 9999)
        candidate = f"91-{g1}-{g2}-{g3}"
        exists = conn.execute("SELECT 1 FROM patients WHERE abha_id = ?", (candidate,)).fetchone()
        if not exists:
            return candidate


def create_patient(conn: sqlite3.Connection, req: PatientCreateRequest) -> PatientSummary:
    """Register a new villager in the cloud ABHA registry."""
    abha_id = generate_abha_id(conn)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute(
        "INSERT INTO patients (abha_id, name, age, gender, village, husband_name, phone, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            abha_id,
            req.name.strip(),
            req.age,
            req.gender.strip() or "Female",
            req.village.strip(),
            req.husband_name.strip(),
            req.phone.strip(),
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM patients WHERE abha_id = ?", (abha_id,)).fetchone()
    return _row_to_summary(conn, row)


def get_patient_visits(conn: sqlite3.Connection, abha_id: str) -> list[VisitRecord]:
    """Return full longitudinal visit history for a patient without paper files."""
    rows = conn.execute(
        "SELECT * FROM visits WHERE abha_id = ? ORDER BY visit_date DESC, id DESC",
        (abha_id,),
    ).fetchall()
    return [
        VisitRecord(
            id=r["id"],
            abha_id=r["abha_id"],
            visit_date=r["visit_date"],
            gestational_month=r["gestational_month"],
            bp_systolic=r["bp_systolic"],
            bp_diastolic=r["bp_diastolic"],
            hemoglobin_gdl=r["hemoglobin_gdl"],
            ifa_tablets=r["ifa_tablets"],
            tt_injection=bool(r["tt_injection"]),
            weight_kg=r["weight_kg"],
            symptoms=json.loads(r["symptoms_json"]),
            high_risk_flag=bool(r["high_risk_flag"]),
            risk_reasons=json.loads(r["risk_reasons_json"]),
            referral_sent=bool(r["referral_sent"]),
            family_voice_script=r["family_voice_script"],
            raw_transcript=r["raw_transcript"],
            synced_from_offline=bool(r["synced_from_offline"]),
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


def commit_visit(conn: sqlite3.Connection, req: CommitVisitRequest) -> dict:
    """Persist verified visit to SQLite ABHA database and optionally trigger PHC referral."""
    patient = get_patient_by_abha(conn, req.abha_id)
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

    cur = conn.execute(
        """
        INSERT INTO visits (
            abha_id, visit_date, gestational_month, bp_systolic, bp_diastolic,
            hemoglobin_gdl, ifa_tablets, tt_injection, weight_kg, symptoms_json,
            high_risk_flag, risk_reasons_json, referral_sent, family_voice_script,
            raw_transcript, synced_from_offline
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            patient.abha_id,
            visit_ts,
            req.extraction.gestational_month,
            req.extraction.bp_systolic,
            req.extraction.bp_diastolic,
            req.extraction.hemoglobin_gdl,
            req.extraction.ifa_tablets,
            1 if req.extraction.tt_injection else 0,
            req.extraction.weight_kg,
            json.dumps(req.extraction.symptoms),
            1 if is_high_risk else 0,
            json.dumps(risk_reasons),
            1 if req.trigger_referral else 0,
            voice_script,
            req.raw_transcript or req.extraction.notes,
            1 if req.synced_from_offline else 0,
        ),
    )
    visit_id = cur.lastrowid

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
        ref_cur = conn.execute(
            """
            INSERT INTO referrals (visit_id, abha_id, phc_name, urgency, reason, sms_payload, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                visit_id,
                patient.abha_id,
                f"PHC {patient.village} Maternal Unit",
                urgency,
                reason_str,
                sms_payload,
                visit_ts,
            ),
        )
        referral_id = ref_cur.lastrowid

    conn.commit()
    return {
        "visit_id": visit_id,
        "abha_id": patient.abha_id,
        "high_risk_flag": is_high_risk,
        "risk_reasons": risk_reasons,
        "referral_id": referral_id,
        "sms_payload": sms_payload,
        "family_voice_script": voice_script,
    }
