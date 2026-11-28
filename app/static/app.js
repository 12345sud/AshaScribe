// AshaScribe Mobile App Client: Web Speech API + WebRTC Noise Filter + IndexedDB Offline Sync + Hindi TTS

const state = {
  activePatient: null,
  disambiguationCandidates: [],
  pendingNewPatient: false,
  draft: null,
  highRiskAlerts: [],
  offlineMode: false,
  isListening: false,
  recognition: null,
  mediaStream: null,
  silenceTimer: null,
  pendingTranscript: "",
  pendingConfidence: 0.92,
  greetingSpoken: false,
  lastSpokenReply: "Namaste Didi! Mic dabayein aur patient ka naam, umar, gaon aur gender boliye.",
  runtimeGeminiKey: sessionStorage.getItem("ashascribe_gemini_key") || "",
  allPatients: [],
  referrals: [],
};

// ---------- IndexedDB Offline Sync Queue (Patients + Visits) ----------
const DB_NAME = "ashascribe_offline_db";
const DB_VERSION = 2;
const STORE_NAME = "pending_visits";
const PATIENT_STORE_NAME = "pending_patients";

function openOfflineDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE_NAME)) {
        req.result.createObjectStore(STORE_NAME, { keyPath: "local_id", autoIncrement: true });
      }
      if (!req.result.objectStoreNames.contains(PATIENT_STORE_NAME)) {
        req.result.createObjectStore(PATIENT_STORE_NAME, { keyPath: "abha_id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function queueOfflinePatient(patientObj) {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PATIENT_STORE_NAME, "readwrite");
    tx.objectStore(PATIENT_STORE_NAME).put(patientObj);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function getPendingOfflinePatients() {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PATIENT_STORE_NAME, "readonly");
    const req = tx.objectStore(PATIENT_STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function deleteOfflinePatient(tempAbhaId) {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PATIENT_STORE_NAME, "readwrite");
    tx.objectStore(PATIENT_STORE_NAME).delete(tempAbhaId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function queueOfflineVisit(payload) {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).add({ ...payload, offline_recorded_at: new Date().toISOString() });
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function getPendingOfflineVisits() {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function deleteOfflineVisit(localId) {
  const db = await openOfflineDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(localId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function refreshPendingBadge() {
  const [patients, visits] = await Promise.all([getPendingOfflinePatients(), getPendingOfflineVisits()]);
  const total = patients.length + visits.length;
  const btn = document.getElementById("sync-now-btn");
  document.getElementById("pending-count").textContent = total;
  btn.classList.toggle("hidden", total === 0);
}

async function syncPendingVisits() {
  const [pendingPatients, pendingVisits] = await Promise.all([
    getPendingOfflinePatients(),
    getPendingOfflineVisits(),
  ]);
  if (!pendingPatients.length && !pendingVisits.length) return;

  let syncedCount = 0;
  const offlineIdMap = {};

  for (const np of pendingPatients) {
    try {
      const pRes = await fetch("/api/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: np.name,
          age: np.age || 25,
          gender: np.gender || "Female",
          village: np.village,
          husband_name: np.husband_name || "",
          phone: np.phone || "+91-9876543210",
        }),
      });
      if (!pRes.ok) break;
      const created = (await pRes.json()).patient;
      offlineIdMap[np.abha_id] = created.abha_id;
      if (state.activePatient && state.activePatient.abha_id === np.abha_id) {
        state.activePatient = created;
      }
      await deleteOfflinePatient(np.abha_id);
      syncedCount += 1;
    } catch {
      break;
    }
  }

  for (const item of pendingVisits) {
    try {
      let targetAbhaId = item.abha_id;
      if (offlineIdMap[targetAbhaId]) {
        targetAbhaId = offlineIdMap[targetAbhaId];
      } else if (item.offline_new_patient || String(targetAbhaId).startsWith("OFFLINE-")) {
        const np = item.offline_new_patient;
        if (np) {
          const pRes = await fetch("/api/patients", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              name: np.name,
              age: np.age || 25,
              gender: np.gender || "Female",
              village: np.village,
              husband_name: np.husband_name || "",
              phone: np.phone || "+91-9876543210",
            }),
          });
          if (!pRes.ok) break;
          const created = (await pRes.json()).patient;
          offlineIdMap[item.abha_id] = created.abha_id;
          targetAbhaId = created.abha_id;
          if (state.activePatient && state.activePatient.abha_id === item.abha_id) {
            state.activePatient = created;
          }
          await deleteOfflinePatient(item.abha_id);
        }
      }

      const commitPayload = { ...item, abha_id: targetAbhaId, synced_from_offline: true };
      delete commitPayload.offline_new_patient;
      delete commitPayload.local_id;

      const res = await fetch("/api/visits/commit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(commitPayload),
      });
      if (res.ok) {
        await deleteOfflineVisit(item.local_id);
        syncedCount += 1;
      }
    } catch {
      break;
    }
  }

  await refreshPendingBadge();
  if (syncedCount > 0) {
    await loadPatients();
    if (state.activePatient) await selectPatient(state.activePatient, false);
    await loadReferrals();
    speakHindi(`${syncedCount} offline record cloud ABHA database mein sync ho gaya hai.`);
  }
}

// ---------- Hindi / Regional Text-to-Speech (0.9x Warm Clarity & Natural Phonetics) ----------
function formatForHindiTTS(text) {
  let out = text;
  out = out.replace(/(\d{2,3})\s*(?:\/|by)\s*(\d{2,3})/gi, "$1 बटा $2");
  out = out.replace(/\b(\d{2})-(\d{4})-(\d{4})-(\d{4})\b/g, "$1, $2, $3, $4");

  const phoneticMap = [
    [/\bMic\b/gi, "माइक"],
    [/\brange\b/gi, "रेंज"],
    [/\bnormal\b/gi, "नॉर्मल"],
    [/\bpatient\b/gi, "पेशेंट"],
    [/\brecord\b/gi, "रिकॉर्ड"],
    [/\breport\b/gi, "रिपोर्ट"],
    [/\bhemoglobin\b/gi, "हीमोग्लोबिन"],
    [/\bHb\b/g, "हीमोग्लोबिन"],
    [/\bBP\b/g, "बीपी"],
    [/\bABHA\b/gi, "आभा"],
    [/\bID\b/g, "आई डी"],
    [/\bPHC\b/g, "पी एच सी"],
    [/\bdoctor\b/gi, "डॉक्टर"],
    [/\breferral slip\b/gi, "रेफरल स्लिप"],
    [/\breferral\b/gi, "रेफरल"],
    [/\btablets?\b/gi, "टैबलेट"],
    [/\biron\b/gi, "आयरन"],
    [/\bsave\b/gi, "सेव"],
    [/\boffline\b/gi, "ऑफलाइन"],
    [/\bcloud\b/gi, "क्लाउड"],
    [/\bdatabase\b/gi, "डेटाबेस"],
    [/\bsync\b/gi, "सिंक"],
    [/\bvoice note\b/gi, "वॉइस नोट"],
    [/\bOctober\b/gi, "अक्टूबर"],
    [/\bNovember\b/gi, "नवंबर"],
    [/\bDecember\b/gi, "दिसंबर"],
    [/\bpehla\b|\b1wa\b/gi, "पहला"],
    [/\bdoosra\b|\b2wa\b/gi, "दूसरा"],
    [/\bteesra\b|\b3wa\b/gi, "तीसरा"],
    [/\bchautha\b|\b4wa\b/gi, "चौथा"],
    [/\bpaanchwa\b|\b5wa\b/gi, "पाँचवा"],
    [/\bchhatha\b|\b6wa\b/gi, "छठा"],
    [/\bsaatwa\b|\b7wa\b/gi, "सातवाँ"],
    [/\baathwa\b|\b8wa\b/gi, "आठवाँ"],
    [/\bnauwa\b|\b9wa\b/gi, "नौवाँ"],
    [/\bdaswa\b|\b10wa\b/gi, "दसवाँ"],
    [/\bmahina\b/gi, "महीना"],
    [/\bjaanch\b/gi, "जाँच"],
    [/\bdobara\b/gi, "दोबारा"],
    [/\bkripya\b/gi, "कृपया"],
    [/\bdarj\b/gi, "दर्ज"],
    [/\bdawai\b/gi, "दवाई"],
    [/\bkhane\b/gi, "खाने"],
    [/\bshor\b/gi, "शोर"],
    [/\bgaon\b/gi, "गाँव"],
    [/\bumar\b/gi, "उमर"],
    [/\bgender\b/gi, "जेंडर"],
    [/\bFemale\b/gi, "महिला"],
    [/\bMale\b/gi, "पुरुष"],
    [/\bpichhli\b/gi, "पिछली"],
    [/\bnayi\b/gi, "नई"],
    [/\bpati\b/gi, "पति"],
    [/\bboliye\b/gi, "बोलिए"],
    [/\bdabayein\b/gi, "दबाइए"],
  ];

  for (const [pattern, repl] of phoneticMap) {
    out = out.replace(pattern, repl);
  }
  return out;
}

function speakHindi(text) {
  state.lastSpokenReply = text;
  document.getElementById("bot-reply").textContent = text;
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(formatForHindiTTS(text));
  const voices = window.speechSynthesis.getVoices();
  const hiVoice = voices.find((v) => v.lang.startsWith("hi")) || voices.find((v) => v.lang.includes("IN"));
  if (hiVoice) utter.voice = hiVoice;
  utter.lang = "hi-IN";
  utter.rate = 0.92;
  utter.pitch = 1.04;
  utter.onstart = () => { state.greetingSpoken = true; };
  window.speechSynthesis.speak(utter);
}

// ---------- Voice Capture (WebRTC Noise Filter + Web Speech API + 2.5s Patience) ----------
async function toggleMic() {
  if (state.isListening) {
    stopListening(true);
    return;
  }

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    setAlert("Browser SpeechRecognition unavailable — use the Voice Test Scenario chips below!", "warn");
    return;
  }

  try {
    state.mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true },
    });
    document.getElementById("mic-permission-pill").textContent = "Noise Filter ON";
  } catch {
    setAlert("Microphone permission blocked. Allow mic access or tap a Voice Test Scenario below.", "warn");
    return;
  }

  const recognition = new SpeechRec();
  recognition.lang = "hi-IN";
  recognition.interimResults = true;
  recognition.continuous = true;
  state.recognition = recognition;
  state.isListening = true;
  updateMicUI(true);

  let finalTranscript = "";
  state.pendingTranscript = "";
  state.pendingConfidence = 0.92;

  recognition.onresult = (event) => {
    clearTimeout(state.silenceTimer);
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const alt = event.results[i][0];
      if (alt.confidence && alt.confidence > 0) state.pendingConfidence = alt.confidence;
      if (event.results[i].isFinal) finalTranscript += ` ${alt.transcript}`;
      else interim += alt.transcript;
    }
    const combined = `${finalTranscript} ${interim}`.trim();
    state.pendingTranscript = combined;
    document.getElementById("live-transcript").textContent = combined || "...";

    state.silenceTimer = setTimeout(() => {
      if (state.pendingTranscript) {
        const textToSubmit = state.pendingTranscript;
        const confToSubmit = state.pendingConfidence;
        state.pendingTranscript = "";
        stopListening(false);
        processVoiceTranscript(textToSubmit, confToSubmit, 55);
      }
    }, 2500);
  };

  recognition.onerror = (err) => {
    stopListening(false);
    if (err.error !== "aborted" && err.error !== "no-speech") {
      setAlert(`Mic error (${err.error}). Use Chrome or open Voice Test Samples below.`, "warn");
    }
  };

  recognition.onend = () => {
    if (state.isListening) stopListening(true);
  };

  recognition.start();
}

