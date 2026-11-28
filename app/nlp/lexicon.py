"""Hindi (Devanagari), Hinglish, Bhojpuri, and Marathi clinical lexicon and phonetic normalizer."""

from __future__ import annotations

import re

# Devanagari digits -> ASCII digits
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# High-precision Devanagari phrase & word mappings for Chrome hi-IN SpeechRecognition output
DEVANAGARI_WORD_MAP: list[tuple[str, str]] = [
    # Multi-word phrases first (longest match priority)
    ("खून की जांच", "hemoglobin"),
    ("खून की जाँच", "hemoglobin"),
    ("खून की कमी", "khoon ki kami"),
    ("आयरन फोलिक", "ifa_tablets"),
    ("आयरन की गोली", "ifa_tablets"),
    ("आयरन गोली", "ifa_tablets"),
    ("लाल गोली", "ifa_tablets"),
    ("लााल गोली", "ifa_tablets"),
    ("ताकत की गोली", "ifa_tablets"),
    ("ब्लड प्रेशर", "bp"),
    ("रक्त चाप", "bp"),
    ("जेस्टेशनल मंथ", "month"),
    ("जेस्टेशनल", "month"),
    ("मंथ", "month"),
    ("टीटी का टीका", "tt_injection"),
    ("टीटी इंजेक्शन", "tt_injection"),
    ("टिटनेस का टीका", "tt_injection"),
    ("टी.टी.", "tt_injection"),
    ("आयरन फोलिक", "ifa_tablets"),
    ("आयरन की गोली", "ifa_tablets"),
    ("आयरन गोली", "ifa_tablets"),
    ("लाल गोली", "ifa_tablets"),
    ("लााल गोली", "ifa_tablets"),
    ("ताकत की गोली", "ifa_tablets"),
    ("आईएफए", "ifa_tablets"),
    ("आई एफ ए", "ifa_tablets"),
    ("आईएफ ए", "ifa_tablets"),
    ("आइएफए", "ifa_tablets"),
    ("टैबलेट्स", "ifa_tablets"),
    ("टैबलेट", "ifa_tablets"),
    ("टेबलेट्स", "ifa_tablets"),
    ("टेबलेट", "ifa_tablets"),
    ("सिंप्टोम्स", "symptoms"),
    ("सिम्टम्स", "symptoms"),
    ("लक्षण", "symptoms"),
    ("सिर चकराना", "chakrana"),
    ("चक्कर आना", "chakrana"),
    ("चकराना", "chakrana"),
    ("जी मचलाना", "ji machlana"),
    ("सिर दर्द", "sir dard"),
    ("सर दर्द", "sir dard"),
    ("पेट दर्द", "pet dard"),
    ("हेडाचे", "headache"),
    ("हेडेक", "headache"),
    ("हेडएक", "headache"),
    ("हेड एक", "headache"),
    ("दर्द", "dard"),
    ("साढ़े सात", "7.5"),
    ("साढे सात", "7.5"),
    ("साढ़े आठ", "8.5"),
    ("साढे आठ", "8.5"),
    ("साढ़े नौ", "9.5"),
    ("साढे नौ", "9.5"),
    ("साढ़े दस", "10.5"),
    ("साढे दस", "10.5"),
    ("साढ़े ग्यारह", "11.5"),
    ("सवा नौ", "9.25"),
    ("पौने दस", "9.75"),
    ("नया पेशेंट", "naya patient"),
    ("नई पेशेंट", "naya patient"),
    ("नया मरीज", "naya patient"),
    ("नयी मरीज", "naya patient"),
    ("नया रिकॉर्ड", "naya record"),
    ("रजिस्टर करो", "register karo"),
    ("जोड़ो", "add patient"),
    ("बनाओ", "banao"),
    ("बनाइए", "banao"),
    ("उम्र", "umar"),
    ("साल", "saal"),
    ("फोन", "phone"),
    ("मोबाइल", "phone"),
    ("भेज दो", "bhej do"),
    ("कर दो", "kar do"),
    ("सेव करो", "save karo"),
    ("ठीक है", "theek hai"),
    ("मत भेजो", "mat bhejo"),
    ("चल रहा है", "chal raha hai"),
    # Clinical single terms
    ("हीमोग्लोबिन", "hemoglobin"),
    ("हीमोग्लोबीन", "hemoglobin"),
    ("हिमोग्लोबिन", "hemoglobin"),
    ("हेमोग्लोबिन", "hemoglobin"),
    ("एचबी", "hemoglobin"),
    ("बीपी", "bp"),
    ("बी.पी.", "bp"),
    ("फोलिक", "ifa_tablets"),
    ("गोली", "goli"),
    ("गोलियां", "goli"),
    ("गोलियाँ", "goli"),
    ("टिटनेस", "tt_injection"),
    ("टीटी", "tt_injection"),
    ("टीका", "tt_injection"),
    ("इंजेक्शन", "tt_injection"),
    ("वजन", "wazan"),
    ("वज़न", "wazan"),
    ("किलो", "kilo"),
    ("महीना", "mahina"),
    ("महीने", "mahina"),
    ("माह", "mahina"),
    ("पहला", "pehla"),
    ("पहले", "pehla"),
    ("दूसरा", "doosra"),
    ("दूसरे", "doosra"),
    ("तीसरा", "teesra"),
    ("तीसरे", "teesra"),
    ("चौथा", "chautha"),
    ("चौथे", "chautha"),
    ("पांचवा", "paanchwa"),
    ("पाँचवा", "paanchwa"),
    ("पांचवां", "paanchwa"),
    ("पांचवाँ", "paanchwa"),
    ("पाँचवाँ", "paanchwa"),
    ("पांचवें", "paanchwa"),
    ("छठा", "chhatha"),
    ("छठे", "chhatha"),
    ("छठवां", "chhatha"),
    ("छठवाँ", "chhatha"),
    ("छटवां", "chhatha"),
    ("सातवा", "saatwa"),
    ("सातवां", "saatwa"),
    ("सातवाँ", "saatwa"),
    ("सातवें", "saatwa"),
    ("आठवा", "aathwa"),
    ("आठवां", "aathwa"),
    ("आठवाँ", "aathwa"),
    ("आठवें", "aathwa"),
    ("नौवा", "nauwa"),
    ("नौवां", "nauwa"),
    ("नौवाँ", "nauwa"),
    ("नौवें", "nauwa"),
    ("नवा", "nauwa"),
    ("नवां", "nauwa"),
    ("दसवा", "daswa"),
    ("दसवां", "daswa"),
    ("दसवाँ", "daswa"),
    ("दसवें", "daswa"),
    ("उमर", "umar"),
    ("उम्र", "umar"),
    ("एज", "age"),
    ("साल", "saal"),
    ("महिला", "female"),
    ("फीमेल", "female"),
    ("स्त्री", "female"),
    ("औरत", "female"),
    ("लड़की", "female"),
    ("पुरुष", "male"),
    ("आदमी", "male"),
    ("मेल", "male"),
    ("लड़का", "male"),
    ("जेंडर", "gender"),
    ("लिंग", "gender"),
    ("आयरन", "ifa_tablets"),
    ("दशमलव", "."),
    ("पॉइंट", "."),
    ("प्वाइंट", "."),
    ("बटा", "/"),
    ("बटे", "/"),
    ("बाय", "/"),
    ("बाइ", "/"),
    ("ओवर", "/"),
    # Symptoms
    ("उल्टी", "ulti"),
    ("उलटी", "ulti"),
    ("मतली", "matli"),
    ("चक्कर", "chakkar"),
    ("सूजन", "sujan"),
    ("बुखार", "bukhar"),
    ("कमजोरी", "kamzori"),
    ("कमज़ोरी", "kamzori"),
    ("थकान", "thakan"),
    ("धुंधला", "dhundhla"),
    # Lookup & conversation actions
    ("रिकॉर्ड", "record"),
    ("रिकार्ड", "record"),
    ("रीकोर्ड", "record"),
    ("खोलो", "kholo"),
    ("खोलिए", "kholo"),
    ("निकालो", "nikalo"),
    ("निकालिए", "nikalo"),
    ("दिखाओ", "dikhao"),
    ("दिखाइए", "dikhao"),
    ("कार्ड", "card"),
    ("आभा", "abha"),
    ("आईडी", "id"),
    ("गाँव", "gaon"),
    ("गांव", "gaon"),
    ("पति", "pati"),
    ("हसबैंड", "husband"),
    ("हस्बैंड", "husband"),
    ("वाली", "wali"),
    ("वाले", "wali"),
    ("नाम", "naam"),
    ("नंबर", "number"),
    ("हाँ", "haan"),
    ("हां", "haan"),
    ("नहीं", "nahi"),
    ("नही", "nahi"),
    ("गलत", "galat"),
    ("रुको", "ruko"),
    ("शोर", "shor"),
    ("शिकायत", "shikayat"),
    ("नॉर्मल", "normal"),
    ("आया", "aaya"),
    ("आयी", "aayi"),
    ("आई", "aayi"),
    ("था", "tha"),
    ("दी", "di"),
    ("दिया", "diya"),
    ("है", "hai"),
    ("हैं", "hain"),
    ("का", "ka"),
    ("की", "ki"),
    ("के", "ke"),
    ("में", "mein"),
    ("पर", "par"),
    ("और", "aur"),
    ("से", "se"),
    # Common Indian rural patient & village names
    ("सुनीता", "sunita"),
    ("कविता", "kavita"),
    ("मीना", "meena"),
    ("रेखा", "rekha"),
    ("अनीता", "anita"),
    ("गीता", "geeta"),
    ("सीता", "sita"),
    ("देवी", "devi"),
    ("कुमारी", "kumari"),
    ("यादव", "yadav"),
    ("पाटीदार", "patidar"),
    ("रमेश", "ramesh"),
    ("सुरेश", "suresh"),
    ("महेश", "mahesh"),
    ("दिनेश", "dinesh"),
    ("विजय", "vijay"),
    ("संजय", "sanjay"),
    ("कुमार", "kumar"),
    ("रामपुर", "rampur"),
    ("सीतापुर", "sitapur"),
    ("वर्धा", "wardha"),
    ("लखीमपुर", "lakhimpur"),
    ("बाराबंकी", "barabanki"),
    ("भीमपुर", "bhimpur"),
    ("नागपुर", "nagpur"),
    ("पुणे", "pune"),
    ("भोपाल", "bhopal"),
    ("इंदौर", "indore"),
    ("वाराणसी", "varanasi"),
    ("लखनऊ", "lucknow"),
    ("कानपुर", "kanpur"),
    ("पटना", "patna"),
    ("जयपुर", "jaipur"),
    ("वरंगल", "warangal"),
    ("हैदराबाद", "hyderabad"),
    # Hindi number words
    ("शून्य", "0"),
    ("एक", "1"),
    ("दो", "2"),
    ("तीन", "3"),
    ("चार", "4"),
    ("पांच", "5"),
    ("पाँच", "5"),
    ("छह", "6"),
    ("सात", "7"),
    ("आठ", "8"),
    ("नौ", "9"),
    ("दस", "10"),
    ("तीस", "30"),
    ("चालीस", "40"),
    ("पचास", "50"),
    ("साठ", "60"),
    ("सत्तर", "70"),
    ("अस्सी", "80"),
    ("नब्बे", "90"),
    ("सौ", "100"),
]

