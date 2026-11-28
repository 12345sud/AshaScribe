"""Hybrid clinical entity & intent extraction: Built-in Dialect Engine + Optional Cloud LLM."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.config import Settings
from app.models import ClinicalExtraction
from app.nlp.lexicon import (
    HINDI_CARDINAL_WORDS,
    KNOWN_VILLAGES,
    SPOKEN_ORDINAL_MONTHS,
    SYMPTOM_LEXICON,
    normalize_hinglish_transcript,
)

_CONFIRM_WORDS = ("haan", "han", "ha", "yes", "bhej do", "bhejo", "save karo", "pakka", "theek hai", "kar do", "confirm")
_CANCEL_WORDS = ("cancel", "mat bhejo", "ruko", "band karo", "galat")
_LOOKUP_TRIGGERS = ("kholo", "nikalo", "record", "card", "history", "khata", "dikhao", "abha", "id ", "husband", "pati", "wali")
_CREATE_TRIGGERS = ("naya patient", "naya record", "nayi patient", "register karo", "add patient", "naya card", "nayi entry")
_PATIENT_SURNAMES = r"(?:devi|kumari|yadav|patidar|verma|sharma|khatoon|begum|singh|bai|chauhan|gupta|mishra|tiwari|pandey|sahu|pal|patel|shinde|joshi|das|rani)"


_STOPWORDS_FOR_NAME = {
    "ka", "ki", "ke", "ko", "se", "mein", "par", "aur", "hai", "hain", "tha", "the", "thi",
    "record", "card", "history", "khata", "kholo", "nikalo", "dikhao", "banao", "karo",
    "naya", "nayi", "patient", "register", "add", "gaon", "village", "wali", "wale",
    "pati", "husband", "naam", "name", "umar", "umr", "age", "saal", "abha", "id",
    "hello", "namaste", "didi", "madad", "help", "kya", "kaise", "haan", "nahi", "theek",
    "boliye", "shor", "acha", "please", "open", "show", "check", "new", "mere", "meri",
    "month", "mahina", "bp", "hemoglobin", "symptoms", "goli", "normal", "aaya", "di",
    "shikayat", "dard", "headache", "hedache", "fever", "weakness", "pain", "problem",
    "chakkar", "chakrana", "ulti", "sujan", "bukhar", "kamzori", "sir", "sar", "pet",
    "female", "male", "other", "mahila", "aurat", "purush", "aadmi", "gender",
}


def _extract_name_and_village_universal(normalized: str) -> tuple[str | None, str | None]:
    """Extract arbitrary Indian person name and village without relying on hardcoded lists."""
    # Strip husband/age/phone clauses cleanly without discarding village if village follows age!
    head = re.split(r"\b(?:pati|husband|phone)\b", normalized)[0]
    head = re.sub(r"\b(?:umar|umr|age)\s*\d{1,2}\b", " ", head)
    head = re.sub(r"\b\d{1,2}\s*(?:saal|years?|yrs?)\b", " ", head)
    tokens = [t for t in re.findall(r"[a-z]+", head) if t not in _STOPWORDS_FOR_NAME and len(t) >= 2]
    if not tokens:
        return None, None

    # Check known villages first (anywhere in tokens)
    known_lower = {v.lower(): v for v in KNOWN_VILLAGES}
    for idx, tok in enumerate(tokens):
        if tok in known_lower:
            name_tokens = [t for i, t in enumerate(tokens) if i != idx]
            name = " ".join(name_tokens[:3]).title() if name_tokens else None
            return name, known_lower[tok]

    # Check explicit "gaon <village>"
    gaon_m = re.search(r"\b(?:gaon|village)\s+([a-z]{3,})\b", head)
    if gaon_m:
        v_tok = gaon_m.group(1)
        name_tokens = [t for t in tokens if t != v_tok]
        name = " ".join(name_tokens[:3]).title() if name_tokens else None
        return name, v_tok.title()

    # Check "<village> ki/se <First> <Last>"
    ki_m = re.match(r"^\s*([a-z]{3,})\s+(?:ki|se)\s+(.+)$", head)
    if ki_m:
        v_tok = ki_m.group(1)
        if v_tok not in _STOPWORDS_FOR_NAME:
            rest = [t for t in re.findall(r"[a-z]+", ki_m.group(2)) if t not in _STOPWORDS_FOR_NAME and len(t) >= 2]
            if rest:
                return " ".join(rest[:3]).title(), v_tok.title()

    # Pattern "<FirstName> <LastName> <UnseenVillage>" (3+ clean name/place words)
    if len(tokens) >= 3:
        village = tokens[-1].title()
        name = " ".join(tokens[:-1][:3]).title()
        return name, village

    if len(tokens) == 2:
        return " ".join(tokens).title(), None

    return None, None


def detect_intent(normalized_text: str, raw_text: str, noise_level_db: float | None) -> str:
    """Classify spoken utterance into AshaScribe conversational state transitions."""
    if noise_level_db is not None and noise_level_db > 78.0 and len(normalized_text) < 20:
        return "NOISE_RETRY"
    if not normalized_text or len(normalized_text) < 2:
        return "NOISE_RETRY"

    # Inline voice correction ("Hb 9.2 nahi, 10.2 hai" / "BP 130 by 85 kar do")
    if "nahi" in normalized_text and any(k in normalized_text for k in ("hemoglobin", "bp", "mahina", "month", "ifa_tablets", "weight", "tt_injection")):
        return "EDIT_FIELD"

    if any(t in normalized_text for t in _CREATE_TRIGGERS):
        return "CREATE_PATIENT"

    has_vitals = bool(
        re.search(r"\b(hemoglobin|bp|mahina|month|ifa_tablets|tt_injection|wazan|weight|symptoms)\b", normalized_text)
        or re.search(r"\b\d{2,3}/\d{2,3}\b", normalized_text)
    )

    if any(t in normalized_text for t in _LOOKUP_TRIGGERS) and not has_vitals:
        return "LOOKUP_PATIENT"

    if re.search(r"\b(?:id|abha)\s*[-:]?\s*\d{4}\b", normalized_text) and not has_vitals:
        return "LOOKUP_PATIENT"

    # Mentioning a patient name ("rampur ki sunita devi") without vitals implies lookup
    if re.search(rf"\b[a-z]{{3,}}\s+{_PATIENT_SURNAMES}\b", normalized_text) and not has_vitals:
        return "LOOKUP_PATIENT"

    # Short affirmative/negative replies when awaiting confirmation (strict word-boundary check!)
    if len(normalized_text.split()) <= 5 and not has_vitals:
        if any(re.search(rf"\b{re.escape(w)}\b", normalized_text) for w in _CONFIRM_WORDS):
            return "CONFIRM_ACTION"
        if any(re.search(rf"\b{re.escape(w)}\b", normalized_text) for w in _CANCEL_WORDS):
            return "CANCEL_ACTION"

    if has_vitals or any(any(kw in normalized_text for kw in kws) for kws in SYMPTOM_LEXICON.values()):
        return "LOG_VISIT"

    # Random "<Name> <Village>" spoken directly into mic without commands (e.g. "Geeta Verma Rampur")
    if not has_vitals:
        u_name, u_village = _extract_name_and_village_universal(normalized_text)
        if u_name and u_village:
            return "LOOKUP_PATIENT"

    # Single village + name utterance defaults to lookup
    if any(v.lower() in normalized_text for v in KNOWN_VILLAGES) and len(normalized_text.split()) <= 10:
        return "LOOKUP_PATIENT"

    return "CLARIFY"


def _extract_after_nahi(text: str) -> str:
    """For inline corrections like 'Hb 9.2 nahi 10.2 hai', parse the corrected segment."""
    if "nahi" in text:
        parts = text.split("nahi", 1)
        if len(parts) == 2 and parts[1].strip():
            # Preserve the clinical label before 'nahi' + new value after 'nahi'
            prefix_label = ""
            for label in ("hemoglobin", "bp", "mahina", "ifa_tablets", "weight"):
                if label in parts[0]:
                    prefix_label = label
                    break
            return f"{prefix_label} {parts[1].strip()}".strip()
    return text


def extract_entities_offline(
    raw_text: str,
    base_draft: ClinicalExtraction | None = None,
    is_edit: bool = False,
    merge_draft: bool = False,
) -> ClinicalExtraction:
    """Parse rural Hinglish/Bhojpuri/Marathi clinical utterances deterministically."""
    normalized = normalize_hinglish_transcript(raw_text)
    parse_target = _extract_after_nahi(normalized) if is_edit else normalized

    if base_draft and (is_edit or merge_draft):
        data: dict[str, Any] = base_draft.model_dump()
    else:
        data = {
            "patient_name": base_draft.patient_name if base_draft else None,
            "abha_id": base_draft.abha_id if base_draft else None,
            "age": base_draft.age if base_draft else None,
            "gender": base_draft.gender if base_draft else None,
            "village": base_draft.village if base_draft else None,
            "husband_name": base_draft.husband_name if base_draft else None,
            "phone": base_draft.phone if base_draft else None,
            "symptoms": [],
        }

    has_vitals_here = bool(
        re.search(r"\b(hemoglobin|bp|mahina|month|ifa_tablets|tt_injection|wazan|weight|symptoms)\b", normalized)
        or re.search(r"\b\d{2,3}/\d{2,3}\b", normalized)
        or any(any(kw in normalized for kw in kws) for kws in SYMPTOM_LEXICON.values())
    )

    # ABHA full 14-digit or trailing 4-digit ID
    full_abha = re.search(r"\b(\d{2}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4})\b", raw_text)
    if full_abha:
        digits = re.sub(r"\D", "", full_abha.group(1))
        data["abha_id"] = f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:14]}"
    else:
        short_id = re.search(r"\b(?:id|abha|number)\s*[-:]?\s*(\d{4})\b", normalized)
        if short_id:
            data["abha_id"] = short_id.group(1)

    # Village detection
    for village in KNOWN_VILLAGES:
        if re.search(rf"\b{village.lower()}\b", normalized):
            data["village"] = village
            break
    if not data.get("village"):
        gaon_match = re.search(r"\bgaon\s+([a-z]+)\b", normalized)
        if gaon_match:
            data["village"] = gaon_match.group(1).title()

    # Husband name ("pati ka naam Ramesh", "husband ka naam Ramesh Kumar", or standalone "Ramesh")
    pati_match = re.search(r"\b(?:pati|husband)(?:\s+(?:ka|ke|ki)\s+naam|\s+name|\s+is)?\s+([a-z]+(?:\s+[a-z]+)?)", normalized)
    if pati_match:
        candidate = pati_match.group(1)
        candidate = re.sub(r"\b(?:hai|hain|ji|ka|ke|ki)\b", "", candidate).strip()
        if candidate:
            data["husband_name"] = candidate.title()
    elif not is_edit and any(h in normalized for h in ("ramesh", "suresh", "mahesh", "dinesh", "vijay", "sanjay")):
        h_match = re.search(r"\b((?:ramesh|suresh|mahesh|dinesh|vijay|sanjay)(?:\s+(?:kumar|yadav|verma|chauhan|patidar))?)\b", normalized)
        if h_match:
            data["husband_name"] = h_match.group(1).title()

    # Patient name detection (ignores connecting words and husband/pati clauses)
    if not is_edit:
        cleaned_for_name = re.sub(r"\b(?:rampur|sitapur|wardha|bhimpur|lakhimpur|barabanki|ki|ka|ke|se|wali|gaon)\b", " ", normalized)
        cleaned_for_name = re.sub(r"\b(?:pati|husband)\b.*$", "", cleaned_for_name)
        if data.get("husband_name"):
            cleaned_for_name = re.sub(rf"\b{re.escape(data['husband_name'].lower())}\b", " ", cleaned_for_name)
        cleaned_for_name = re.sub(r"\s+", " ", cleaned_for_name).strip()
        # Try explicit "naya patient <Name>" capture first (works even for names without known surname)
        new_pat_match = re.search(
            r"\b(?:naya\s+patient|nayi\s+patient|naya\s+record|register\s+karo|add\s+patient)\s+(?:ka\s+naam\s+|naam\s+)?([a-z]{3,}(?:\s+[a-z]{3,})?)",
            re.split(r"\b(?:umar|umr|age|gaon|village|pati|husband|phone)\b", normalized)[0],
        )
        if new_pat_match:
            candidate_name = re.sub(r"\b(?:ka|ki|ke|hai|banao|karo)\b", "", new_pat_match.group(1)).strip()
            if candidate_name:
                data["patient_name"] = candidate_name.title()
        else:
            name_match = re.search(
                rf"\b([a-z]{{3,}}\s+{_PATIENT_SURNAMES})\b",
                cleaned_for_name,
            )
            if name_match:
                data["patient_name"] = name_match.group(1).title()
            elif not data.get("patient_name"):
                # Fallback: "naam <First> <Last>" (not preceded by pati/husband)
                explicit_name = re.search(r"(?<!pati\s)(?<!husband\s)\bnaam\s+([a-z]{3,}(?:\s+[a-z]{3,})?)", normalized)
                if explicit_name:
                    data["patient_name"] = explicit_name.group(1).title()

        # Universal random name + village fallback (skip when utterance is clinical vitals only)
        if not has_vitals_here and (not data.get("patient_name") or not data.get("village")) and not (
            data.get("husband_name") and not data.get("patient_name") and not re.search(r"\b(?:record|card|kholo|naya|patient)\b", normalized)
        ):
            cleaned_universal = normalized
            if data.get("husband_name"):
                cleaned_universal = re.sub(rf"\b{re.escape(data['husband_name'].lower())}\b", " ", cleaned_universal)
            u_name, u_village = _extract_name_and_village_universal(cleaned_universal)
            if u_name and not data.get("patient_name"):
                data["patient_name"] = u_name
            if u_village and not data.get("village"):
                data["village"] = u_village

    # Age detection ("umar 24", "age 26", "24 saal", or bare 2-digit number in lookup like "Lina Devi 28 Rampur")
    age_match = re.search(r"\b(?:umar|umr|age)\s*(?:hai|:)?\s*(\d{2})\b", normalized)
    if not age_match:
        age_match = re.search(r"\b(\d{2})\s*(?:saal|years?|yrs?)\b", normalized)
    if not age_match and not has_vitals_here:
        age_match = re.search(r"(?<!\d)(?<!id\s)\b([1-8]\d)\b", normalized)
    if age_match:
        parsed_age = int(age_match.group(1))
        if 12 <= parsed_age <= 90:
            data["age"] = parsed_age

    # Gender detection ("female", "male", "mahila", "aurat", "purush", "aadmi")
    if re.search(r"\b(?:female|mahila|aurat|lady|woman|girl)\b", normalized):
        data["gender"] = "Female"
    elif re.search(r"\b(?:male|purush|aadmi|man|boy)\b", normalized):
        data["gender"] = "Male"
    elif re.search(r"\bother\b", normalized):
        data["gender"] = "Other"

    # Optional 10-digit phone extraction
    phone_match = re.search(r"\b(\d{10})\b", re.sub(r"[-\s]", "", raw_text))
    if phone_match:
        data["phone"] = f"+91-{phone_match.group(1)}"

    # If speaker only said husband name (e.g. replying to disambiguation prompt "Ramesh Kumar"), treat as lookup
    if data.get("husband_name") and not data.get("patient_name") and not re.search(r"\b(hemoglobin|bp|mahina|ifa_tablets)\b", normalized):
        # Preserve husband lookup signal
        pass

    # Gestational month ("teesra mahina", "3rd month", "month 3", "mahina 4")
    month_digit = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:mahina|mahine|month|maah)\b", parse_target)
    if not month_digit:
        month_digit = re.search(r"\b(?:mahina|mahine|month|maah)\s*(?:hai|:)?\s*(\d{1,2})\b", parse_target)
    if month_digit:
        data["gestational_month"] = int(month_digit.group(1))
    else:
        for word, val in SPOKEN_ORDINAL_MONTHS.items():
            if re.search(rf"\b{word}\s+(?:mahina|mahine|month|maah)\b", parse_target):
                data["gestational_month"] = val
                break

    # Blood Pressure ("120/80", "bp 140 90", "bp 130 by 85")
    bp_match = re.search(r"\b(?:bp\s*)?(\d{2,3})\s*/\s*(\d{2,3})\b", parse_target)
    if not bp_match:
        bp_match = re.search(r"\bbp\s+(?:hai\s+)?(\d{2,3})\s+(\d{2,3})\b", parse_target)
    if bp_match:
        data["bp_systolic"] = int(bp_match.group(1))
        data["bp_diastolic"] = int(bp_match.group(2))

    # Hemoglobin ("hemoglobin 9.2", "hemoglobin 19.2 aaya", "9.2 hemoglobin")
    hb_match = re.search(r"\bhemoglobin\s*(?:hai|aaya|atha|tha|is|:)?\s*(\d{1,2}(?:\.\d{1,2})?)\b", parse_target)
    if not hb_match:
        hb_match = re.search(r"\b(\d{1,2}\.\d{1,2})\s*(?:g/?dl)?\s*hemoglobin\b", parse_target)
    if hb_match:
        data["hemoglobin_gdl"] = float(hb_match.group(1))

    # IFA tablets: prefer explicit number after label ("ifa_tablets 60"), else number before ("30 ifa_tablets") not belonging to hemoglobin/month
    ifa_after = re.search(r"\bifa_tablets\s*(?:di|diya|diye|hai|:)?\s*(\d{1,3})\b", parse_target)
    ifa_before = re.search(r"(?<!hemoglobin\s)(?<!month\s)(?<!mahina\s)\b(\d{1,3})\s*(?:goli|tablets?)?\s*ifa_tablets\b", parse_target)
    ifa_match = ifa_after or ifa_before
    if ifa_match:
        data["ifa_tablets"] = int(ifa_match.group(1))
    elif "ifa_tablets" in parse_target and not is_edit:
        # Check Hindi word counts like "tees ifa_tablets"
        found_word_ifa = False
        for word, num_str in HINDI_CARDINAL_WORDS.items():
            if re.search(rf"\b{word}\s+ifa_tablets\b", parse_target):
                data["ifa_tablets"] = int(num_str)
                found_word_ifa = True
                break
        if not found_word_ifa and not data.get("ifa_tablets"):
            data["ifa_tablets"] = 30  # Default monthly NHM IFA strip when spoken without count

    # TT injection ("tt_injection", "tt_injection 1", "tt_injection nahi")
    if "tt_injection" in parse_target:
        if re.search(r"\btt_injection\s*(?:nahi|0|no)\b", parse_target):
            data["tt_injection"] = False
        else:
            data["tt_injection"] = True

    # Weight ("wazan 52 kilo", "weight 54.5")
    wt_match = re.search(r"\b(?:wazan|weight|vajan)\s*(?:hai|:)?\s*(\d{2,3}(?:\.\d)?)\s*(?:kg|kilo)?\b", parse_target)
    if wt_match:
        data["weight_kg"] = float(wt_match.group(1))

    # Symptoms aggregation
    symptoms = set(data.get("symptoms") or [])
    for canonical, keywords in SYMPTOM_LEXICON.items():
        if any(re.search(rf"\b{re.escape(kw)}\b", normalized) for kw in keywords):
            symptoms.add(canonical)
    data["symptoms"] = sorted(symptoms)
    data["notes"] = raw_text.strip()

    return ClinicalExtraction(**data)


async def extract_with_optional_cloud_llm(
    raw_text: str,
    settings: Settings,
    runtime_gemini_key: str | None = None,
    base_draft: ClinicalExtraction | None = None,
    is_edit: bool = False,
    merge_draft: bool = False,
) -> tuple[ClinicalExtraction, str]:
    """Use Gemini Cloud LLM if key is configured; otherwise run built-in Dialect Engine."""
    api_key = (runtime_gemini_key or "").strip() or settings.gemini_api_key
    offline_result = extract_entities_offline(raw_text, base_draft=base_draft, is_edit=is_edit, merge_draft=merge_draft)

    if not api_key:
        return offline_result, "Built-in Offline Dialect Engine"

    prompt = (
        "You are an Indian rural maternal healthcare clinical NLP parser for ASHA workers. "
        "Extract ONLY spoken clinical values from this Hinglish/Hindi/Bhojpuri/Marathi utterance into strict JSON "
        "with keys: patient_name (str|null), abha_id (str|null), village (str|null), husband_name (str|null), "
        "gestational_month (int|null), bp_systolic (int|null), bp_diastolic (int|null), "
        "hemoglobin_gdl (float|null), ifa_tablets (int|null), tt_injection (bool|null), weight_kg (float|null), "
        "symptoms (list of canonical tags from: vomiting, dizziness, swelling_edema, fever, weakness, headache, abdominal_pain, blurred_vision). "
        "Do NOT invent values or correct impossible numbers silently — preserve exact spoken numbers so safety rules can catch typos. "
        f"Utterance: {raw_text}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
            text_out = body["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text_out)
            merged = offline_result.model_dump()
            for k, v in parsed.items():
                if v is not None and k in merged:
                    merged[k] = v
            return ClinicalExtraction(**merged), "Gemini 2.0 Flash + Safety Guardrails"
    except Exception:
        # Seamless fallback so field workers are never blocked by cloud timeouts
        return offline_result, "Built-in Offline Dialect Engine (Cloud fallback)"