function stopListening(flushPending = true) {
  state.isListening = false;
  clearTimeout(state.silenceTimer);
  if (state.recognition) {
    try { state.recognition.stop(); } catch {}
    state.recognition = null;
  }
  if (state.mediaStream) {
    state.mediaStream.getTracks().forEach((t) => t.stop());
    state.mediaStream = null;
  }
  updateMicUI(false);

  if (flushPending && state.pendingTranscript) {
    const textToSubmit = state.pendingTranscript;
    const confToSubmit = state.pendingConfidence || 0.92;
    state.pendingTranscript = "";
    processVoiceTranscript(textToSubmit, confToSubmit, 55);
  }
}

function updateMicUI(active) {
  const btn = document.getElementById("mic-btn");
  btn.classList.toggle("recording", active);
  document.getElementById("waveform").classList.toggle("active", active);
  document.getElementById("mic-btn-label").textContent = active ? "LISTENING... TAP TO STOP" : "TAP TO SPEAK";
  document.getElementById("listening-status").textContent = active
    ? "Listening (WebRTC noise filter active)..."
    : "Tap Mic & Speak in Hindi / Hinglish";
}

// ---------- Core Voice Processing ----------
async function processVoiceTranscript(transcript, asrConfidence = 0.95, noiseDb = 52) {
  document.getElementById("live-transcript").textContent = `"${transcript}"`;
  hideAlert();

  if (state.offlineMode) {
    await handleOfflineLocalFallback(transcript);
    return;
  }

  try {
    const res = await fetch("/api/voice/process", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        transcript,
        active_abha_id: state.activePatient ? state.activePatient.abha_id : null,
        candidate_abha_ids: state.disambiguationCandidates.map((c) => c.abha_id),
        pending_new_patient: state.pendingNewPatient,
        current_draft: state.draft,
        asr_confidence: asrConfidence,
        noise_level_db: noiseDb,
        runtime_gemini_key: state.runtimeGeminiKey || null,
      }),
    });
    const data = await res.json();
    state.pendingNewPatient = Boolean(data.pending_new_patient);

    if (data.disambiguation_candidates && data.disambiguation_candidates.length > 1) {
      state.disambiguationCandidates = data.disambiguation_candidates;
      renderDisambiguation(data.disambiguation_candidates);
      speakHindi(data.spoken_reply);
      return;
    }
    state.disambiguationCandidates = [];
    document.getElementById("disambiguation-box").classList.add("hidden");

    if (data.pending_new_patient) {
      state.draft = data.extraction;
    }

    if (data.intent === "CREATE_PATIENT" && data.active_patient) {
      clearDraftForm();
      await loadPatients();
      await selectPatient(data.active_patient, false);
    } else if (data.intent === "LOOKUP_PATIENT" && data.active_patient) {
      clearDraftForm();
      await selectPatient(data.active_patient, false);
    } else if (data.active_patient) {
      await selectPatient(data.active_patient, false);
    }

    if (data.intent === "CANCEL_ACTION") {
      state.pendingNewPatient = false;
    }

    if (data.intent === "CONFIRM_ACTION" && state.draft && state.activePatient) {
      await commitCurrentDraft(state.highRiskAlerts.length > 0);
      return;
    }

    if (data.intent === "LOG_VISIT" || data.intent === "EDIT_FIELD" || data.intent === "CLARIFY") {
      state.draft = data.extraction;
      state.highRiskAlerts = data.high_risk_alerts || [];
      renderFormPreview(data.extraction, data.validation_issues || [], data.can_commit);
    }

    if (data.validation_issues && data.validation_issues.length) {
      const err = data.validation_issues.find((i) => i.severity === "error");
      const risk = data.validation_issues.find((i) => i.severity === "high_risk");
      if (err) setAlert(`Verification Needed: ${err.message}`, "danger");
      else if (risk) setAlert(`HIGH-RISK ALERT: ${data.high_risk_alerts.join(" | ")}`, "danger");
    }

    speakHindi(data.spoken_reply);
  } catch {
    await handleOfflineLocalFallback(transcript);
  }
}