_DEVA_CONSONANTS: dict[str, str] = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}

_DEVA_VOWELS: dict[str, str] = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}

_DEVA_MATRAS: dict[str, str] = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ॉ": "o", "ॅ": "e",
}


def transliterate_devanagari_word(word: str) -> str:
    """Phonetic Devanagari-to-Roman transliterator with Hindi schwa deletion."""
    if not any("\u0900" <= ch <= "\u097f" for ch in word):
        return word

    # First tokenize into syllable-like units: (text, has_explicit_vowel_or_matra, is_consonant)
    units: list[tuple[str, bool, bool]] = []
    i = 0
    n = len(word)
    while i < n:
        ch = word[i]
        if i + 1 < n and word[i + 1] == "\u093c" and (ch + "\u093c") in _DEVA_CONSONANTS:
            ch = ch + "\u093c"
            i += 1
        if ch in _DEVA_VOWELS:
            units.append((_DEVA_VOWELS[ch], True, False))
        elif ch in _DEVA_CONSONANTS:
            cons = _DEVA_CONSONANTS[ch]
            nxt = word[i + 1] if i + 1 < n else ""
            if nxt == "्":  # halant suppresses schwa
                i += 1
                units.append((cons, True, True))
            elif nxt in _DEVA_MATRAS:
                i += 1
                units.append((cons + _DEVA_MATRAS[nxt], True, True))
            else:
                units.append((cons, False, True))
        elif ch in ("ं", "ँ"):
            units.append(("n", True, False))
        elif ch == "ः":
            units.append(("h", True, False))
        elif ch in _DEVA_MATRAS:
            units.append((_DEVA_MATRAS[ch], True, False))
        elif not ("\u0900" <= ch <= "\u097f"):
            units.append((ch, True, False))
        i += 1

    # Apply Hindi schwa deletion across consonant units without explicit matras
    out: list[str] = []
    m = len(units)
    for idx, (text_u, has_explicit, is_cons) in enumerate(units):
        out.append(text_u)
        if is_cons and not has_explicit:
            # Drop final schwa at end of word, or medial VCaCV schwa before another consonant+vowel syllable
            is_last = idx == m - 1
            prev_is_consonant_with_vowel = idx > 0 and units[idx - 1][2] and not (units[idx - 1][1] and len(units[idx - 1][0]) == 1)
            prev_is_vowel = idx > 0 and (not units[idx - 1][2]) and units[idx - 1][0] not in ("n", "h")
            prev_has_vowel = prev_is_consonant_with_vowel or prev_is_vowel
            next_is_cv = (idx + 1 < m) and units[idx + 1][2] and units[idx + 1][1] and (idx + 1 < m - 1 or len(units[idx + 1][0]) > 1)
            if not is_last and not (prev_has_vowel and next_is_cv):
                out.append("a")
    return "".join(out)


