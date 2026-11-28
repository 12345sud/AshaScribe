"""Automated tests for AshaScribe voice NLP, validation bounds, ABHA lookup, and API routes."""

from __future__ import annotations

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.database import init_database
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run FastAPI TestClient against an isolated temporary SQLite DB with zero API keys."""
    db_file = tmp_path / "test_ashascribe.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    monkeypatch.delenv("MONGODB_URI", raising=False)
    init_database(db_file)
    with TestClient(app) as c:
        yield c


def test_zero_key_startup_and_homepage(client: TestClient):
    """App starts cleanly with no .env or API keys and serves responsive PWA + SQLite fallback."""
    home = client.get("/")
    assert home.status_code == 200
    assert "AshaScribe" in home.text
    assert 'rel="manifest"' in home.text
    assert 'id="mobile-bottom-nav"' in home.text

    assert client.get("/manifest.json").status_code == 200
    assert client.get("/sw.js").status_code == 200

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert "key not set" in body["cloud_key_message"].lower()
    assert body["mongodb_configured"] is False


def test_duplicate_patient_disambiguation(client: TestClient):
    """Asking for 'Sunita Devi Rampur' (even while Anita Devi is active) triggers husband disambiguation."""
    resp = client.post(
        "/api/voice/process",
        json={"transcript": "Sunita Devi ka record kholo Rampur", "active_abha_id": "91-8190-4452-1180"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["intent"] == "CLARIFY"
    assert len(data["disambiguation_candidates"]) == 2
    assert "pati ka naam" in data["spoken_reply"].lower()


def test_devanagari_chrome_speech_lookup_and_dictation(client: TestClient):
    """Exact Devanagari speech from Chrome hi-IN works for lookup, husband follow-up, and clinical dictation."""
    # Exact string captured from user's Chrome live mic!
    r_lookup = client.post(
        "/api/voice/process",
        json={"transcript": "सुनीता देवी का रिकॉर्ड खोलो रामपुर", "active_abha_id": "91-8190-4452-1180"},
    )
    assert r_lookup.status_code == 200
    d1 = r_lookup.json()
    assert d1["intent"] == "CLARIFY"
    assert len(d1["disambiguation_candidates"]) == 2

    # Speaking husband's name in Devanagari resolves uniquely
    r_husband = client.post("/api/voice/process", json={"transcript": "रमेश कुमार"})
    assert r_husband.status_code == 200
    d2 = r_husband.json()
    assert d2["intent"] == "LOOKUP_PATIENT"
    assert d2["active_patient"]["abha_id"] == "91-4821-1034-5501"

    # Full clinical dictation in Devanagari + numbers
    r_visit = client.post(
        "/api/voice/process",
        json={
            "transcript": "तीसरा महीना चल रहा है बीपी 120 बटा 80 नॉर्मल है हीमोग्लोबिन 9.2 आया 30 आयरन फोलिक गोली दी पर उल्टी की शिकायत है",
            "active_abha_id": "91-4821-1034-5501",
        },
    )
    assert r_visit.status_code == 200
    d3 = r_visit.json()
    assert d3["intent"] == "LOG_VISIT"
    assert d3["extraction"]["gestational_month"] == 3
    assert d3["extraction"]["bp_systolic"] == 120
    assert d3["extraction"]["bp_diastolic"] == 80
    assert d3["extraction"]["hemoglobin_gdl"] == 9.2
    assert d3["extraction"]["ifa_tablets"] == 30
    assert "vomiting" in d3["extraction"]["symptoms"]
    assert d3["can_commit"] is True

    # Devanagari confirmation
    r_confirm = client.post("/api/voice/process", json={"transcript": "हाँ भेज दो", "active_abha_id": "91-4821-1034-5501"})
    assert r_confirm.status_code == 200
    assert r_confirm.json()["intent"] == "CONFIRM_ACTION"


def test_flexible_lookup_and_voice_husband_disambiguation(client: TestClient):
    """Flexible Rampur phrasings trigger disambiguation, and 'husband ka nam ramesh kumar' or 'ramesh' resolves it."""
    for phrase in (
        "rampur ki sunita devi ka record",
        "sunita devi rampur vali",
        "सुनीता देवी रामपुर वाली",
    ):
        res = client.post("/api/voice/process", json={"transcript": phrase})
        assert res.status_code == 200
        d = res.json()
        assert d["intent"] == "CLARIFY", f"Failed on {phrase}: {d}"
        assert len(d["disambiguation_candidates"]) == 2
        cids = [c["abha_id"] for c in d["disambiguation_candidates"]]

        # Reply with "husband ka nam ramesh kumar"
        r_full = client.post(
            "/api/voice/process",
            json={"transcript": "husband ka nam ramesh kumar", "candidate_abha_ids": cids},
        )
        assert r_full.status_code == 200
        assert r_full.json()["active_patient"]["abha_id"] == "91-4821-1034-5501"

        # Reply with just "ramesh"
        r_short = client.post(
            "/api/voice/process",
            json={"transcript": "ramesh", "candidate_abha_ids": cids},
        )
        assert r_short.status_code == 200
        assert r_short.json()["active_patient"]["abha_id"] == "91-4821-1034-5501"


def test_hinglish_clinical_extraction_and_high_risk(client: TestClient):
    """Mixed Hinglish utterance fills Anmol fields, speaks 'teesra mahina' (not 3wa), and flags anemia."""
    resp = client.post(
        "/api/voice/process",
        json={
            "transcript": "Teesra mahina chal raha hai, BP 120 by 80 normal hai, hemoglobin 9.2 aaya, 30 iron folic goli di, par ulti ki shikayat hai",
            "active_abha_id": "91-4821-1034-5501",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["intent"] == "LOG_VISIT"
    assert "teesra mahina" in data["spoken_reply"].lower()
    assert "3wa" not in data["spoken_reply"].lower()
    ext = data["extraction"]
    assert ext["gestational_month"] == 3
    assert ext["bp_systolic"] == 120
    assert ext["bp_diastolic"] == 80
    assert ext["hemoglobin_gdl"] == 9.2
    assert ext["ifa_tablets"] == 30
    assert "vomiting" in ext["symptoms"]
    assert any("Anemia" in a for a in data["high_risk_alerts"])
    assert data["can_commit"] is True


def test_phonetic_hindi_fraction_and_inline_edit(client: TestClient):
    """Phonetic 'himogolobin saadhe nau' parses as 9.5, and 'nahi 10.2 hai' patches only Hb."""
    r1 = client.post(
        "/api/voice/process",
        json={"transcript": "Teesra mahina himogolobin saadhe nau BP 120/80", "active_abha_id": "91-4821-1034-5501"},
    )
    assert r1.status_code == 200
    draft = r1.json()["extraction"]
    assert draft["hemoglobin_gdl"] == 9.5

    r2 = client.post(
        "/api/voice/process",
        json={
            "transcript": "Hemoglobin 9.5 nahi 10.2 hai",
            "active_abha_id": "91-4821-1034-5501",
            "current_draft": draft,
        },
    )
    assert r2.status_code == 200
    edited = r2.json()
    assert edited["intent"] == "EDIT_FIELD"
    assert edited["extraction"]["hemoglobin_gdl"] == 10.2
    assert edited["extraction"]["bp_systolic"] == 120
    assert edited["high_risk_alerts"] == []


def test_physiological_bounds_and_noise_retry(client: TestClient):
    """Misheard Hb 19.2 and 86dB noise are blocked from saving and trigger Hindi clarification."""
    typo = client.post(
        "/api/voice/process",
        json={"transcript": "Hemoglobin 19.2 aaya hai", "active_abha_id": "91-4821-1034-5501"},
    ).json()
    assert typo["intent"] == "CLARIFY"
    assert typo["can_commit"] is False
    assert "19.2" in typo["spoken_reply"]

    noisy = client.post(
        "/api/voice/process",
        json={"transcript": "shor", "noise_level_db": 86.0},
    ).json()
    assert noisy["intent"] == "NOISE_RETRY"
    assert "shor" in noisy["spoken_reply"].lower()


def test_voice_new_patient_one_shot_and_multi_turn(client: TestClient):
    """Random name + village auto-enrolls & speaks ABHA ID directly; repeated lookup pulls the saved card."""
    # Exact user test case in Devanagari: "सुनीता सेन गांव पालमपुर" must NOT match Rampur's Sunita Devis!
    sen = client.post(
        "/api/voice/process",
        json={"transcript": "सुनीता सेन गांव पालमपुर", "active_abha_id": "91-8190-4452-1180"},
    ).json()
    assert sen["intent"] == "CREATE_PATIENT"
    assert sen["active_patient"]["name"] == "Sunita Sen"
    assert sen["active_patient"]["village"] == "Palampur"
    assert sen["disambiguation_candidates"] == []

    # Direct random name + village spoken into mic (no button click, no "naya patient" prefix needed)
    direct = client.post(
        "/api/voice/process",
        json={"transcript": "Rani Kulkarni Nagpur"},
    ).json()
    assert direct["intent"] == "CREATE_PATIENT"
    assert direct["pending_new_patient"] is False
    assert direct["active_patient"]["name"] == "Rani Kulkarni"
    assert direct["active_patient"]["village"] == "Nagpur"
    abha_created = direct["active_patient"]["abha_id"]
    assert abha_created.startswith("91-")
    assert abha_created in direct["spoken_reply"]

    # Saying the same name + village later opens her existing ABHA card instead of duplicating
    reopen = client.post(
        "/api/voice/process",
        json={"transcript": "Rani Kulkarni Nagpur", "active_abha_id": "91-8190-4452-1180"},
    ).json()
    assert reopen["intent"] == "LOOKUP_PATIENT"
    assert reopen["active_patient"]["abha_id"] == abha_created

    # Explicit one-shot registration with full details
    res = client.post(
        "/api/voice/process",
        json={"transcript": "Naya patient Geeta Verma, umar 24, gaon Rampur, pati ka naam Mohan Verma"},
    )
    assert res.status_code == 200
    d = res.json()
    assert d["intent"] == "CREATE_PATIENT"
    assert d["active_patient"]["name"] == "Geeta Verma"
    assert d["active_patient"]["age"] == 24
    assert d["active_patient"]["village"] == "Rampur"
    assert d["active_patient"]["husband_name"] == "Mohan Verma"

    # Lookup with missing village asks for village, then finishes immediately once spoken
    miss = client.post("/api/voice/process", json={"transcript": "Pooja Deshmukh ka record kholo"}).json()
    assert miss["pending_new_patient"] is True
    assert miss["extraction"]["patient_name"] == "Pooja Deshmukh"

    done = client.post(
        "/api/voice/process",
        json={"transcript": "Wardha, umar 23", "pending_new_patient": True, "current_draft": miss["extraction"]},
    ).json()
    assert done["intent"] == "CREATE_PATIENT"
    assert done["active_patient"]["name"] == "Pooja Deshmukh"
    assert done["active_patient"]["village"] == "Wardha"
    assert done["active_patient"]["age"] == 23


def test_english_form_labels_devanagari_and_incremental_missing_fields(client: TestClient):
    """Exact Chrome Devanagari reading of English form fields + incremental speaking of missing fields."""
    # Exact utterance from screenshot where Chrome read English form labels in Devanagari
    full = client.post(
        "/api/voice/process",
        json={
            "transcript": "जेस्टेशनल मंथ 3 ब्लड प्रेशर 150 की 90 हीमोग्लोबिन 7 आईएफ ए टैबलेट्स 60 टीटी इंजेक्शन एक सिंप्टोम्स सिर चकराना",
            "active_abha_id": "91-4821-1034-5501",
        },
    ).json()
    assert full["intent"] == "LOG_VISIT"
    assert full["active_patient"]["name"] == "Sunita Devi"
    ext = full["extraction"]
    assert ext["gestational_month"] == 3
    assert ext["bp_systolic"] == 150
    assert ext["bp_diastolic"] == 90
    assert ext["hemoglobin_gdl"] == 7.0
    assert ext["ifa_tablets"] == 60
    assert ext["tt_injection"] is True
    assert "dizziness" in ext["symptoms"]

    # Turn 1: Partial dictation (Month 3 + Hb 9.2 only) -> identifies missing BP & IFA
    t1 = client.post(
        "/api/voice/process",
        json={"transcript": "Teesra mahina hemoglobin 9.2 aaya", "active_abha_id": "91-4821-1034-5501"},
    ).json()
    assert t1["extraction"]["gestational_month"] == 3
    assert t1["extraction"]["hemoglobin_gdl"] == 9.2
    assert "baaki hai" in t1["spoken_reply"].lower()

    # Turn 2: Speak ONLY missing fields -> preserves Month 3 & Hb 9.2 while merging BP 150/90, IFA 60, dizziness!
    t2 = client.post(
        "/api/voice/process",
        json={
            "transcript": "ब्लड प्रेशर 150 की 90 आईएफ ए टैबलेट्स 60 सिर चकराना",
            "active_abha_id": "91-4821-1034-5501",
            "current_draft": t1["extraction"],
        },
    ).json()
    m = t2["extraction"]
    assert m["gestational_month"] == 3
    assert m["hemoglobin_gdl"] == 9.2
    assert m["bp_systolic"] == 150
    assert m["bp_diastolic"] == 90
    assert m["ifa_tablets"] == 60
    assert "dizziness" in m["symptoms"]
    assert len(t2["high_risk_alerts"]) >= 2
    assert "referral" in t2["spoken_reply"].lower()

    # Speaking "दसवां महीना" parses Month 10 cleanly, and "हेडाचे की शिकायत है" adds headache without switching patient
    t3 = client.post(
        "/api/voice/process",
        json={"transcript": "दसवां महीना हेडाचे की शिकायत है", "active_abha_id": "91-4821-1034-5501", "current_draft": m},
    ).json()
    assert t3["intent"] == "LOG_VISIT"
    assert t3["extraction"]["gestational_month"] == 10
    assert "headache" in t3["extraction"]["symptoms"]
    assert t3["active_patient"]["name"] == "Sunita Devi"

    # Speaking age & gender directly with random name + village (Hindi & English)
    aged = client.post("/api/voice/process", json={"transcript": "Lina Devi umar 28 gaon Palampur female"}).json()
    assert aged["intent"] == "CREATE_PATIENT"
    assert aged["active_patient"]["name"] == "Lina Devi"
    assert aged["active_patient"]["age"] == 28
    assert aged["active_patient"]["gender"] == "Female"
    assert aged["active_patient"]["village"] == "Palampur"

    male_pat = client.post("/api/voice/process", json={"transcript": "रामू यादव उम्र 32 गांव रामपुर पुरुष"}).json()
    assert male_pat["intent"] == "CREATE_PATIENT"
    assert male_pat["active_patient"]["name"] == "Ramu Yadav"
    assert male_pat["active_patient"]["age"] == 32
    assert male_pat["active_patient"]["gender"] == "Male"
    assert male_pat["active_patient"]["village"] == "Rampur"

    aged_bare = client.post("/api/voice/process", json={"transcript": "Rani Sen 27 Wardha"}).json()
    assert aged_bare["intent"] == "CREATE_PATIENT"
    assert aged_bare["active_patient"]["name"] == "Rani Sen"
    assert aged_bare["active_patient"]["age"] == 27
    assert aged_bare["active_patient"]["village"] == "Wardha"


def test_commit_visit_and_download_referral_pdf(client: TestClient):
    """Saving a high-risk visit creates an ABHA entry, a PHC referral, and a valid ReportLab PDF."""
    commit_res = client.post(
        "/api/visits/commit",
        json={
            "abha_id": "91-4821-1034-5501",
            "extraction": {
                "gestational_month": 4,
                "bp_systolic": 144,
                "bp_diastolic": 92,
                "hemoglobin_gdl": 9.1,
                "ifa_tablets": 30,
                "symptoms": ["vomiting"],
            },
            "trigger_referral": True,
            "send_family_voice_note": True,
        },
    )
    assert commit_res.status_code == 200
    saved = commit_res.json()
    assert saved["high_risk_flag"] is True
    assert saved["referral_id"] is not None

    pdf_res = client.get(f"/api/referrals/{saved['referral_id']}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")


def test_placeholder_mongo_uri_falls_back_to_sqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Unedited .env.example placeholder MONGODB_URI cleanly falls back to SQLite."""
    from app.config import get_settings

    monkeypatch.setenv("DB_PATH", str(tmp_path / "fallback.db"))
    for raw in ("your_mongodb_atlas_uri_here", "mongodb+srv://u:<db_password>@cluster0.mongodb.net/"):
        monkeypatch.setenv("MONGODB_URI", raw)
        settings = get_settings()
        assert settings.mongodb_uri is None
        assert settings.cloud_llm_status["mongodb_configured"] is False