function normalizeOfflineText(transcript) {
  let s = transcript
    .replace(/गांव|गाँव/gi, "gaon")
    .replace(/रामपुर/gi, "rampur")
    .replace(/सीतापुर/gi, "sitapur")
    .replace(/वर्धा/gi, "wardha")
    .replace(/देवी/gi, "devi")
    .replace(/कुमारी/gi, "kumari")
    .replace(/वर्मा/gi, "verma")
    .replace(/शर्मा/gi, "sharma")
    .replace(/यादव/gi, "yadav")
    .replace(/रिकॉर्ड|रिकार्ड/gi, "record")
    .replace(/खोलो|खोलिए/gi, "kholo")
    .replace(/नया पेशेंट|नई पेशेंट|नया मरीज/gi, "naya patient")
    .replace(/उम्र|उमर/gi, "umar")
    .replace(/साल/gi, "saal")
    .replace(/महिला|फीमेल|औरत|स्त्री/gi, "female")
    .replace(/पुरुष|आदमी|मेल/gi, "male")
    .replace(/हीमोग्लोबिन|एचबी/gi, "hemoglobin")
    .replace(/ब्लड प्रेशर|बीपी/gi, "bp")
    .replace(/जेस्टेशनल मंथ|मंथ|महीना|महीने|माह/gi, "month")
    .replace(/पहला|पहले/gi, "1 month")
    .replace(/दूसरा|दूसरे/gi, "2 month")
    .replace(/तीसरा|तीसरे/gi, "3 month")
    .replace(/चौथा|चौथे/gi, "4 month")
    .replace(/पांचवा|पाँचवा|पांचवां|पाँचवाँ/gi, "5 month")
    .replace(/छठा|छठे|छटवां|छठवां|छठवाँ/gi, "6 month")
    .replace(/सातवा|सातवां|सातवाँ|सातवें/gi, "7 month")
    .replace(/आठवा|आठवां|आठवाँ|आठवें/gi, "8 month")
    .replace(/नौवा|नौवां|नौवाँ|नौवें|नवां|नवा/gi, "9 month")
    .replace(/दसवा|दसवां|दसवाँ|दसवें/gi, "10 month")
    .replace(/आयरन|फोलिक|आईएफए|आई एफ ए|आईएफ ए|टैबलेट्स|टैबलेट|गोली/gi, "ifa")
    .replace(/टीटी इंजेक्शन|टीटी|टीका/gi, "tt")
    .replace(/उल्टी|उलटी/gi, "ulti")
    .replace(/चक्कर|चकराना/gi, "chakkar")
    .replace(/सूजन/gi, "sujan")
    .replace(/हेडाचे|हेडेक|हेडएक|सिर दर्द|सर दर्द/gi, "headache")
    .replace(/बुखार/gi, "fever")
    .replace(/कमजोरी|कमज़ोरी/gi, "weakness")
    .replace(/शिकायत/gi, "shikayat")
    .replace(/दर्द/gi, "dard")
    .replace(/(\d{2,3})\s*(?:by|ki|ke|की|बटा|\/)\s*(\d{2,3})/gi, "$1/$2");

  const cons = {
    क:"k",ख:"kh",ग:"g",घ:"gh",च:"ch",छ:"chh",ज:"j",झ:"jh",ट:"t",ठ:"th",ड:"d",ढ:"dh",ण:"n",
    त:"t",थ:"th",द:"d",ध:"dh",न:"n",प:"p",फ:"ph",ब:"b",भ:"bh",म:"m",य:"y",र:"r",ल:"l",व:"v",श:"sh",ष:"sh",स:"s",ह:"h"
  };
  const vows = {अ:"a",आ:"aa",इ:"i",ई:"ee",उ:"u",ऊ:"oo",ए:"e",ऐ:"ai",ओ:"o",औ:"au"};
  const mats = {"ा":"a","ि":"i","ी":"i","ु":"u","ू":"u","े":"e","ै":"ai","ो":"o","ौ":"au","्":""};
  if (/[\u0900-\u097f]/.test(s)) {
    s = s.replace(/[\u0900-\u097f]+/g, (w) => {
      let out = "";
      for (let i = 0; i < w.length; i++) {
        const ch = w[i];
        const nxt = w[i + 1] || "";
        if (vows[ch]) out += vows[ch];
        else if (cons[ch]) {
          out += cons[ch];
          if (nxt in mats) { out += mats[nxt]; i++; }
          else if (i < w.length - 1 && /[\u0900-\u097f]/.test(nxt) && nxt !== "ं") out += "a";
        } else if (ch === "ं") out += "n";
      }
      return out;
    });
  }
  return s.replace(/\s+/g, " ").trim();
}