# Phonetic spelling / ASR drift corrections common in rural Indian speech
PHONETIC_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\b(?:himogolobin|heamoglobin|himoglobin|haemoglobin|hemo|hb|h\.b\.?)\b", "hemoglobin"),
    (r"\bkhoon\s+ki\s+(?:jaanch|matra|ginti)\b", "hemoglobin"),
    (r"\b(?:beepee|bi\.?pi\.?|b\.p\.?|blood\s*pressure|rakta\s*chaap)\b", "bp"),
    (r"\b(?:gestational\s*month|gestational)\b", "month"),
    (r"\b(?:iron\s*folic|iron\s*tablet|iron\s*ki\s*goli|ifa\s*tablets?|ifa|lal\s*goli|laal\s*goli|taakat\s*ki\s*goli|folic\s*acid|tablets?)\b", "ifa_tablets"),
    (r"\b(?:t\.?t\.?\s*(?:ka\s*)?(?:teeka|injection|sui)|tetanus(?:\s*ka)?\s*(?:teeka|injection)?)\b", "tt_injection"),
    (r"\b(?:dashamlav|dasamlav|point)\b", "."),
    (r"\b(?:by|over|bata)\b", "/"),
]

# Spoken Hindi numbers and fractional expressions
SPOKEN_DECIMAL_PHRASES: dict[str, str] = {
    "saadhe saat": "7.5",
    "sadhe saat": "7.5",
    "saadhe aath": "8.5",
    "sadhe aath": "8.5",
    "saadhe nau": "9.5",
    "sadhe nau": "9.5",
    "saadhe das": "10.5",
    "sadhe das": "10.5",
    "saadhe gyarah": "11.5",
    "sadhe gyarah": "11.5",
    "sawa nau": "9.25",
    "paune das": "9.75",
    "sawa das": "10.25",
}