def test_mongostore_seed_and_crud_parity():
    """Verify MongoStore seeding, counter allocation, lookup, visit commit, and PDF rendering."""
    import re
    from pymongo import ReturnDocument
    from app.database import MongoStore
    from app.models import ClinicalExtraction, CommitVisitRequest, PatientCreateRequest
    from app.services.patient_service import commit_visit, create_patient, get_patient_visits, list_all_patients, search_patients_voice
    from app.services.referral_service import generate_referral_pdf, list_referrals

    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, key_or_list, direction=1):
            specs = [key_or_list] if isinstance(key_or_list, tuple) else ([(key_or_list, direction)] if isinstance(key_or_list, str) else list(key_or_list))
            for field, d in reversed(specs):
                self._docs.sort(key=lambda item: (item.get(field) is None, item.get(field) or ""), reverse=(d == -1))
            return self

        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def __init__(self):
            self.docs = []

        def create_index(self, *args, **kwargs):
            return "ok"

        def _match(self, doc, filt):
            for k, v in (filt or {}).items():
                if k == "$or":
                    if not any(self._match(doc, sub) for sub in v):
                        return False
                elif isinstance(v, dict):
                    val = doc.get(k)
                    if "$regex" in v:
                        flags = re.IGNORECASE if "i" in v.get("$options", "") else 0
                        if not val or not re.search(v["$regex"], str(val), flags):
                            return False
                    if "$in" in v and val not in v["$in"]:
                        return False
                elif doc.get(k) != v:
                    return False
            return True

        def _proj(self, doc, projection):
            out = dict(doc)
            if projection and projection.get("_id") == 0:
                out.pop("_id", None)
            return out

        def count_documents(self, filt=None, limit=0):
            n = sum(1 for d in self.docs if self._match(d, filt))
            return min(n, limit) if limit else n

        def find_one(self, filt=None, projection=None, sort=None):
            matches = [self._proj(d, projection) for d in self.docs if self._match(d, filt)]
            if sort and matches:
                matches = _FakeCursor(matches).sort(sort)._docs
            return matches[0] if matches else None

        def find(self, filt=None, projection=None):
            return _FakeCursor([self._proj(d, projection) for d in self.docs if self._match(d, filt)])

        def insert_one(self, doc):
            self.docs.append(dict(doc))

        def update_one(self, filt, update, upsert=False):
            found = next((d for d in self.docs if self._match(d, filt)), None)
            if found is None and upsert:
                found = dict(filt)
                for k, v in update.get("$setOnInsert", {}).items():
                    found.setdefault(k, v)
                for k, v in update.get("$max", {}).items():
                    found[k] = v
                self.docs.append(found)
            elif found is not None:
                for k, v in update.get("$max", {}).items():
                    found[k] = max(found.get(k, v), v)

        def find_one_and_update(self, filt, update, upsert=False, return_document=None):
            found = next((d for d in self.docs if self._match(d, filt)), None)
            if found is None and upsert:
                found = dict(filt)
                self.docs.append(found)
            for k, v in update.get("$inc", {}).items():
                found[k] = found.get(k, 0) + v
            return dict(found) if return_document == ReturnDocument.AFTER else dict(found)

    class _FakeDB:
        def __init__(self):
            self.patients = _FakeCollection()
            self.visits = _FakeCollection()
            self.referrals = _FakeCollection()
            self.counters = _FakeCollection()

    class _FakeClient:
        def __init__(self):
            self._dbs = {"ashascribe": _FakeDB()}

        def __getitem__(self, name):
            return self._dbs.setdefault(name, _FakeDB())

    store = MongoStore("mongodb+srv://user:pass@cluster0.example.net/ashascribe", "ashascribe", client=_FakeClient())
    store.ensure_initialized()

    seeded = list_all_patients(store)
    assert len(seeded) == 6
    assert len(list_referrals(store)) == 2
    assert len(search_patients_voice(store, name="Sunita Devi", village="Rampur")) == 2

    created = create_patient(store, PatientCreateRequest(name="Priya Nair", age=27, gender="Female", village="Palampur"))
    assert created.abha_id.startswith("91-")

    saved = commit_visit(
        store,
        CommitVisitRequest(
            abha_id=created.abha_id,
            extraction=ClinicalExtraction(gestational_month=7, bp_systolic=148, bp_diastolic=96, hemoglobin_gdl=8.9, ifa_tablets=60, symptoms=["dizziness"]),
            trigger_referral=True,
        ),
    )
    assert saved["visit_id"] == 6
    assert saved["referral_id"] == 3
    assert len(get_patient_visits(store, created.abha_id)) == 1
    assert len(list_referrals(store)) == 3
    pdf = generate_referral_pdf(store, 3)
    assert pdf and pdf.startswith(b"%PDF")
