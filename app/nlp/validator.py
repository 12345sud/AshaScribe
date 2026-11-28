"""Deterministic physiological bounds, NHM high-risk triage, and disambiguation checks."""

from __future__ import annotations

from app.models import ClinicalExtraction, ValidationIssue


def validate_clinical_extraction(
    extraction: ClinicalExtraction,
    asr_confidence: float = 0.95,
) -> tuple[list[ValidationIssue], list[str]]:
    """Validate vital ranges against physiological bounds and apply NHM antenatal risk rules."""
    issues: list[ValidationIssue] = []
    high_risk_alerts: list[str] = []

    if extraction.hemoglobin_gdl is not None:
        hb = extraction.hemoglobin_gdl
        if hb < 3.0 or hb > 16.5:
            suggested = round(hb - 10, 1) if 16.5 < hb < 20.0 else hb
            issues.append(
                ValidationIssue(
                    field="hemoglobin_gdl",
                    severity="error",
                    code="HB_OUT_OF_RANGE",
                    message=f"Hemoglobin {hb} g/dL is outside safe maternal bounds (3.0–16.5 g/dL).",
                    spoken_prompt=(
                        f"Kya aapne hemoglobin {hb} bola ya {suggested}? "
                        "Yeh normal range se bahar hai, kripya dobara boliye."
                    ),
                )
            )
        elif hb < 7.0:
            reason = f"CRITICAL Severe Anemia (Hb {hb} g/dL < 7.0)"
            high_risk_alerts.append(reason)
            issues.append(
                ValidationIssue(
                    field="hemoglobin_gdl",
                    severity="high_risk",
                    code="SEVERE_ANEMIA",
                    message=reason,
                    spoken_prompt="Hemoglobin bahut kam hai, turant PHC referral slip bhejna zaroori hai.",
                )
            )
        elif hb < 10.0:
            reason = f"High-Risk Moderate Anemia (Hb {hb} g/dL < 10.0)"
            high_risk_alerts.append(reason)
            issues.append(
                ValidationIssue(
                    field="hemoglobin_gdl",
                    severity="high_risk",
                    code="MODERATE_ANEMIA",
                    message=reason,
                    spoken_prompt="Hemoglobin kam hai, kya PHC doctor referral slip bhejein?",
                )
            )

    if extraction.bp_systolic is not None or extraction.bp_diastolic is not None:
        sys_bp = extraction.bp_systolic
        dia_bp = extraction.bp_diastolic
        if sys_bp is None or dia_bp is None:
            issues.append(
                ValidationIssue(
                    field="bp",
                    severity="error",
                    code="BP_INCOMPLETE",
                    message="Both systolic and diastolic blood pressure values are required.",
                    spoken_prompt="BP ka upar aur neeche dono number dobara boliye.",
                )
            )
        elif sys_bp < 60 or sys_bp > 240 or dia_bp < 35 or dia_bp > 140 or sys_bp <= dia_bp:
            issues.append(
                ValidationIssue(
                    field="bp",
                    severity="error",
                    code="BP_OUT_OF_RANGE",
                    message=f"BP {sys_bp}/{dia_bp} mmHg is physiologically invalid.",
                    spoken_prompt=f"BP {sys_bp} by {dia_bp} galat sunai diya. Kripya sahi BP dobara boliye.",
                )
            )
        elif sys_bp >= 140 or dia_bp >= 90:
            reason = f"Gestational Hypertension / Preeclampsia Risk (BP {sys_bp}/{dia_bp} >= 140/90)"
            high_risk_alerts.append(reason)
            issues.append(
                ValidationIssue(
                    field="bp",
                    severity="high_risk",
                    code="GESTATIONAL_HTN",
                    message=reason,
                    spoken_prompt="BP zyada hai, PHC doctor ko turant alert bhejna chahiye.",
                )
            )

    if extraction.gestational_month is not None:
        mo = extraction.gestational_month
        if mo < 1 or mo > 10:
            issues.append(
                ValidationIssue(
                    field="gestational_month",
                    severity="error",
                    code="MONTH_OUT_OF_RANGE",
                    message=f"Gestational month {mo} must be between 1 and 10.",
                    spoken_prompt=f"Mahina {mo} sahi nahi lag raha, kripya 1 se 9 ke beech boliye.",
                )
            )
        elif mo == 10:
            reason = "Post-Term / 10th Month Checkup (Delivery Due Alert)"
            high_risk_alerts.append(reason)
            issues.append(
                ValidationIssue(
                    field="gestational_month",
                    severity="high_risk",
                    code="POST_TERM_DELIVERY",
                    message=reason,
                    spoken_prompt="Daswa mahina chal raha hai, delivery ke liye PHC taiyari zaroori hai.",
                )
            )

    if extraction.ifa_tablets is not None and (extraction.ifa_tablets < 0 or extraction.ifa_tablets > 180):
        issues.append(
            ValidationIssue(
                field="ifa_tablets",
                severity="error",
                code="IFA_OUT_OF_RANGE",
                message=f"IFA tablet count {extraction.ifa_tablets} is unrealistic for one distribution (0–180).",
                spoken_prompt=f"Kya aapne {extraction.ifa_tablets} iron goli di? Ginti dobara boliye.",
            )
        )

    danger_symptoms = {"blurred_vision", "swelling_edema", "abdominal_pain"}
    found_danger = [s for s in extraction.symptoms if s in danger_symptoms]
    if found_danger:
        reason = f"Obstetric Warning Symptoms: {', '.join(found_danger)}"
        high_risk_alerts.append(reason)
        issues.append(
            ValidationIssue(
                field="symptoms",
                severity="high_risk",
                code="DANGER_SYMPTOMS",
                message=reason,
                spoken_prompt="Khatre ke lakshan mile hain, PHC doctor referral ki salah hai.",
            )
        )

    if asr_confidence < 0.75 and not any(i.severity == "error" for i in issues):
        issues.append(
            ValidationIssue(
                field="asr",
                severity="warning",
                code="LOW_ASR_CONFIDENCE",
                message=f"Speech recognition confidence ({asr_confidence:.2f}) is below 0.75 safety threshold.",
                spoken_prompt="Awaaz thodi kam saaf thi, kripya number check karke confirm karein.",
            )
        )

    return issues, high_risk_alerts