SPOKEN_ORDINAL_MONTHS: dict[str, int] = {
    "pehla": 1,
    "pahla": 1,
    "first": 1,
    "ek": 1,
    "doosra": 2,
    "dusra": 2,
    "second": 2,
    "do": 2,
    "teesra": 3,
    "tisra": 3,
    "third": 3,
    "teen": 3,
    "chautha": 4,
    "fourth": 4,
    "chaar": 4,
    "paanchwa": 5,
    "panchwa": 5,
    "panchva": 5,
    "fifth": 5,
    "paanch": 5,
    "chhatha": 6,
    "chhata": 6,
    "sixth": 6,
    "chhah": 6,
    "saatwa": 7,
    "satwa": 7,
    "seventh": 7,
    "saat": 7,
    "aathwa": 8,
    "athwa": 8,
    "eighth": 8,
    "aath": 8,
    "nauwa": 9,
    "nauva": 9,
    "ninth": 9,
    "nau": 9,
    "daswa": 10,
    "daswan": 10,
    "tenth": 10,
    "das": 10,
}

HINDI_CARDINAL_WORDS: dict[str, str] = {
    "shunya": "0",
    "zero": "0",
    "ek": "1",
    "do": "2",
    "teen": "3",
    "chaar": "4",
    "char": "4",
    "paanch": "5",
    "panch": "5",
    "chhah": "6",
    "chhe": "6",
    "saat": "7",
    "sat": "7",
    "aath": "8",
    "ath": "8",
    "nau": "9",
    "das": "10",
    "gyarah": "11",
    "barah": "12",
    "terah": "13",
    "chaudah": "14",
    "pandrah": "15",
    "bees": "20",
    "pachees": "25",
    "tees": "30",
    "chalis": "40",
    "pachas": "50",
    "saath": "60",
    "sattar": "70",
    "assi": "80",
    "nabbe": "90",
    "sau": "100",
    "ek sau bees": "120",
    "ek sau tees": "130",
    "ek sau chalis": "140",
}

