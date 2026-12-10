"""Turn free-text complaints into structured, canonical symptoms.

Two passes that reinforce each other:

  1. Gemini extraction  - understands paraphrase, idiom and implied meaning
                          ("I can't catch my breath", "my head is pounding").
  2. Lexicon matching   - deterministic phrase matching against the symptom
                          vocabulary in data/disease_symptoms.csv plus a
                          layman-to-clinical synonym table.

The lexicon always runs, so the feature works with no API key. Negation is
detected on both paths, because "no fever" must never become evidence for
fever.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import pandas as pd

import config
from app.services.llm import gemini_client


logger = logging.getLogger(__name__)


# Everyday phrasing mapped to the canonical symptom used in the knowledge base.
SYNONYMS = {
    "head is pounding": "headache",
    "pounding head": "headache",
    "splitting headache": "headache",
    "head hurts": "headache",
    "head ache": "headache",
    "migraine": "headache",
    "cant catch my breath": "shortness of breath",
    "can t catch my breath": "shortness of breath",
    "cant breathe": "difficulty breathing",
    "can t breathe": "difficulty breathing",
    "hard to breathe": "difficulty breathing",
    "struggling to breathe": "difficulty breathing",
    "out of breath": "shortness of breath",
    "breathless": "shortness of breath",
    "winded": "shortness of breath",
    "tight chest": "chest tightness",
    "chest feels tight": "chest tightness",
    "heart racing": "palpitations",
    "heart pounding": "palpitations",
    "racing heartbeat": "palpitations",
    "throwing up": "vomiting",
    "threw up": "vomiting",
    "being sick": "vomiting",
    "queasy": "nausea",
    "sick to my stomach": "nausea",
    "upset stomach": "stomach pain",
    "tummy ache": "stomach pain",
    "belly pain": "stomach pain",
    "loose motions": "diarrhea",
    "loose stools": "diarrhea",
    "runs": "diarrhea",
    "temperature": "fever",
    "burning up": "fever",
    "feverish": "fever",
    "hot and cold": "chills",
    "shivering": "chills",
    "shivers": "chills",
    "worn out": "fatigue",
    "exhausted": "fatigue",
    "no energy": "fatigue",
    "tired all the time": "fatigue",
    "run down": "fatigue",
    "achy": "body aches",
    "aching all over": "body aches",
    "muscle pain": "muscle aches",
    "blocked nose": "stuffy nose",
    "bunged up": "stuffy nose",
    "nose is running": "runny nose",
    "scratchy throat": "sore throat",
    "throat hurts": "sore throat",
    "painful swallowing": "difficulty swallowing",
    "cant swallow": "difficulty swallowing",
    "light hurts my eyes": "sensitivity to light",
    "bright light bothers": "sensitivity to light",
    "cant see properly": "blurred vision",
    "vision is blurry": "blurred vision",
    "fuzzy vision": "blurred vision",
    "room is spinning": "dizziness",
    "lightheaded": "dizziness",
    "light headed": "dizziness",
    "passed out": "fainting",
    "blacked out": "fainting",
    "pins and needles": "tingling",
    "numb": "numbness",
    "itchy skin": "itching",
    "peeing a lot": "frequent urination",
    "peeing often": "frequent urination",
    "burning when i pee": "burning urination",
    "stings when i pee": "burning urination",
    "always thirsty": "excessive thirst",
    "cant sleep": "insomnia",
    "trouble sleeping": "insomnia",
    "wheezy": "wheezing",
    "whistling breathing": "wheezing",
    "coughing": "cough",
    "bringing up phlegm": "mucus",
    "phlegm": "mucus",
    "swollen face": "facial swelling",
    "puffy face": "facial swelling",
    "face is swelling": "facial swelling",
    "face swelling": "facial swelling",
    "face swollen": "facial swelling",
    "lips are swelling": "facial swelling",
    "lip swelling": "facial swelling",
    "swollen lips": "facial swelling",
    "tongue is swelling": "throat swelling",
    "swollen tongue": "throat swelling",
    "throat is closing": "throat swelling",
    "throat is swelling": "throat swelling",
    "pain in my chest": "chest pain",
    "pain in the chest": "chest pain",
    "chest hurts": "chest pain",
    "pain in my arm": "arm pain",
    "pain spreading to my arm": "arm pain",
    "pain in my back": "back pain",
    "pain in my stomach": "stomach pain",
    "nettle rash": "hives",
    "skin is red": "redness",
    "back hurts": "back pain",
    "lower back pain": "back pain",
    "cant remember": "sudden confusion",
    "confused": "sudden confusion",
    "words come out wrong": "slurred speech",
}

NEGATION_CUES = (
    "no", "not", "never", "without", "denies", "deny", "havent", "hasnt",
    "haven t", "hasn t", "dont", "don t", "doesnt", "doesn t", "isnt", "isn t",
    "free of", "negative for", "ruled out", "apart from", "other than",
)

SEVERITY_CUES = {
    "severe": ("severe", "unbearable", "excruciating", "worst", "agonising",
               "agonizing", "intense", "extreme", "terrible", "10/10"),
    "moderate": ("moderate", "bad", "quite", "fairly", "uncomfortable",
                 "persistent", "constant"),
    "mild": ("mild", "slight", "a bit", "little", "minor", "manageable", "faint"),
}

DURATION_PATTERN = re.compile(
    r"\b(?:for|since|past|last|about|around|over)?\s*"
    r"(\d+|a|an|couple(?:\s+of)?|few|several|one|two|three|four|five|six|seven)\s*"
    r"(minute|min|hour|hr|day|week|month|year)s?\b",
    re.IGNORECASE,
)

EXTRACTION_PROMPT = """You are a clinical intake assistant. Extract symptoms from the patient's message.