async function handleOfflineLocalFallback(transcript) {
  if (state.draft && state.activePatient && /^(?:haan|han|हाँ|हां|yes|bhej do|save)/i.test(transcript.trim())) {
    await commitCurrentDraft(state.highRiskAlerts.length > 0);
    return;
  }

  const normalized = normalizeOfflineText(transcript);
  const hasVitals = /\b(hemoglobin|hb|bp|month|mahina|ifa|tt|ulti|chakkar|sujan|headache|hedache|fever|weakness|dard|shikayat)\b/i.test(normalized) || /\d{2,3}\/\d{2,3}/.test(normalized);

  if (!hasVitals) {
    const stop = new Set(["ka","ki","ke","se","record","card","kholo","naya","patient","gaon","village","wali","umar","umr","age","saal","hai","shikayat","dard","headache","hedache","fever","weakness","female","male","other","mahila","purush"]);
    const words = normalized.toLowerCase().split(/\s+/).filter((w) => /^[a-z]{2,}$/.test(w) && !stop.has(w));
    if (words.length >= 2) {
      const village = words.length >= 3 ? words[words.length - 1] : (words.find((w) => ["rampur","sitapur","wardha","palampur"].includes(w)) || words[words.length - 1]);
      const nameWords = words.filter((w) => w !== village).slice(0, 3);
      const candName = nameWords.map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
      const candVillage = village[0].toUpperCase() + village.slice(1);

      const matches = state.allPatients.filter(
        (p) => p.name.toLowerCase().includes(candName.toLowerCase()) && p.village.toLowerCase().includes(candVillage.toLowerCase())
      );
      if (matches.length === 1) {
        clearDraftForm();
        await selectPatient(matches[0], false);
        speakHindi(`${matches[0].name}, gaon ${matches[0].village} offline card khul gaya hai. Ab unki jaanch boliye.`);
        return;
      }
      if (matches.length > 1) {
        state.disambiguationCandidates = matches;
        renderDisambiguation(matches);
        speakHindi(`${matches[0].village} mein ${matches.length} ${matches[0].name} hain. Pati ka naam boliye.`);
        return;
      }

      const ageM = normalized.match(/\b(?:umar|age)\s*(\d{2})\b|\b([1-8]\d)\s*(?:saal)?\b/i);
      const parsedAge = ageM ? Number(ageM[1] || ageM[2]) : 25;
      const parsedGender = /\bmale\b/i.test(normalized) ? "Male" : "Female";
      const offlineId = `OFFLINE-${Math.floor(1000 + Math.random() * 9000)}`;
      const newOfflinePatient = {
        abha_id: offlineId,
        name: candName,
        age: parsedAge >= 12 && parsedAge <= 90 ? parsedAge : 25,
        gender: parsedGender,
        village: candVillage,
        husband_name: "",
        phone: "+91-9876543210",
        last_visit_summary: "Offline Enrollment (Will mint ABHA ID on Sync)",
        high_risk: false,
        offline_new_patient: true,
      };
      await queueOfflinePatient(newOfflinePatient);
      await refreshPendingBadge();
      state.allPatients.unshift(newOfflinePatient);
      document.getElementById("pat-count").textContent = state.allPatients.length;
      renderDirectory(state.allPatients);
      clearDraftForm();
      await selectPatient(newOfflinePatient, false);
      speakHindi(`${newOfflinePatient.name}, ${newOfflinePatient.gender}, umar ${newOfflinePatient.age}, gaon ${newOfflinePatient.village} offline mode mein register ho gayi hai. Ab unki jaanch boliye.`);
      return;
    }
  }

  const hbMatch = normalized.match(/(?:hemoglobin|hb)\s*(?:hai|aaya|:)?\s*(\d{1,2}(?:\.\d)?)/i);
  const bpMatch = normalized.match(/(\d{2,3})\/(\d{2,3})/);
  const moMatch = normalized.match(/(\d{1,2})\s*(?:month|mahina)|(?:month|mahina)\s*(\d{1,2})/i);
  const ifaMatch = normalized.match(/(\d{1,3})\s*ifa|ifa\s*(\d{1,3})/i);

  const prevSymptoms = new Set(state.draft?.symptoms || []);
  if (/ulti/i.test(normalized)) prevSymptoms.add("vomiting");
  if (/chakkar/i.test(normalized)) prevSymptoms.add("dizziness");
  if (/sujan/i.test(normalized)) prevSymptoms.add("swelling_edema");
  if (/headache|hedache/i.test(normalized)) prevSymptoms.add("headache");
  if (/fever/i.test(normalized)) prevSymptoms.add("fever");
  if (/weakness/i.test(normalized)) prevSymptoms.add("weakness");

  const offlineDraft = {
    ...(state.draft || {}),
    gestational_month: moMatch ? Number(moMatch[1] || moMatch[2]) : (state.draft?.gestational_month || null),
    bp_systolic: bpMatch ? Number(bpMatch[1]) : (state.draft?.bp_systolic || null),
    bp_diastolic: bpMatch ? Number(bpMatch[2]) : (state.draft?.bp_diastolic || null),
    hemoglobin_gdl: hbMatch ? Number(hbMatch[1]) : (state.draft?.hemoglobin_gdl || null),
    ifa_tablets: ifaMatch ? Number(ifaMatch[1] || ifaMatch[2]) : (/ifa/i.test(normalized) ? (state.draft?.ifa_tablets || 30) : (state.draft?.ifa_tablets || null)),
    tt_injection: /\btt\b/i.test(normalized) ? true : (state.draft?.tt_injection || null),
    symptoms: Array.from(prevSymptoms),
    notes: transcript,
  };

  state.draft = offlineDraft;
  const alerts = [];
  if (offlineDraft.hemoglobin_gdl && offlineDraft.hemoglobin_gdl < 10) alerts.push("Offline Moderate Anemia Alert");
  if ((offlineDraft.bp_systolic && offlineDraft.bp_systolic >= 140) || (offlineDraft.bp_diastolic && offlineDraft.bp_diastolic >= 90)) {
    alerts.push("Offline Hypertension Alert");
  }
  state.highRiskAlerts = alerts;
  renderFormPreview(offlineDraft, [], true);
  speakHindi("Network nahi hai. Offline mode mein data phone mein note ho gaya hai. Save dabakar queue mein rakhein.");
}

