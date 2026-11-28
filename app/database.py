"""SQLite persistence and realistic rural seed data for AshaScribe."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path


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
    """Seed six realistic rural patients (including duplicate Rampur name for disambiguation demo)."""
    patients = [
        ("91-4821-1034-5501", "Sunita Devi", 24, "Rampur", "Ramesh Kumar", "+91-9826104821", "2026-08-10T09:30:00"),
        ("91-7712-9044-2218", "Sunita Devi", 28, "Rampur", "Suresh Yadav", "+91-9826107712", "2026-08-18T11:15:00"),
        ("91-3309-8821-4012", "Kavita Yadav", 22, "Sitapur", "Mahesh Yadav", "+91-9755203309", "2026-07-22T10:00:00"),
        ("91-6044-1190-7731", "Meena Kumari", 26, "Rampur", "Vijay Verma", "+91-9981306044", "2026-09-02T14:20:00"),
        ("91-5528-3310-8942", "Rekha Patidar", 29, "Wardha", "Sanjay Patidar", "+91-9425405528", "2026-09-14T16:10:00"),
        ("91-8190-4452-1180", "Anita Devi", 25, "Sitapur", "Dinesh Chauhan", "+91-9630508190", "2026-09-20T08:45:00"),
    ]
    conn.executemany(
        "INSERT INTO patients (abha_id, name, age, village, husband_name, phone, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        patients,
    )

    visits = [
        (
            "91-4821-1034-5501",
            "2026-10-12T10:30:00",
            2,
            118,
            76,
            9.8,
            30,
            1,
            49.5,
            json.dumps(["mild nausea"]),
            1,
            json.dumps(["Moderate Anemia (Hb 9.8 g/dL < 10.0)"]),
            0,
            "Namaste Sunita ji ke parivar, 12 October ki jaanch mein BP 118/76 normal tha aur hemoglobin 9.8 tha. Roz ek lal iron goli khane ke baad leni hai.",
            "Sunita Devi doosra mahina BP 118/76 Hb 9.8 30 IFA goli TT laga",
            0,
        ),
        (
            "91-7712-9044-2218",
            "2026-10-18T11:20:00",
            5,
            122,
            80,
            11.4,
            30,
            1,
            54.0,
            json.dumps([]),
            0,
            json.dumps([]),
            0,
            "Namaste Sunita ji (Suresh Yadav), 18 October ki jaanch bilkul normal hai. Hb 11.4 aur BP 122/80 hai.",
            "Sunita Devi Suresh Yadav paanchwa mahina BP 122/80 Hb 11.4",
            0,
        ),
        (
            "91-3309-8821-4012",
            "2026-10-25T09:45:00",
            6,
            136,
            88,
            8.6,
            60,
            1,
            51.0,
            json.dumps(["weakness", "dizziness"]),
            1,
            json.dumps(["Moderate-Severe Anemia Risk (Hb 8.6 g/dL < 10.0)"]),
            1,
            "Namaste Kavita ji ke parivar, hemoglobin 8.6 kam hai. Doctor ko PHC Sitapur par jaldi dikhana zaroori hai. Roz do iron goli leni hai.",
            "Kavita Yadav chhatha mahina BP 136/88 Hb 8.6 kamzori aur chakkar",
            0,
        ),
        (
            "91-6044-1190-7731",
            "2026-11-04T15:00:00",
            8,
            116,
            74,
            11.2,
            30,
            1,
            58.2,
            json.dumps([]),
            0,
            json.dumps([]),
            0,
            "Namaste Meena ji, aathwa mahina jaanch normal hai. BP 116/74, Hb 11.2.",
            "Meena Kumari aathwa mahina BP 116/74 Hb 11.2",
            0,
        ),
        (
            "91-8190-4452-1180",
            "2026-11-10T10:15:00",
            4,
            146,
            94,
            10.4,
            30,
            0,
            55.0,
            json.dumps(["headache", "swelling_edema"]),
            1,
            json.dumps(["Gestational Hypertension Alert (BP 146/94 >= 140/90)", "Preeclampsia warning symptoms: headache, swelling_edema"]),
            1,
            "Namaste Anita ji ke parivar, BP 146/94 zyada aaya hai aur sir dard wa sujan hai. Aaj hi PHC Sitapur doctor se milna zaroori hai.",
            "Anita Devi chautha mahina BP 146/94 Hb 10.4 sir dard aur paon mein sujan",
            0,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO visits (
            abha_id, visit_date, gestational_month, bp_systolic, bp_diastolic,
            hemoglobin_gdl, ifa_tablets, tt_injection, weight_kg, symptoms_json,
            high_risk_flag, risk_reasons_json, referral_sent, family_voice_script,
            raw_transcript, synced_from_offline
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        visits,
    )

    conn.execute(
        """
        INSERT INTO referrals (visit_id, abha_id, phc_name, urgency, reason, sms_payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            3,
            "91-3309-8821-4012",
            "PHC Sitapur Maternal Unit",
            "HIGH",
            "Moderate-Severe Anemia (Hb 8.6 g/dL)",
            "ABHA 91-3309-8821-4012 | Kavita Yadav (W/o Mahesh Yadav), Sitapur | 6th Mo | BP 136/88, Hb 8.6 g/dL | Action: Priority Iron Sucrose / PHC Review.",
            "2026-10-25T09:46:00",
        ),
    )
    conn.execute(
        """
        INSERT INTO referrals (visit_id, abha_id, phc_name, urgency, reason, sms_payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            5,
            "91-8190-4452-1180",
            "PHC Sitapur Maternal Unit",
            "URGENT",
            "Gestational Hypertension (BP 146/94) + Edema",
            "ABHA 91-8190-4452-1180 | Anita Devi (W/o Dinesh Chauhan), Sitapur | 4th Mo | BP 146/94, Hb 10.4 | Action: Immediate Preeclampsia Screening.",
            "2026-11-10T10:16:00",
        ),
    )