SYMPTOM_LEXICON: dict[str, list[str]] = {
    "vomiting": ["ulti", "vomiting", "vomit", "matli", "ji machlana", "jee machalna", "okari"],
    "dizziness": ["chakkar", "chakrana", "sar ghumna", "sir ghumna", "dizziness", "ghabrahat"],
    "swelling_edema": ["sujan", "soojan", "edema", "paon sujan", "pair mein sujan", "haath sujan"],
    "fever": ["bukhar", "bukhaar", "fever", "taap", "tez garmi"],
    "weakness": ["kamzori", "kamjori", "thakan", "thakaan", "weakness", "khoon ki kami"],
    "headache": ["sir dard", "sar dard", "headache", "hedache", "matha dard"],
    "abdominal_pain": ["pet dard", "pait dard", "abdominal pain", "marod"],
    "blurred_vision": ["dhundhla", "aankhon ke aage andhera", "blurred vision", "kam dikhna"],
}

KNOWN_VILLAGES = [
    "Rampur",
    "Sitapur",
    "Wardha",
    "Bhimpur",
    "Lakhimpur",
    "Barabanki",
    "Nagpur",
    "Pune",
    "Bhopal",
    "Indore",
    "Varanasi",
    "Lucknow",
    "Kanpur",
    "Patna",
    "Jaipur",
    "Warangal",
    "Hyderabad",
]


