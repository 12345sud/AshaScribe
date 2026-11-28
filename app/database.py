"""Dual storage backend (MongoDB Atlas + zero-key SQLite fallback) and realistic rural seed data."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import certifi
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument

from app.config import Settings

_SEED_PATIENTS: list[dict[str, Any]] = [
    {
        "abha_id": "91-4821-1034-5501",
        "name": "Sunita Devi",
        "age": 24,
        "gender": "Female",
        "village": "Rampur",
        "husband_name": "Ramesh Kumar",
        "phone": "+91-9826104821",
        "created_at": "2026-08-10T09:30:00",
    },
    {
        "abha_id": "91-7712-9044-2218",
        "name": "Sunita Devi",
        "age": 28,
        "gender": "Female",
        "village": "Rampur",
        "husband_name": "Suresh Yadav",
        "phone": "+91-9826107712",
        "created_at": "2026-08-18T11:15:00",
    },
    {
        "abha_id": "91-3309-8821-4012",
        "name": "Kavita Yadav",
        "age": 22,
        "gender": "Female",
        "village": "Sitapur",
        "husband_name": "Mahesh Yadav",
        "phone": "+91-9755203309",
        "created_at": "2026-07-22T10:00:00",
    },
    {
        "abha_id": "91-6044-1190-7731",
        "name": "Meena Kumari",
        "age": 26,
        "gender": "Female",
        "village": "Rampur",
        "husband_name": "Vijay Verma",
        "phone": "+91-9981306044",
        "created_at": "2026-09-02T14:20:00",
    },
    {
        "abha_id": "91-5528-3310-8942",
        "name": "Rekha Patidar",
        "age": 29,
        "gender": "Female",
        "village": "Wardha",
        "husband_name": "Sanjay Patidar",
        "phone": "+91-9425405528",
        "created_at": "2026-09-14T16:10:00",
    },
    {
        "abha_id": "91-8190-4452-1180",
        "name": "Anita Devi",
        "age": 25,
        "gender": "Female",
        "village": "Sitapur",
        "husband_name": "Dinesh Chauhan",
        "phone": "+91-9630508190",
        "created_at": "2026-09-20T08:45:00",
    },
]

_SEED_VISITS: list[dict[str, Any]] = [
    {
        "id": 1,
        "abha_id": "91-4821-1034-5501",
        "visit_date": "2026-10-12T10:30:00",
        "gestational_month": 2,
        "bp_systolic": 118,
        "bp_diastolic": 76,
        "hemoglobin_gdl": 9.8,
        "ifa_tablets": 30,
        "tt_injection": True,
        "weight_kg": 49.5,
        "symptoms": ["mild nausea"],
        "high_risk_flag": True,
        "risk_reasons": ["Moderate Anemia (Hb 9.8 g/dL < 10.0)"],
        "referral_sent": False,
        "family_voice_script": "Namaste Sunita ji ke parivar, 12 October ki jaanch mein BP 118/76 normal tha aur hemoglobin 9.8 tha. Roz ek lal iron goli khane ke baad leni hai.",
        "raw_transcript": "Sunita Devi doosra mahina BP 118/76 Hb 9.8 30 IFA goli TT laga",
        "synced_from_offline": False,
    },
    {
        "id": 2,
        "abha_id": "91-7712-9044-2218",
        "visit_date": "2026-10-18T11:20:00",
        "gestational_month": 5,
        "bp_systolic": 122,
        "bp_diastolic": 80,
        "hemoglobin_gdl": 11.4,
        "ifa_tablets": 30,
        "tt_injection": True,
        "weight_kg": 54.0,
        "symptoms": [],
        "high_risk_flag": False,
        "risk_reasons": [],
        "referral_sent": False,
        "family_voice_script": "Namaste Sunita ji (Suresh Yadav), 18 October ki jaanch bilkul normal hai. Hb 11.4 aur BP 122/80 hai.",
        "raw_transcript": "Sunita Devi Suresh Yadav paanchwa mahina BP 122/80 Hb 11.4",
        "synced_from_offline": False,
    },
    {
        "id": 3,
        "abha_id": "91-3309-8821-4012",
        "visit_date": "2026-10-25T09:45:00",
        "gestational_month": 6,
        "bp_systolic": 136,
        "bp_diastolic": 88,
        "hemoglobin_gdl": 8.6,
        "ifa_tablets": 60,
        "tt_injection": True,
        "weight_kg": 51.0,
        "symptoms": ["weakness", "dizziness"],
        "high_risk_flag": True,
        "risk_reasons": ["Moderate-Severe Anemia Risk (Hb 8.6 g/dL < 10.0)"],
        "referral_sent": True,
        "family_voice_script": "Namaste Kavita ji ke parivar, hemoglobin 8.6 kam hai. Doctor ko PHC Sitapur par jaldi dikhana zaroori hai. Roz do iron goli leni hai.",
        "raw_transcript": "Kavita Yadav chhatha mahina BP 136/88 Hb 8.6 kamzori aur chakkar",
        "synced_from_offline": False,
    },
    {
        "id": 4,
        "abha_id": "91-6044-1190-7731",
        "visit_date": "2026-11-04T15:00:00",
        "gestational_month": 8,
        "bp_systolic": 116,
        "bp_diastolic": 74,
        "hemoglobin_gdl": 11.2,
        "ifa_tablets": 30,
        "tt_injection": True,
        "weight_kg": 58.2,
        "symptoms": [],
        "high_risk_flag": False,
        "risk_reasons": [],
        "referral_sent": False,
        "family_voice_script": "Namaste Meena ji, aathwa mahina jaanch normal hai. BP 116/74, Hb 11.2.",
        "raw_transcript": "Meena Kumari aathwa mahina BP 116/74 Hb 11.2",
        "synced_from_offline": False,
    },
    {
        "id": 5,
        "abha_id": "91-8190-4452-1180",
        "visit_date": "2026-11-10T10:15:00",
        "gestational_month": 4,
        "bp_systolic": 146,
        "bp_diastolic": 94,
        "hemoglobin_gdl": 10.4,
        "ifa_tablets": 30,
        "tt_injection": False,
        "weight_kg": 55.0,
        "symptoms": ["headache", "swelling_edema"],
        "high_risk_flag": True,
        "risk_reasons": [
            "Gestational Hypertension Alert (BP 146/94 >= 140/90)",
            "Preeclampsia warning symptoms: headache, swelling_edema",
        ],
        "referral_sent": True,
        "family_voice_script": "Namaste Anita ji ke parivar, BP 146/94 zyada aaya hai aur sir dard wa sujan hai. Aaj hi PHC Sitapur doctor se milna zaroori hai.",
        "raw_transcript": "Anita Devi chautha mahina BP 146/94 Hb 10.4 sir dard aur paon mein sujan",
        "synced_from_offline": False,
    },
]

_SEED_REFERRALS: list[dict[str, Any]] = [
    {
        "id": 1,
        "visit_id": 3,
        "abha_id": "91-3309-8821-4012",
        "phc_name": "PHC Sitapur Maternal Unit",
        "urgency": "HIGH",
        "reason": "Moderate-Severe Anemia (Hb 8.6 g/dL)",
        "sms_payload": "ABHA 91-3309-8821-4012 | Kavita Yadav (W/o Mahesh Yadav), Sitapur | 6th Mo | BP 136/88, Hb 8.6 g/dL | Action: Priority Iron Sucrose / PHC Review.",
        "created_at": "2026-10-25T09:46:00",
    },
    {
        "id": 2,
        "visit_id": 5,
        "abha_id": "91-8190-4452-1180",
        "phc_name": "PHC Sitapur Maternal Unit",
        "urgency": "URGENT",
        "reason": "Gestational Hypertension (BP 146/94) + Edema",
        "sms_payload": "ABHA 91-8190-4452-1180 | Anita Devi (W/o Dinesh Chauhan), Sitapur | 4th Mo | BP 146/94, Hb 10.4 | Action: Immediate Preeclampsia Screening.",
        "created_at": "2026-11-10T10:16:00",
    },
]


class DataStore(Protocol):
    """Unified repository interface shared by SQLite fallback and MongoDB Atlas."""

    def ensure_initialized(self) -> None: ...
    def list_patient_docs(self) -> list[dict[str, Any]]: ...
    def get_patient_doc(self, abha_id: str) -> dict[str, Any] | None: ...
    def search_patient_docs(
        self,
        abha_id: str | None = None,
        name: str | None = None,
        village: str | None = None,
        husband_name: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def abha_exists(self, abha_id: str) -> bool: ...
    def insert_patient_doc(self, doc: dict[str, Any]) -> dict[str, Any]: ...
    def get_latest_visit_doc(self, abha_id: str) -> dict[str, Any] | None: ...
    def get_latest_visits_by_abha(self) -> dict[str, dict[str, Any]]: ...
    def list_visit_docs(self, abha_id: str) -> list[dict[str, Any]]: ...
    def insert_visit_doc(self, doc: dict[str, Any]) -> int: ...
    def insert_referral_doc(self, doc: dict[str, Any]) -> int: ...
    def list_referral_docs_joined(self) -> list[dict[str, Any]]: ...
    def get_referral_pdf_context(self, referral_id: int) -> dict[str, Any] | None: ...
    def close(self) -> None: ...
    def __enter__(self) -> DataStore: ...
    def __exit__(self, *args: object) -> None: ...


# ---------- SQLite Zero-Key Fallback Backend ----------


def get_connection(db_path: Path) -> sqlite3.Connection:
    """Open SQLite connection with row factory and foreign keys enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_database(db_path: Path) -> None:
    """Create schema tables if missing and seed initial rural ABHA records."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS patients (
                abha_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                age INTEGER NOT NULL,
                gender TEXT NOT NULL DEFAULT 'Female',
                village TEXT NOT NULL,
                husband_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                abha_id TEXT NOT NULL,
                visit_date TEXT NOT NULL,
                gestational_month INTEGER,
                bp_systolic INTEGER,
                bp_diastolic INTEGER,
                hemoglobin_gdl REAL,
                ifa_tablets INTEGER,
                tt_injection INTEGER NOT NULL DEFAULT 0,
                weight_kg REAL,
                symptoms_json TEXT NOT NULL DEFAULT '[]',
                high_risk_flag INTEGER NOT NULL DEFAULT 0,
                risk_reasons_json TEXT NOT NULL DEFAULT '[]',
                referral_sent INTEGER NOT NULL DEFAULT 0,
                family_voice_script TEXT,
                raw_transcript TEXT,
                synced_from_offline INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (abha_id) REFERENCES patients(abha_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                visit_id INTEGER NOT NULL,
                abha_id TEXT NOT NULL,
                phc_name TEXT NOT NULL,
                urgency TEXT NOT NULL,
                reason TEXT NOT NULL,
                sms_payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (visit_id) REFERENCES visits(id) ON DELETE CASCADE,
                FOREIGN KEY (abha_id) REFERENCES patients(abha_id) ON DELETE CASCADE
            );
            """
        )

        existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(patients)").fetchall()}
        if "gender" not in existing_cols:
            conn.execute("ALTER TABLE patients ADD COLUMN gender TEXT NOT NULL DEFAULT 'Female';")

        existing = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        if existing == 0:
            _seed_data(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_data(conn: sqlite3.Connection) -> None:
    """Seed six realistic rural patients, five visits, and two high-risk referrals."""
    conn.executemany(
        "INSERT INTO patients (abha_id, name, age, gender, village, husband_name, phone, created_at) "
        "VALUES (:abha_id, :name, :age, :gender, :village, :husband_name, :phone, :created_at)",
        _SEED_PATIENTS,
    )

    visit_rows = [
        (
            v["id"],
            v["abha_id"],
            v["visit_date"],
            v["gestational_month"],
            v["bp_systolic"],
            v["bp_diastolic"],
            v["hemoglobin_gdl"],
            v["ifa_tablets"],
            1 if v["tt_injection"] else 0,
            v["weight_kg"],
            json.dumps(v["symptoms"]),
            1 if v["high_risk_flag"] else 0,
            json.dumps(v["risk_reasons"]),
            1 if v["referral_sent"] else 0,
            v["family_voice_script"],
            v["raw_transcript"],
            1 if v["synced_from_offline"] else 0,
        )
        for v in _SEED_VISITS
    ]
    conn.executemany(
        """
        INSERT INTO visits (
            id, abha_id, visit_date, gestational_month, bp_systolic, bp_diastolic,
            hemoglobin_gdl, ifa_tablets, tt_injection, weight_kg, symptoms_json,
            high_risk_flag, risk_reasons_json, referral_sent, family_voice_script,
            raw_transcript, synced_from_offline
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        visit_rows,
    )

    conn.executemany(
        """
        INSERT INTO referrals (id, visit_id, abha_id, phc_name, urgency, reason, sms_payload, created_at)
        VALUES (:id, :visit_id, :abha_id, :phc_name, :urgency, :reason, :sms_payload, :created_at)
        """,
        _SEED_REFERRALS,
    )


def _normalize_sqlite_visit(row: sqlite3.Row) -> dict[str, Any]:
    """Convert SQLite visit row columns into canonical normalized Python dict."""
    d = dict(row)
    return {
        "id": int(d["id"]),
        "abha_id": d["abha_id"],
        "visit_date": d["visit_date"],
        "gestational_month": d["gestational_month"],
        "bp_systolic": d["bp_systolic"],
        "bp_diastolic": d["bp_diastolic"],
        "hemoglobin_gdl": d["hemoglobin_gdl"],
        "ifa_tablets": d["ifa_tablets"],
        "tt_injection": bool(d["tt_injection"]),
        "weight_kg": d["weight_kg"],
        "symptoms": json.loads(d["symptoms_json"] or "[]"),
        "high_risk_flag": bool(d["high_risk_flag"]),
        "risk_reasons": json.loads(d["risk_reasons_json"] or "[]"),
        "referral_sent": bool(d["referral_sent"]),
        "family_voice_script": d["family_voice_script"],
        "raw_transcript": d["raw_transcript"],
        "synced_from_offline": bool(d["synced_from_offline"]),
    }


class SQLiteStore:
    """Local zero-key SQLite storage implementation."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.ensure_initialized()
            self._conn = get_connection(self.db_path)
        return self._conn

    def ensure_initialized(self) -> None:
        conn = get_connection(self.db_path)
        try:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='patients'"
            ).fetchone()
            has_rows = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] if has_table else 0
        finally:
            conn.close()
        if not has_table or has_rows == 0:
            init_database(self.db_path)

    def list_patient_docs(self) -> list[dict[str, Any]]:
        rows = self._get_conn().execute("SELECT * FROM patients ORDER BY name ASC, village ASC").fetchall()
        return [dict(r) for r in rows]

    def get_patient_doc(self, abha_id: str) -> dict[str, Any] | None:
        clean = abha_id.strip()
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM patients WHERE abha_id = ?", (clean,)).fetchone()
        if not row and len(clean) == 4 and clean.isdigit():
            row = conn.execute("SELECT * FROM patients WHERE abha_id LIKE ?", (f"%{clean}%",)).fetchone()
        return dict(row) if row else None

    def search_patient_docs(
        self,
        abha_id: str | None = None,
        name: str | None = None,
        village: str | None = None,
        husband_name: str | None = None,
    ) -> list[dict[str, Any]]:
        conn = self._get_conn()
        if abha_id:
            clean = abha_id.strip()
            rows = conn.execute(
                "SELECT * FROM patients WHERE abha_id = ? OR abha_id LIKE ? ORDER BY name ASC",
                (clean, f"%{clean}%"),
            ).fetchall()
            if rows:
                return [dict(r) for r in rows]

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
        return [dict(r) for r in rows]

    def abha_exists(self, abha_id: str) -> bool:
        return self._get_conn().execute("SELECT 1 FROM patients WHERE abha_id = ?", (abha_id,)).fetchone() is not None

    def insert_patient_doc(self, doc: dict[str, Any]) -> dict[str, Any]:
        conn = self._get_conn()
        conn.execute(
            "INSERT INTO patients (abha_id, name, age, gender, village, husband_name, phone, created_at) "
            "VALUES (:abha_id, :name, :age, :gender, :village, :husband_name, :phone, :created_at)",
            doc,
        )
        conn.commit()
        row = conn.execute("SELECT * FROM patients WHERE abha_id = ?", (doc["abha_id"],)).fetchone()
        return dict(row)

    def get_latest_visit_doc(self, abha_id: str) -> dict[str, Any] | None:
        row = self._get_conn().execute(
            "SELECT * FROM visits WHERE abha_id = ? ORDER BY visit_date DESC, id DESC LIMIT 1",
            (abha_id,),
        ).fetchone()
        return _normalize_sqlite_visit(row) if row else None

    def get_latest_visits_by_abha(self) -> dict[str, dict[str, Any]]:
        rows = self._get_conn().execute("SELECT * FROM visits ORDER BY visit_date DESC, id DESC").fetchall()
        latest: dict[str, dict[str, Any]] = {}
        for r in rows:
            aid = r["abha_id"]
            if aid not in latest:
                latest[aid] = _normalize_sqlite_visit(r)
        return latest

    def list_visit_docs(self, abha_id: str) -> list[dict[str, Any]]:
        rows = self._get_conn().execute(
            "SELECT * FROM visits WHERE abha_id = ? ORDER BY visit_date DESC, id DESC",
            (abha_id,),
        ).fetchall()
        return [_normalize_sqlite_visit(r) for r in rows]

    def insert_visit_doc(self, doc: dict[str, Any]) -> int:
        conn = self._get_conn()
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
                doc["abha_id"],
                doc["visit_date"],
                doc.get("gestational_month"),
                doc.get("bp_systolic"),
                doc.get("bp_diastolic"),
                doc.get("hemoglobin_gdl"),
                doc.get("ifa_tablets"),
                1 if doc.get("tt_injection") else 0,
                doc.get("weight_kg"),
                json.dumps(doc.get("symptoms", [])),
                1 if doc.get("high_risk_flag") else 0,
                json.dumps(doc.get("risk_reasons", [])),
                1 if doc.get("referral_sent") else 0,
                doc.get("family_voice_script"),
                doc.get("raw_transcript"),
                1 if doc.get("synced_from_offline") else 0,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)

    def insert_referral_doc(self, doc: dict[str, Any]) -> int:
        conn = self._get_conn()
        cur = conn.execute(
            """
            INSERT INTO referrals (visit_id, abha_id, phc_name, urgency, reason, sms_payload, created_at)
            VALUES (:visit_id, :abha_id, :phc_name, :urgency, :reason, :sms_payload, :created_at)
            """,
            doc,
        )
        conn.commit()
        return int(cur.lastrowid)

    def list_referral_docs_joined(self) -> list[dict[str, Any]]:
        rows = self._get_conn().execute(
            """
            SELECT r.*, p.name AS patient_name, p.village, p.age, p.husband_name, p.phone
            FROM referrals r
            JOIN patients p ON p.abha_id = r.abha_id
            ORDER BY r.id DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_referral_pdf_context(self, referral_id: int) -> dict[str, Any] | None:
        row = self._get_conn().execute(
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
        d = dict(row)
        d["symptoms"] = json.loads(d.pop("symptoms_json", "[]") or "[]")
        d["tt_injection"] = bool(d.get("tt_injection"))
        return d

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> SQLiteStore:
        self.ensure_initialized()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


# ---------- MongoDB Atlas Persistence Backend ----------

_MONGO_CLIENTS: dict[str, MongoClient] = {}
_MONGO_INITIALIZED: set[tuple[str, str]] = set()


def _resolve_mongo_db_name(uri: str, fallback_db: str) -> str:
    """Honor explicit database name in URI path if provided, else fallback setting."""
    try:
        path = urlsplit(uri).path.strip("/")
        if path:
            return path.split("/", 1)[0]
    except Exception:
        pass
    return fallback_db or "ashascribe"


def _get_mongo_client(uri: str) -> MongoClient:
    """Return a cached pooled MongoClient configured safely for Atlas TLS or local Mongo."""
    client = _MONGO_CLIENTS.get(uri)
    if client is None:
        kwargs: dict[str, Any] = {
            "serverSelectionTimeoutMS": 8000,
            "connectTimeoutMS": 8000,
        }
        low = uri.lower()
        if low.startswith("mongodb+srv://") or "tls=true" in low or "ssl=true" in low:
            kwargs["tlsCAFile"] = certifi.where()
        client = MongoClient(uri, **kwargs)
        _MONGO_CLIENTS[uri] = client
    return client


class MongoStore:
    """Cloud MongoDB Atlas storage across patients, visits, and referrals collections."""

    def __init__(self, uri: str, db_name: str = "ashascribe", client: MongoClient | None = None) -> None:
        self.uri = uri
        self.db_name = _resolve_mongo_db_name(uri, db_name)
        self._client = client if client is not None else _get_mongo_client(uri)
        self._custom_client = client is not None
        self.db = self._client[self.db_name]

    def ensure_initialized(self) -> None:
        key = (self.uri, self.db_name)
        if not self._custom_client and key in _MONGO_INITIALIZED:
            return

        self.db.patients.create_index("abha_id", unique=True)
        self.db.visits.create_index("id", unique=True)
        self.db.visits.create_index([("abha_id", ASCENDING), ("visit_date", DESCENDING), ("id", DESCENDING)])
        self.db.referrals.create_index("id", unique=True)

        if self.db.patients.count_documents({}, limit=1) == 0:
            for p in _SEED_PATIENTS:
                self.db.patients.update_one({"abha_id": p["abha_id"]}, {"$setOnInsert": dict(p)}, upsert=True)
            for v in _SEED_VISITS:
                self.db.visits.update_one({"id": v["id"]}, {"$setOnInsert": dict(v)}, upsert=True)
            for r in _SEED_REFERRALS:
                self.db.referrals.update_one({"id": r["id"]}, {"$setOnInsert": dict(r)}, upsert=True)

        self._sync_counter_floor("visits", self.db.visits)
        self._sync_counter_floor("referrals", self.db.referrals)

        if not self._custom_client:
            _MONGO_INITIALIZED.add(key)

    def _sync_counter_floor(self, name: str, collection: Any) -> None:
        top = collection.find_one({}, {"_id": 0, "id": 1}, sort=[("id", DESCENDING)])
        floor_id = int(top["id"]) if top and "id" in top else 0
        self.db.counters.update_one({"_id": name}, {"$max": {"seq": floor_id}}, upsert=True)

    def _next_seq(self, name: str) -> int:
        res = self.db.counters.find_one_and_update(
            {"_id": name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return int(res["seq"])

    def list_patient_docs(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return list(
            self.db.patients.find({}, {"_id": 0}).sort([("name", ASCENDING), ("village", ASCENDING)])
        )

    def get_patient_doc(self, abha_id: str) -> dict[str, Any] | None:
        self.ensure_initialized()
        clean = abha_id.strip()
        doc = self.db.patients.find_one({"abha_id": clean}, {"_id": 0})
        if not doc and len(clean) == 4 and clean.isdigit():
            doc = self.db.patients.find_one({"abha_id": {"$regex": re.escape(clean)}}, {"_id": 0})
        return doc

    def search_patient_docs(
        self,
        abha_id: str | None = None,
        name: str | None = None,
        village: str | None = None,
        husband_name: str | None = None,
    ) -> list[dict[str, Any]]:
        self.ensure_initialized()
        if abha_id:
            clean = abha_id.strip()
            found = list(
                self.db.patients.find(
                    {"$or": [{"abha_id": clean}, {"abha_id": {"$regex": re.escape(clean)}}]},
                    {"_id": 0},
                ).sort("name", ASCENDING)
            )
            if found:
                return found

        filt: dict[str, Any] = {}
        if name:
            filt["name"] = {"$regex": re.escape(name.strip()), "$options": "i"}
        if village:
            filt["village"] = {"$regex": re.escape(village.strip()), "$options": "i"}
        if husband_name:
            filt["husband_name"] = {"$regex": re.escape(husband_name.strip()), "$options": "i"}
        if not filt:
            return []

        return list(self.db.patients.find(filt, {"_id": 0}).sort("name", ASCENDING))

    def abha_exists(self, abha_id: str) -> bool:
        self.ensure_initialized()
        return self.db.patients.find_one({"abha_id": abha_id}, {"_id": 1}) is not None

    def insert_patient_doc(self, doc: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        payload = dict(doc)
        self.db.patients.insert_one(payload)
        payload.pop("_id", None)
        return payload

    def get_latest_visit_doc(self, abha_id: str) -> dict[str, Any] | None:
        self.ensure_initialized()
        return self.db.visits.find_one(
            {"abha_id": abha_id},
            {"_id": 0},
            sort=[("visit_date", DESCENDING), ("id", DESCENDING)],
        )

    def get_latest_visits_by_abha(self) -> dict[str, dict[str, Any]]:
        self.ensure_initialized()
        cursor = self.db.visits.find({}, {"_id": 0}).sort([("visit_date", DESCENDING), ("id", DESCENDING)])
        latest: dict[str, dict[str, Any]] = {}
        for v in cursor:
            aid = v["abha_id"]
            if aid not in latest:
                latest[aid] = v
        return latest

    def list_visit_docs(self, abha_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return list(
            self.db.visits.find({"abha_id": abha_id}, {"_id": 0}).sort([("visit_date", DESCENDING), ("id", DESCENDING)])
        )

    def insert_visit_doc(self, doc: dict[str, Any]) -> int:
        self.ensure_initialized()
        visit_id = self._next_seq("visits")
        payload = {
            "id": visit_id,
            "abha_id": doc["abha_id"],
            "visit_date": doc["visit_date"],
            "gestational_month": doc.get("gestational_month"),
            "bp_systolic": doc.get("bp_systolic"),
            "bp_diastolic": doc.get("bp_diastolic"),
            "hemoglobin_gdl": doc.get("hemoglobin_gdl"),
            "ifa_tablets": doc.get("ifa_tablets"),
            "tt_injection": bool(doc.get("tt_injection")),
            "weight_kg": doc.get("weight_kg"),
            "symptoms": list(doc.get("symptoms", [])),
            "high_risk_flag": bool(doc.get("high_risk_flag")),
            "risk_reasons": list(doc.get("risk_reasons", [])),
            "referral_sent": bool(doc.get("referral_sent")),
            "family_voice_script": doc.get("family_voice_script"),
            "raw_transcript": doc.get("raw_transcript"),
            "synced_from_offline": bool(doc.get("synced_from_offline")),
        }
        self.db.visits.insert_one(payload)
        return visit_id

    def insert_referral_doc(self, doc: dict[str, Any]) -> int:
        self.ensure_initialized()
        ref_id = self._next_seq("referrals")
        payload = {"id": ref_id, **doc}
        self.db.referrals.insert_one(payload)
        return ref_id

    def list_referral_docs_joined(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        refs = list(self.db.referrals.find({}, {"_id": 0}).sort("id", DESCENDING))
        if not refs:
            return []
        abhas = list({r["abha_id"] for r in refs})
        patients_by_id = {
            p["abha_id"]: p
            for p in self.db.patients.find({"abha_id": {"$in": abhas}}, {"_id": 0})
        }
        joined: list[dict[str, Any]] = []
        for r in refs:
            p = patients_by_id.get(r["abha_id"])
            if not p:
                continue
            joined.append(
                {
                    **r,
                    "patient_name": p["name"],
                    "village": p["village"],
                    "age": p["age"],
                    "husband_name": p.get("husband_name", ""),
                    "phone": p.get("phone", ""),
                }
            )
        return joined

    def get_referral_pdf_context(self, referral_id: int) -> dict[str, Any] | None:
        self.ensure_initialized()
        ref = self.db.referrals.find_one({"id": referral_id}, {"_id": 0})
        if not ref:
            return None
        pat = self.db.patients.find_one({"abha_id": ref["abha_id"]}, {"_id": 0})
        vis = self.db.visits.find_one({"id": ref["visit_id"]}, {"_id": 0})
        if not pat or not vis:
            return None
        return {
            **ref,
            "patient_name": pat["name"],
            "age": pat["age"],
            "gender": pat.get("gender") or "Female",
            "village": pat["village"],
            "husband_name": pat.get("husband_name", ""),
            "phone": pat.get("phone", ""),
            "gestational_month": vis.get("gestational_month"),
            "bp_systolic": vis.get("bp_systolic"),
            "bp_diastolic": vis.get("bp_diastolic"),
            "hemoglobin_gdl": vis.get("hemoglobin_gdl"),
            "ifa_tablets": vis.get("ifa_tablets"),
            "tt_injection": bool(vis.get("tt_injection")),
            "weight_kg": vis.get("weight_kg"),
            "symptoms": vis.get("symptoms", []),
        }

    def close(self) -> None:
        # Cached MongoClient instances stay pooled across requests.
        return None

    def __enter__(self) -> MongoStore:
        self.ensure_initialized()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def get_store(settings: Settings) -> SQLiteStore | MongoStore:
    """Select MongoDB Atlas when MONGODB_URI is configured, else automatic SQLite fallback."""
    if settings.mongodb_uri:
        return MongoStore(settings.mongodb_uri, settings.mongodb_db)
    return SQLiteStore(settings.db_path)
