# AshaScribe — Ambient Clinical Voice Copilot & ABHA Health Registry

**Scaler × Wispr Flow Hackathon (Build for Bharat — Healthcare Access Track)**

AshaScribe replaces hours of tedious evening typing on tiny 5-inch smartphones for India's **1 million+ ASHA and ANM frontline health workers**. Workers speak naturally in Hinglish/Hindi/regional accents during home visits, and AshaScribe auto-fills **Anmol / RCH digital registers**, evaluates **NHM high-risk maternal thresholds**, links every vital to a villager's **14-digit ABHA Unique Health ID** (eliminating lost physical paper prescriptions), dispatches **PHC doctor referral PDFs**, and sends **spoken vernacular dosage notes** to the family.

---

## Quick Start (One Command — No API Keys Required)

AshaScribe starts cleanly and shows the full interactive prototype **without any `.env` file or secret API keys** (powered by our built-in Hinglish/Dialect Clinical NLP Engine, browser Web Speech API, IndexedDB offline sync queue, and Hindi SpeechSynthesis).

### Run with Docker Compose (Recommended for Evaluation)

```bash
docker compose up --build
```

Then open **http://localhost:3000** in Chrome or Edge.

### Run Locally with Python (3.11+)

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 3000
```

Run automated tests:

```bash
pytest -v
```

---

## Environment Variables (`.env.example`)

All variables are **optional**. If unset, AshaScribe runs completely offline using its built-in clinical dialect extractor and clearly indicates `"Cloud AI key not set"` in the status bar.

| Variable | Purpose | Default / Behavior if Unset |
|---|---|---|
| `PORT` | HTTP server port | `3000` (auto-bound to `$PORT` on Vercel / cloud hosts) |
| `APP_ENV` | Environment label | `development` |
| `DB_PATH` | SQLite zero-key database file path | `./data/ashascribe.db` (uses `/tmp/ashascribe.db` on Vercel) |
| `MONGODB_URI` | Optional MongoDB Atlas SRV URI | Falls back automatically to zero-key SQLite |
| `MONGODB_DB` | MongoDB database name | `ashascribe` |
| `GEMINI_API_KEY` | Optional Gemini 2.0 Flash JSON extraction | Falls back to Built-in Offline Dialect Engine |
| `OPENAI_API_KEY` | Optional Whisper server transcription | Uses live Chrome Web Speech API (`hi-IN`) |
| `WISPR_API_KEY` | Optional Wispr Flow integration key | Uses live browser voice capture |

---

## Core Voice-First Features Built

1. **Zero-Paper ABHA Patient Registry:** Lookup villagers by spoken name, village, or 4-digit ABHA suffix (`"Sunita Devi ka record kholo"`), or enroll new villagers to mint a 14-digit ABHA ID.
2. **Duplicate Villager Disambiguation:** When two villagers share a name in the same village (e.g., *Sunita Devi* in *Rampur*), AshaScribe asks verbally for the husband's name before saving.
3. **Hinglish & Dialect Clinical Extraction:** Parses spoken Hindi ordinals (*"teesra mahina"* $\rightarrow$ `Month 3`), fractions (*"saadhe nau"* $\rightarrow$ `9.5`), phonetic spelling drift (*"himogolobin"*, *"lal goli"*), and mixed clinical slang.
4. **Physiological Guardrails & Voice Verification:** Rejects impossible misheard numbers (`Hb 19.2`) and asks aloud for clarification before touching the database; supports inline voice fixes (`"Hemoglobin 9.2 nahi 10.2 hai"`).
5. **NHM Antenatal High-Risk Triage + PDF Slips:** Automatically flags `Hb < 10.0 g/dL` or `BP >= 140/90` and generates an official downloadable **ReportLab ABDM Referral PDF** + **Spoken Hindi Family Medicine Voice Note**.
6. **Offline Dead-Zone Queue (`IndexedDB`):** Toggle `Offline (2G Dead Zone)` in the top bar to queue visits locally and auto-sync when connectivity returns.

---

## Architecture Overview

- **Frontend (`app/static/`):** Responsive Web & installable PWA (`index.html`, `styles.css`, `app.js`, `manifest.json`, `sw.js`) — automatically adapts between the **2-Column Web Portal** on desktops (`> 768px`) and a **thumb-friendly Mobile App UI** with bottom navigation (`<= 768px`), using WebRTC audio noise suppression, Web Speech API (`hi-IN`), Hindi SpeechSynthesis (`0.9x`), and `IndexedDB`.
- **Backend (`app/`):** FastAPI + **Dual Storage Layer** (cloud **MongoDB Atlas** when `MONGODB_URI` is configured, automatic **SQLite** zero-key fallback when unset) + ReportLab PDF generator + modular NLP pipeline (`app/nlp/lexicon.py`, `app/nlp/extractor.py`, `app/nlp/validator.py`).
- **Deployment (`Dockerfile`, `docker-compose.yml`, `vercel.json`):** Single lightweight Python container for `docker compose up` and zero-config serverless deployment on **Vercel**.