def normalize_hinglish_transcript(raw_text: str) -> str:
    """Normalize Devanagari Hindi, phonetic ASR drift, Hindi fractions, and number connectors."""
    text = raw_text.strip().translate(DEVANAGARI_DIGITS)

    # Apply curated Devanagari clinical & rural phrase dictionary strictly at Devanagari word boundaries
    for dev_phrase, roman in sorted(DEVANAGARI_WORD_MAP, key=lambda kv: -len(kv[0])):
        if dev_phrase in text:
            text = re.sub(
                rf"(?<![\u0900-\u097f]){re.escape(dev_phrase)}(?![\u0900-\u097f])",
                f" {roman} ",
                text,
            )

    # Transliterate any remaining unseen Devanagari names/words
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        text = " ".join(transliterate_devanagari_word(tok) for tok in text.split())

    lower = text.lower()

    for phrase, replacement in SPOKEN_DECIMAL_PHRASES.items():
        lower = re.sub(rf"\b{re.escape(phrase)}\b", replacement, lower)

    # Convert spoken decimals like "nau . do" -> "9.2"
    for pattern, repl in PHONETIC_REPLACEMENTS:
        lower = re.sub(pattern, repl, lower)

    # Normalize common Hinglish spelling variations ("vali" -> "wali", "nam" -> "naam")
    lower = re.sub(r"\bvali\b", "wali", lower)
    lower = re.sub(r"\bnam\b", "naam", lower)

    # Collapse repeated consecutive "ifa_tablets ifa_tablets"
    lower = re.sub(r"\bifa_tablets(?:\s+ifa_tablets)+\b", "ifa_tablets", lower)
    # Collapse "30 ifa_tablets goli" or "ifa_tablets ki 30 goli"
    lower = re.sub(r"\bifa_tablets\s+(?:ki|ke)?\s*(\d{1,3})\s*goli\b", r"\1 ifa_tablets", lower)
    lower = re.sub(r"\bifa_tablets\s+goli\b", "ifa_tablets", lower)

    # Convert "150 ki 90" / "150 ke 90" / "150 pe 90" -> "150/90" (Chrome often hears 'by' as 'ki')
    lower = re.sub(r"\b(\d{2,3})\s*(?:ki|ke|pe|se|aur)\s*(\d{2,3})\b", r"\1/\2", lower)

    # Replace standalone "number . number" spaced decimals e.g. "9 . 2" -> "9.2"
    lower = re.sub(r"\b(\d+)\s*\.\s*(\d+)\b", r"\1.\2", lower)

    # Replace two-digit word decimals like "nau . do" -> "9.2"
    for word, digit in HINDI_CARDINAL_WORDS.items():
        if len(digit) == 1:
            lower = re.sub(
                rf"\b{word}\s*\.\s*(\w+)",
                lambda m, d=digit: f"{d}.{HINDI_CARDINAL_WORDS.get(m.group(1), m.group(1))}",
                lower,
            )

    # Convert "ek sau bees" -> "120", "assi" -> "80" when around numbers/slash
    for phrase, num_val in sorted(HINDI_CARDINAL_WORDS.items(), key=lambda kv: -len(kv[0])):
        lower = re.sub(rf"\b{re.escape(phrase)}\s*/", f"{num_val}/", lower)
        lower = re.sub(rf"/\s*{re.escape(phrase)}\b", f"/{num_val}", lower)

    # Collapse spaces around slash in BP readings ("120 / 80" -> "120/80")
    lower = re.sub(r"\b(\d{2,3})\s*/\s*(\d{2,3})\b", r"\1/\2", lower)

    return re.sub(r"\s+", " ", lower).strip()