// ---------- UI Renderers ----------
function resetPatientCardToBlank() {
  state.activePatient = null;
  clearDraftForm();
  const setBlank = (id, text) => {
    const el = document.getElementById(id);
    el.textContent = text;
    el.classList.add("muted-val");
  };
  setBlank("meta-name", "—");
  setBlank("meta-age", "—");
  setBlank("meta-village", "—");
  setBlank("meta-gender", "—");
  setBlank("active-abha-id", "91-XXXX-XXXX-XXXX");
  document.getElementById("active-patient-risk").classList.add("hidden");
  document.getElementById("read-last-btn").classList.add("hidden");
  document.getElementById("clear-patient-btn").classList.add("hidden");
  document.getElementById("last-visit-summary").textContent =
    'Tap Mic and speak Name, Age, Village, Gender (e.g. "Geeta Verma, 24, Rampur, Female")';
  document.getElementById("history-list").innerHTML =
    '<p class="muted">Speak or pick a villager in Registry to view longitudinal paperless history.</p>';
}

function renderFormPreview(ext, issues, canCommit) {
  const setField = (boxId, valId, value, isDanger = false) => {
    const box = document.getElementById(boxId);
    const val = document.getElementById(valId);
    val.textContent = value !== null && value !== undefined && value !== "" ? value : "—";
    box.classList.toggle("locked", Boolean(value) && !isDanger);
    box.classList.toggle("danger", isDanger);
  };

  const hbErr = issues.some((i) => i.field === "hemoglobin_gdl");
  const bpErr = issues.some((i) => i.field.startsWith("bp"));
  setField("box-month", "val-month", ext.gestational_month ? `Month ${ext.gestational_month}` : null);
  setField("box-bp", "val-bp", ext.bp_systolic && ext.bp_diastolic ? `${ext.bp_systolic}/${ext.bp_diastolic} mmHg` : null, bpErr);
  setField("box-hb", "val-hb", ext.hemoglobin_gdl !== null && ext.hemoglobin_gdl !== undefined ? `${ext.hemoglobin_gdl} g/dL` : null, hbErr);
  setField("box-ifa", "val-ifa", ext.ifa_tablets ? `${ext.ifa_tablets} Tabs` : null);
  setField("box-tt", "val-tt", ext.tt_injection ? "Given" : null);
  setField("box-symptoms", "val-symptoms", ext.symptoms?.length ? ext.symptoms.join(", ") : null);

  document.getElementById("form-state-badge").textContent = canCommit ? "Ready to Save" : "Waiting";
  const commitBar = document.getElementById("commit-bar");
  commitBar.classList.toggle("hidden", !canCommit || !state.activePatient);
  document.getElementById("btn-save-refer").classList.toggle("hidden", state.highRiskAlerts.length === 0);
}