Return ONLY a JSON array. Each element:
{"symptom": "<lowercase clinical symptom term>",
 "quote": "<exact words the patient used>",
 "negated": <true if the patient says they do NOT have it>,
 "severity": "mild"|"moderate"|"severe"|null,
 "duration": "<how long, or null>"}

Rules:
- Use standard clinical terms: "shortness of breath", not "can't catch my breath".
- One entry per distinct symptom. Do not invent symptoms that were not described.
- Set negated=true for things the patient explicitly denies.
- Return [] if no symptoms are described.

Patient message:
\"\"\"{message}\"\"\"
"""


# --- Lexicon --------------------------------------------------------------
def _normalise(text):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


@lru_cache(maxsize=1)
def symptom_vocabulary():
    """Searchable phrases -> canonical symptom.

    Contains three sources, all normalised the same way the input text is:
    the dataset's clinical terms, the canonical targets of the synonym table,
    and - crucially - the everyday phrasings people actually type.
    """
    vocabulary = {}

    try:
        frame = pd.read_csv(config.CONDITIONS_PATH)
        for row in frame["symptoms"].dropna():
            for item in str(row).split(","):
                term = _normalise(item)
                if term:
                    vocabulary[term] = term
    except (FileNotFoundError, KeyError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        logger.warning("Could not read symptom vocabulary: %s", exc)

    for canonical in SYNONYMS.values():
        term = _normalise(canonical)
        if term:
            vocabulary[term] = term

    # Layman phrasing wins over a bare clinical term when both would match.
    for phrase, canonical in SYNONYMS.items():
        term = _normalise(phrase)
        if term:
            vocabulary[term] = _normalise(canonical)

    vocabulary.pop("", None)
    # Longest first so "shortness of breath" wins over "breath".
    return tuple(sorted(vocabulary.items(), key=lambda pair: len(pair[0]), reverse=True))


# A negation only governs its own clause. "denies chest pain but has slurred
# speech" must not suppress the slurred speech, so the look-back window is cut
# at the nearest clause boundary. Commas are deliberately NOT boundaries, so
# that list negations like "no fever, cough or aches" still carry across.
CLAUSE_BREAKERS = re.compile(
    r"\b(?:but|however|although|though|except|yet|whereas|still"      # contrast
    r"|just|only|apart from|other than"                               # exclusion
    r"|now|currently|today|since then|this morning)\b"                # temporal shift
    r"|[.;!?]"
)


def is_negated_at(text, position, span=50):
    """True when the token at `position` falls inside a negated clause."""
    window = text[max(0, position - span):position]
    clause = CLAUSE_BREAKERS.split(window)[-1]
    return any(re.search(rf"\b{re.escape(cue)}\b", clause) for cue in NEGATION_CUES)


def phrase_present(pattern, text):
    """True when `pattern` matches at least once outside a negated clause.

    Every match is examined, not just the first: "no chest pain earlier, now
    chest pain" should still count.
    """
    for match in re.finditer(pattern, text):
        if not is_negated_at(text, match.start()):
            return True
    return False


def _is_negated(text, position):
    return is_negated_at(text, position, span=45)


def _severity_near(text, position):
    window = text[max(0, position - 40):position + 40]
    for level, cues in SEVERITY_CUES.items():
        if any(cue in window for cue in cues):
            return level
    return None


def detect_duration(text):
    match = DURATION_PATTERN.search(text)
    return match.group(0).strip() if match else None


def _lexicon_pass(message):
    padded = f" {_normalise(message)} "
    found = {}

    for term, canonical in symptom_vocabulary():
        needle = f" {term} "
        positions = []
        cursor = padded.find(needle)
        while cursor >= 0:
            positions.append(cursor + 1)
            cursor = padded.find(needle, cursor + 1)
        if not positions:
            continue
        if any(term != other and term in other for other in found):
            continue  # already covered by a longer phrase matched earlier

        # A symptom mentioned anywhere outside a negated clause counts as
        # present: "no chest pain earlier, now I have chest pain" is present.
        present_at = next((p for p in positions if not _is_negated(padded, p)), None)
        anchor = present_at if present_at is not None else positions[0]

        found[term] = {
            "symptom": canonical,
            "quote": term,
            "negated": present_at is None,
            "severity": _severity_near(padded, anchor),
            "duration": None,
            "source": "lexicon",
        }

    # Collapse synonyms onto their canonical term, keeping the richest entry.
    merged = {}
    for item in found.values():
        existing = merged.get(item["symptom"])
        if existing is None:
            merged[item["symptom"]] = item
        else:
            existing["severity"] = existing["severity"] or item["severity"]
            existing["negated"] = existing["negated"] and item["negated"]
    return list(merged.values())


# --- Gemini ---------------------------------------------------------------
def _parse_json_array(raw):
    if not raw:
        return None
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\[.*\]", cleaned, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, list) else None
    except json.JSONDecodeError:
        return None


def _gemini_pass(message):
    raw = gemini_client.generate_text(
        EXTRACTION_PROMPT.format(message=message),
        temperature=0.0,
        system_instruction="You extract structured clinical data. You output JSON only.",
    )
    parsed = _parse_json_array(raw)
    if parsed is None:
        return []

    results = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        name = str(item.get("symptom", "")).strip().lower()
        if not name or len(name) > 60:
            continue
        results.append({
            "symptom": SYNONYMS.get(name, name),
            "quote": str(item.get("quote", "") or name).strip(),
            "negated": bool(item.get("negated", False)),
            "severity": item.get("severity") or None,
            "duration": item.get("duration") or None,
            "source": "gemini",
        })
    return results


# --- Public API -----------------------------------------------------------
def analyse(message):
    """Full structured analysis of a free-text complaint."""
    message = (message or "").strip()
    if not message:
        return {"symptoms": [], "denied": [], "duration": None, "severity": None, "method": "none"}

    lexicon_hits = _lexicon_pass(message)
    gemini_hits = _gemini_pass(message) if gemini_client.is_available() else []

    combined = {}
    for item in lexicon_hits + gemini_hits:  # Gemini refines lexicon entries
        key = item["symptom"]
        if key in combined:
            existing = combined[key]
            existing["severity"] = item["severity"] or existing["severity"]
            existing["duration"] = item["duration"] or existing["duration"]
            existing["negated"] = existing["negated"] and item["negated"]
            if item["source"] == "gemini":
                existing["source"] = "gemini+lexicon"
                existing["quote"] = item["quote"] or existing["quote"]
        else:
            combined[key] = dict(item)

    present = [item for item in combined.values() if not item["negated"]]
    denied = [item["symptom"] for item in combined.values() if item["negated"]]

    overall_duration = detect_duration(message) or next(
        (item["duration"] for item in present if item["duration"]), None
    )
    ranking = {"severe": 3, "moderate": 2, "mild": 1}
    overall_severity = max(
        (item["severity"] for item in present if item["severity"]),
        key=lambda level: ranking.get(level, 0),
        default=None,
    )

    present.sort(key=lambda item: item["symptom"])
    return {
        "symptoms": present,
        "denied": sorted(denied),
        "duration": overall_duration,
        "severity": overall_severity,
        "method": "gemini+lexicon" if gemini_hits else "lexicon",
    }


def extract_symptoms(message):
    """Backwards-compatible helper: plain list of symptom names."""
    return [item["symptom"] for item in analyse(message)["symptoms"]]
