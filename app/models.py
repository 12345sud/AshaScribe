"""Pydantic data models for AshaScribe clinical voice API."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class ClinicalExtraction(BaseModel):
    patient_name: str | None = None
    abha_id: str | None = None
    age: int | None = None
    gender: str | None = None
    village: str | None = None
    husband_name: str | None = None
    phone: str | None = None
    gestational_month: int | None = None
    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    hemoglobin_gdl: float | None = None
    ifa_tablets: int | None = None
    tt_injection: bool | None = None
    weight_kg: float | None = None
    symptoms: list[str] = Field(default_factory=list)
    notes: str | None = None


class ValidationIssue(BaseModel):
    field: str
    severity: Literal["error", "warning", "high_risk"]
    code: str
    message: str
    spoken_prompt: str


class PatientSummary(BaseModel):
    abha_id: str
    name: str
    age: int
    gender: str = "Female"
    village: str
    husband_name: str
    phone: str
    last_visit_summary: str | None = None
    high_risk: bool = False


class VisitRecord(BaseModel):
    id: int
    abha_id: str
    visit_date: str
    gestational_month: int | None = None
    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    hemoglobin_gdl: float | None = None
    ifa_tablets: int | None = None
    tt_injection: bool = False
    weight_kg: float | None = None
    symptoms: list[str] = Field(default_factory=list)
    high_risk_flag: bool = False
    risk_reasons: list[str] = Field(default_factory=list)
    referral_sent: bool = False
    family_voice_script: str | None = None
    raw_transcript: str | None = None
    synced_from_offline: bool = False


class VoiceProcessRequest(BaseModel):
    transcript: str = Field(..., min_length=0, max_length=2000)
    active_abha_id: str | None = None
    candidate_abha_ids: list[str] = Field(default_factory=list)
    pending_new_patient: bool = False
    current_draft: ClinicalExtraction | None = None
    asr_confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    noise_level_db: float | None = Field(default=None, ge=0.0, le=130.0)
    preferred_language: Literal["hi", "mr", "en"] = "hi"
    runtime_gemini_key: str | None = None


class VoiceProcessResponse(BaseModel):
    intent: Literal[
        "LOOKUP_PATIENT",
        "CREATE_PATIENT",
        "LOG_VISIT",
        "EDIT_FIELD",
        "CONFIRM_ACTION",
        "CANCEL_ACTION",
        "CLARIFY",
        "NOISE_RETRY",
    ]
    normalized_transcript: str
    extraction: ClinicalExtraction
    active_patient: PatientSummary | None = None
    disambiguation_candidates: list[PatientSummary] = Field(default_factory=list)
    pending_new_patient: bool = False
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    high_risk_alerts: list[str] = Field(default_factory=list)
    requires_confirmation: bool = False
    can_commit: bool = False
    spoken_reply: str
    engine_used: str
    cloud_key_message: str


class PatientCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=12, le=90)
    gender: str = Field(default="Female", max_length=20)
    village: str = Field(..., min_length=2, max_length=80)
    husband_name: str = Field(default="", max_length=100)
    phone: str = Field(default="9876543210", max_length=20)


class CommitVisitRequest(BaseModel):
    abha_id: str
    extraction: ClinicalExtraction
    trigger_referral: bool = False
    send_family_voice_note: bool = True
    raw_transcript: str | None = None
    synced_from_offline: bool = False
    offline_recorded_at: str | None = None