function renderDisambiguation(candidates) {
  const box = document.getElementById("disambiguation-box");
  const list = document.getElementById("disambiguation-list");
  list.innerHTML = "";
  candidates.forEach((c) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-outline";
    btn.textContent = `${c.name} — W/o ${c.husband_name || "N/A"} (${c.village} | ID ...${c.abha_id.slice(-4)})`;
    btn.onclick = async () => {
      state.disambiguationCandidates = [];
      box.classList.add("hidden");
      await selectPatient(c, true);
    };
    list.appendChild(btn);
  });
  box.classList.remove("hidden");
}

async function selectPatient(patient, speak = true) {
  state.activePatient = patient;
  const setVal = (id, text) => {
    const el = document.getElementById(id);
    el.textContent = text;
    el.classList.remove("muted-val");
  };
  setVal("meta-name", patient.name);
  setVal("meta-age", `${patient.age} yrs`);
  setVal("meta-village", patient.village);
  setVal("meta-gender", patient.gender || "Female");
  setVal("active-abha-id", patient.abha_id);

  document.getElementById("active-patient-risk").classList.toggle("hidden", !patient.high_risk);
  document.getElementById("read-last-btn").classList.remove("hidden");
  document.getElementById("clear-patient-btn").classList.remove("hidden");

  const husbandPart = patient.husband_name ? `W/o ${patient.husband_name} • ` : "";
  document.getElementById("last-visit-summary").textContent = `${husbandPart}${patient.last_visit_summary || ""}`;

  if (patient.offline_new_patient || String(patient.abha_id).startsWith("OFFLINE-")) {
    document.getElementById("history-list").innerHTML = `<p class="muted">Offline record for ${patient.name} — ABHA ID &amp; visits will sync automatically once Online.</p>`;
  } else {
    await loadPatientHistory(patient.abha_id);
  }
  if (speak) {
    speakHindi(`${patient.name}, ${patient.gender || "Female"}, umar ${patient.age}, gaon ${patient.village}. ${patient.last_visit_summary}. Nayi jaanch boliye.`);
  }
}

async function commitCurrentDraft(triggerReferral) {
  if (!state.activePatient || !state.draft) return;
  const payload = {
    abha_id: state.activePatient.abha_id,
    extraction: state.draft,
    trigger_referral: triggerReferral,
    send_family_voice_note: true,
    raw_transcript: document.getElementById("live-transcript").textContent,
    ...(state.activePatient.offline_new_patient ? { offline_new_patient: state.activePatient } : {}),
  };

  if (state.offlineMode) {
    await queueOfflineVisit(payload);
    await refreshPendingBadge();
    speakHindi("Internet band hai. Record surakshit tarike se phone mein save ho gaya hai, network aate hi sync ho jayega.");
    clearDraftForm();
    return;
  }

  const res = await fetch("/api/visits/commit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json();
    setAlert(err.detail || "Could not save visit", "danger");
    return;
  }

  const saved = await res.json();
  clearDraftForm();
  await loadPatientHistory(state.activePatient.abha_id);
  await loadReferrals();
  await loadPatients();

  const msg = triggerReferral
    ? "Record ABHA ID par save ho gaya. PHC doctor ko referral SMS aur parivar ko dawai ki voice note bhej di gayi hai."
    : "Record ABHA ID par save ho gaya aur parivar ko dawai ki voice note bhej di gayi hai.";
  speakHindi(msg);
  if (saved.referral_id) {
    setAlert(`PHC Referral #${saved.referral_id} Dispatched! Check Referrals tab for PDF slip.`, "ok");
  }
}

function clearDraftForm() {
  state.draft = null;
  state.highRiskAlerts = [];
  renderFormPreview({}, [], false);
}

function setAlert(msg, kind = "danger") {
  const el = document.getElementById("alert-banner");
  el.textContent = msg;
  el.classList.remove("hidden");
  el.style.borderColor = kind === "ok" ? "#047857" : (kind === "warn" ? "#b45309" : "#b91c1c");
  el.style.color = kind === "ok" ? "#047857" : (kind === "warn" ? "#b45309" : "#b91c1c");
  el.style.background = kind === "ok" ? "#ecfdf5" : (kind === "warn" ? "#fffbeb" : "#fef2f2");
}
function hideAlert() { document.getElementById("alert-banner").classList.add("hidden"); }

// ---------- Cloud Registry Loaders ----------
function activateEhrTab(tabName) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tabName));
  document.querySelectorAll(".tab-content").forEach((c) => c.classList.toggle("active", c.id === `tab-${tabName}`));
}

function setActiveView(viewName) {
  const isCopilot = viewName === "copilot";
  document.body.dataset.mobileView = isCopilot ? "copilot" : "ehr";
  document.querySelectorAll(".mobile-nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mobileView === viewName);
  });
  if (!isCopilot) {
    activateEhrTab(viewName);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}

async function loadStatus() {
  const res = await fetch("/api/status");
  const info = await res.json();
  document.getElementById("engine-badge").textContent = state.runtimeGeminiKey
    ? "Gemini Runtime Key Active"
    : info.active_engine;
  const storageInfo = info.storage_backend ? ` • Storage: ${info.storage_backend}` : "";
  document.getElementById("settings-status-text").textContent = `${info.cloud_key_message}${storageInfo}`;
}

async function loadPatients() {
  const res = await fetch("/api/patients");
  const data = await res.json();
  const offlinePending = await getPendingOfflinePatients();
  state.allPatients = [...offlinePending, ...(data.patients || [])];
  document.getElementById("pat-count").textContent = state.allPatients.length;
  const mPatCount = document.getElementById("m-pat-count");
  if (mPatCount) mPatCount.textContent = state.allPatients.length;
  renderDirectory(state.allPatients);
  // Keep initial patient card blank (Name, Age, Village, Gender) until ASHA speaks or selects one!
}

async function loadPatientHistory(abhaId) {
  const res = await fetch(`/api/patients/${encodeURIComponent(abhaId)}`);
  const data = await res.json();
  const list = document.getElementById("history-list");
  const visits = data.visits || [];
  if (!visits.length) {
    list.innerHTML = `<p class="muted">No visits recorded yet for ABHA ID ${abhaId}.</p>`;
    return;
  }
  list.innerHTML = "";
  visits.forEach((v) => {
    const div = document.createElement("div");
    div.className = `record-item ${v.high_risk_flag ? "risk-border" : ""}`;
    div.innerHTML = `
      <div class="record-top">
        <strong>${v.visit_date.slice(0, 10)} ${v.synced_from_offline ? "• Synced from Offline" : ""}</strong>
        <span>${v.high_risk_flag ? "HIGH RISK" : "Normal"}</span>
      </div>
      <div class="record-vitals">
        Month: ${v.gestational_month || "-"} | BP: ${v.bp_systolic || "-"}/${v.bp_diastolic || "-"} | Hb: ${v.hemoglobin_gdl ?? "-"} g/dL | IFA: ${v.ifa_tablets ?? 0}
      </div>
      ${v.symptoms.length ? `<div class="muted">Symptoms: ${v.symptoms.join(", ")}</div>` : ""}
      ${v.risk_reasons.length ? `<div class="muted" style="color:#b91c1c;font-weight:700">${v.risk_reasons.join("; ")}</div>` : ""}
    `;
    if (v.family_voice_script) {
      const voiceDiv = document.createElement("div");
      voiceDiv.className = "voice-note-box";
      voiceDiv.innerHTML = `<span>Family Voice Note: "${v.family_voice_script}"</span>`;
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn btn-xs btn-teal";
      playBtn.textContent = "Play Audio";
      playBtn.onclick = () => speakHindi(v.family_voice_script);
      voiceDiv.appendChild(playBtn);
      div.appendChild(voiceDiv);
    }
    list.appendChild(div);
  });
}

async function loadReferrals() {
  const res = await fetch("/api/referrals");
  const data = await res.json();
  const refs = data.referrals || [];
  document.getElementById("ref-count").textContent = refs.length;
  const mRefCount = document.getElementById("m-ref-count");
  if (mRefCount) mRefCount.textContent = refs.length;
  const list = document.getElementById("referral-list");
  list.innerHTML = "";
  refs.forEach((r) => {
    const div = document.createElement("div");
    div.className = "record-item risk-border";
    div.innerHTML = `
      <div class="record-top">
        <strong>${r.patient_name} (${r.village}) • ABHA <span class="mono">${r.abha_id}</span></strong>
        <span class="risk-tag">${r.urgency}</span>
      </div>
      <div class="record-vitals">${r.reason}</div>
      <div class="muted">${r.sms_payload}</div>
      <div style="margin-top:0.45rem">
        <a class="btn btn-xs btn-teal" href="/api/referrals/${r.id}/pdf" target="_blank" rel="noopener">Download ABDM Referral PDF</a>
      </div>
    `;
    list.appendChild(div);
  });
}

function renderDirectory(patients) {
  const list = document.getElementById("directory-list");
  list.innerHTML = "";
  patients.forEach((p) => {
    const div = document.createElement("div");
    div.className = `record-item ${p.high_risk ? "risk-border" : ""}`;
    div.innerHTML = `
      <div class="record-top">
        <strong>${p.name} (${p.age}y, ${p.gender || "Female"}, ${p.village})</strong>
        <span class="mono">${p.abha_id}</span>
      </div>
      <div class="muted">W/o ${p.husband_name || "N/A"} • ${p.last_visit_summary}</div>
    `;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm btn-outline";
    btn.style.marginTop = "0.4rem";
    btn.textContent = "Open Digital Card";
    btn.onclick = () => {
      selectPatient(p, true);
      setActiveView("copilot");
    };
    div.appendChild(btn);
    list.appendChild(div);
  });
}

// ---------- Event Listeners ----------
document.addEventListener("DOMContentLoaded", async () => {
  const triggerInitialGreeting = () => {
    if (!state.greetingSpoken) speakHindi(state.lastSpokenReply);
  };
  if ("speechSynthesis" in window) {
    window.speechSynthesis.getVoices();
    window.speechSynthesis.onvoiceschanged = () => {
      if (!state.greetingSpoken) triggerInitialGreeting();
    };
  }
  await loadStatus();
  await loadPatients();
  await loadReferrals();
  await refreshPendingBadge();

  setTimeout(triggerInitialGreeting, 350);
  document.addEventListener(
    "pointerdown",
    (e) => {
      if (e.target.closest("#mic-btn, .chip, #text-sim-form")) return;
      if (!state.greetingSpoken && !state.isListening) triggerInitialGreeting();
    },
    { once: true }
  );

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.onclick = () => activateEhrTab(tab.dataset.tab);
  });

  document.querySelectorAll(".mobile-nav-btn").forEach((btn) => {
    btn.onclick = () => setActiveView(btn.dataset.mobileView);
  });

  document.getElementById("mic-btn").onclick = toggleMic;
  document.getElementById("replay-tts-btn").onclick = () => speakHindi(state.lastSpokenReply);
  document.getElementById("clear-patient-btn").onclick = resetPatientCardToBlank;
  document.getElementById("read-last-btn").onclick = () => {
    if (state.activePatient) {
      speakHindi(`${state.activePatient.name}, ${state.activePatient.gender || "Female"}, ABHA ID ${state.activePatient.abha_id}. ${state.activePatient.last_visit_summary}`);
    }
  };

  document.getElementById("offline-toggle").onclick = async () => {
    state.offlineMode = !state.offlineMode;
    const btn = document.getElementById("offline-toggle");
    btn.className = `pill ${state.offlineMode ? "pill-offline" : "pill-online"}`;
    document.getElementById("offline-label").textContent = state.offlineMode ? "Offline (2G Dead Zone)" : "Online Sync";
    if (!state.offlineMode) await syncPendingVisits();
  };

  document.getElementById("sync-now-btn").onclick = syncPendingVisits;
  document.getElementById("btn-save-only").onclick = () => commitCurrentDraft(false);
  document.getElementById("btn-save-refer").onclick = () => commitCurrentDraft(true);
  document.getElementById("btn-reset-draft").onclick = clearDraftForm;

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.onclick = () => {
      const sample = chip.dataset.sample;
      const conf = chip.dataset.conf ? Number(chip.dataset.conf) : 0.95;
      const noise = chip.dataset.noise ? Number(chip.dataset.noise) : 52;
      processVoiceTranscript(sample, conf, noise);
    };
  });

  document.getElementById("text-sim-form").onsubmit = (e) => {
    e.preventDefault();
    const input = document.getElementById("sim-input");
    if (input.value.trim()) {
      processVoiceTranscript(input.value.trim());
      input.value = "";
    }
  };

  document.getElementById("directory-search").oninput = (e) => {
    const q = e.target.value.toLowerCase();
    renderDirectory(
      state.allPatients.filter(
        (p) => p.name.toLowerCase().includes(q) || p.village.toLowerCase().includes(q) || p.abha_id.includes(q)
      )
    );
  };

  const patModal = document.getElementById("new-patient-modal");
  document.getElementById("new-patient-btn").onclick = () => patModal.showModal();
  document.getElementById("close-patient-modal").onclick = () => patModal.close();
  document.getElementById("new-patient-form").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const res = await fetch("/api/patients", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: fd.get("name"),
        age: Number(fd.get("age")),
        gender: fd.get("gender") || "Female",
        village: fd.get("village"),
        husband_name: fd.get("husband_name"),
        phone: fd.get("phone"),
      }),
    });
    const data = await res.json();
    patModal.close();
    e.target.reset();
    await loadPatients();
    await selectPatient(data.patient, true);
  };

  const setModal = document.getElementById("settings-modal");
  document.getElementById("settings-btn").onclick = () => {
    document.getElementById("runtime-gemini-key").value = state.runtimeGeminiKey;
    setModal.showModal();
  };
  document.getElementById("close-settings-modal").onclick = () => setModal.close();
  document.getElementById("settings-form").onsubmit = async (e) => {
    e.preventDefault();
    state.runtimeGeminiKey = document.getElementById("runtime-gemini-key").value.trim();
    if (state.runtimeGeminiKey) sessionStorage.setItem("ashascribe_gemini_key", state.runtimeGeminiKey);
    else sessionStorage.removeItem("ashascribe_gemini_key");
    setModal.close();
    await loadStatus();
  };
});
