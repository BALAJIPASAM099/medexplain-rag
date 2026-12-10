"""Over-the-counter self-care suggestions, with hard safety gates.

Scope, deliberately drawn:

  * SUGGESTS   over-the-counter options for symptom relief, with label doses,
               contraindications and the point at which to stop self-treating.
  * DESCRIBES  prescription-only medicines - what they are, why they need a
               clinician - without ever recommending one.
  * SUPPRESSES everything when triage is an emergency. Someone with stroke
               signs must read "call an ambulance", not "consider paracetamol".

Gating is layered so a single bug cannot open the gate:

  1. Emergency triage suppresses all suggestions outright.
  2. Only `availability == "otc"` entries can ever be suggested.
  3. Profile rules (age, pregnancy, existing conditions, allergies) remove
     specific medicines and say why they were removed.
  4. Whatever survives is returned with its cautions attached, never bare.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import config


logger = logging.getLogger(__name__)


# Profile-driven exclusions. Each rule: (predicate, medicine id, reason shown).
# Written as data so the gate is auditable at a glance.
EXCLUSION_RULES = (
    (lambda p: p["age"] is not None and p["age"] < 16, "med-003",
     "Aspirin is not used under 16 because of the risk of Reye's syndrome."),
    (lambda p: p["age"] is not None and p["age"] < 12, "med-005",
     "Loperamide is not recommended under 12 without medical advice."),
    (lambda p: p["age"] is not None and p["age"] < 2, "med-018",
     "Menthol and camphor rubs are not used under 2 years old."),
    (lambda p: p["age"] is not None and p["age"] < 1, "med-011",
     "Honey is not given under 12 months because of the risk of infant botulism."),
    (lambda p: p["age"] is not None and p["age"] < 10, "med-014",
     "Hydrocortisone cream needs medical advice for children under 10."),
    (lambda p: p["age"] is not None and p["age"] < 6, "med-012",
     "Dextromethorphan is not recommended under 6 years old."),
    (lambda p: p["age"] is not None and p["age"] >= 12, "med-017",
     "Zinc supplementation for diarrhoea is a paediatric measure, not routine in adults."),

    (lambda p: p["pregnant"], "med-002",
     "Ibuprofen is avoided in pregnancy, particularly in the third trimester."),
    (lambda p: p["pregnant"], "med-003",
     "Aspirin is avoided in pregnancy unless a clinician has specifically advised it."),
    (lambda p: p["pregnant"], "med-016",
     "Iodine-based antiseptics are avoided in pregnancy without advice."),

    (lambda p: "ulcer" in p["conditions"], "med-002",
     "NSAIDs are avoided with a history of stomach ulcer or gastrointestinal bleeding."),
    (lambda p: "ulcer" in p["conditions"], "med-003",
     "NSAIDs are avoided with a history of stomach ulcer or gastrointestinal bleeding."),
    (lambda p: "kidney" in p["conditions"], "med-002",
     "NSAIDs are avoided in kidney disease."),
    (lambda p: "kidney" in p["conditions"], "med-003",
     "NSAIDs are avoided in kidney disease."),
    (lambda p: "kidney" in p["conditions"], "med-006",
     "Magnesium and aluminium antacids accumulate in severe kidney disease."),
    (lambda p: "asthma" in p["conditions"], "med-002",
     "NSAIDs can trigger wheeze in aspirin-sensitive asthma - check with a pharmacist first."),
    (lambda p: "asthma" in p["conditions"], "med-003",
     "NSAIDs can trigger wheeze in aspirin-sensitive asthma - check with a pharmacist first."),
    (lambda p: "liver" in p["conditions"], "med-001",
     "The safe paracetamol dose is lower in liver disease - confirm it with a clinician."),
    (lambda p: "heart" in p["conditions"], "med-010",
     "Decongestant sprays are avoided in heart disease and uncontrolled high blood pressure."),
    (lambda p: "thyroid" in p["conditions"], "med-016",
     "Iodine-based antiseptics are avoided in thyroid disorders."),
)

# Free-text profile conditions normalised to the keys used above.
CONDITION_KEYWORDS = {
    "ulcer": ("ulcer", "gastritis", "gi bleed", "stomach bleed", "acid reflux", "gerd"),
    "kidney": ("kidney", "renal", "dialysis", "nephro"),
    "asthma": ("asthma", "wheeze", "copd"),
    "liver": ("liver", "hepatic", "hepatitis", "cirrhosis"),
    "heart": ("heart", "cardiac", "hypertension", "high blood pressure", "angina"),
    "thyroid": ("thyroid", "hyperthyroid", "hypothyroid", "goitre"),
    "diabetes": ("diabetes", "diabetic"),
    "pregnant": ("pregnant", "pregnancy", "expecting"),
}


@lru_cache(maxsize=1)
def load_medicines():
    try:
        with config.MEDICINES_PATH.open(encoding="utf-8") as handle:
            medicines = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        logger.error("Could not load medicine reference: %s", exc)
        return []

    for position, medicine in enumerate(medicines):
        medicine.setdefault("id", f"med-{position + 1:03d}")
        medicine.setdefault("availability", "prescription")
        for key in ("treats", "conditions", "common_brands", "do_not_use_if",
                    "cautions", "interactions", "side_effects", "stop_and_seek_help"):
            medicine.setdefault(key, [])
    return medicines


def get_medicine(medicine_id):
    return next((m for m in load_medicines() if m["id"] == medicine_id), None)


def categories():
    seen = []
    for medicine in load_medicines():
        if medicine["category"] not in seen:
            seen.append(medicine["category"])
    return seen


# --- Profile normalisation -----------------------------------------------
def normalise_profile(raw):
    """Turn loose form input into the shape the exclusion rules expect."""
    raw = raw or {}

    try:
        age = int(raw.get("age"))
        age = age if 0 <= age <= 120 else None
    except (TypeError, ValueError):
        age = None

    free_text = " ".join(
        str(raw.get(key, "") or "") for key in ("conditions", "history", "notes")
    ).lower()

    conditions = {
        key for key, words in CONDITION_KEYWORDS.items()
        if any(word in free_text for word in words)
    }

    pregnant = bool(raw.get("pregnant")) or "pregnant" in conditions
    conditions.discard("pregnant")

    allergies = [
        item.strip().lower()
        for item in re.split(r"[,;]", str(raw.get("allergies", "") or ""))
        if item.strip()
    ]

    return {
        "age": age,
        "pregnant": pregnant,
        "conditions": conditions,
        "allergies": allergies,
        "raw": raw,
    }


# Allergy to one member of a class implies risk from the others. NSAID
# cross-reactivity is the one that matters most here: someone who reacts to
# ibuprofen can react to aspirin, so naming one has to exclude the class.
CROSS_REACTIVE_CLASSES = {
    "nsaid": {
        "nsaid", "nsaids", "ibuprofen", "aspirin", "acetylsalicylic", "naproxen",
        "diclofenac", "aceclofenac", "ketoprofen", "mefenamic", "indomethacin",
        "brufen", "combiflam", "disprin", "ecosprin", "advil", "nurofen",
    },
}


def _allergy_conflict(medicine, allergies):
    """Does a stated allergy rule this medicine out, directly or by class?"""
    haystack = f"{medicine['name']} {medicine.get('drug_class', '')}".lower()

    for allergy in allergies:
        if len(allergy) < 4:
            continue

        if allergy in haystack:
            return allergy

        for class_name, members in CROSS_REACTIVE_CLASSES.items():
            if class_name not in haystack:
                continue
            if any(member in allergy or allergy in member for member in members):
                return f"{allergy} ({class_name.upper()} cross-reactivity)"

    return None


# --- Matching -------------------------------------------------------------
# A medicine has to earn its place. Matching a condition the patient probably
# does not have is how "you have a cold" turns into five unnecessary products.
RELEVANCE_FLOOR = 0.35


def _relevance(medicine, symptoms, condition_scores):
    """Score a medicine against the reported symptoms and ranked conditions.

    A condition match inherits that condition's own confidence, so a medicine
    tied only to a weak fourth-place candidate scores below the floor and is
    dropped rather than padding the list.
    """
    matched_symptoms = sorted(
        {s for s in symptoms if s in {t.lower() for t in medicine["treats"]}}
    )
    matched_conditions = sorted(
        {c for c in condition_scores if c in {x.lower() for x in medicine["conditions"]}}
    )
    if not matched_symptoms and not matched_conditions:
        return None

    symptom_part = min(len(matched_symptoms) / 2, 1.0)
    condition_part = max((condition_scores[c] for c in matched_conditions), default=0.0)
    score = 0.6 * symptom_part + 0.4 * condition_part

    return {
        "matched_symptoms": matched_symptoms,
        "matched_conditions": matched_conditions,
        "score": round(min(score, 1.0), 3),
    }


def suggest(analysis, explanation, triage, profile=None):
    """Return OTC options, prescription notes, and what was filtered out."""
    profile = normalise_profile(profile)
    level = (triage or {}).get("level", "routine")

    # Gate 1 - never suggest self-treatment during an emergency.
    if level == "emergency":
        return {
            "suppressed": True,
            "reason": (
                "Medicine suggestions are withheld because the symptoms described "
                "need emergency assessment, not self-treatment. Taking something at "
                "home now could delay the care that matters."
            ),
            "options": [],
            "prescription_notes": [],
            "excluded": [],
            "profile_applied": _profile_summary(profile),
        }

    symptoms = {item["symptom"].lower() for item in analysis.get("symptoms", [])}
    symptoms |= {f.lower() for f in (explanation or {}).get("observed", []) if f}
    condition_scores = {
        candidate["condition"].lower(): float(candidate.get("score", 0.0))
        for candidate in (explanation or {}).get("candidates", [])
    }

    options, excluded, prescription_notes = [], [], []

    for medicine in load_medicines():
        relevance = _relevance(medicine, symptoms, condition_scores)
        if relevance is None or relevance["score"] < RELEVANCE_FLOOR:
            continue

        # Gate 2 - prescription medicines are described, never suggested.
        if medicine["availability"] != "otc":
            prescription_notes.append({
                "id": medicine["id"],
                "name": medicine["name"],
                "drug_class": medicine.get("drug_class"),
                "why_prescription": medicine.get("why_prescription", ""),
                "matched_conditions": relevance["matched_conditions"],
                "source": medicine.get("source"),
            })
            continue

        # Gate 3 - profile-based exclusions.
        reasons = [
            reason for predicate, medicine_id, reason in EXCLUSION_RULES
            if medicine_id == medicine["id"] and predicate(profile)
        ]
        allergy = _allergy_conflict(medicine, profile["allergies"])
        if allergy:
            reasons.append(f"You listed an allergy to '{allergy}'.")

        if reasons:
            excluded.append({
                "id": medicine["id"],
                "name": medicine["name"],
                "reasons": reasons,
            })
            continue

        # Gate 4 - always carry the safety information with the suggestion.
        options.append({
            "id": medicine["id"],
            "name": medicine["name"],
            "category": medicine["category"],
            "drug_class": medicine.get("drug_class"),
            "common_brands": medicine.get("common_brands", [])[:3],
            "adult_dose": medicine.get("adult_dose"),
            "child_dose": medicine.get("child_dose"),
            "how_it_works": medicine.get("how_it_works"),
            "do_not_use_if": medicine.get("do_not_use_if", []),
            "cautions": medicine.get("cautions", [])[:3],
            "stop_and_seek_help": medicine.get("stop_and_seek_help", [])[:3],
            "source": medicine.get("source"),
            "why_suggested": _why(medicine, relevance),
            **relevance,
        })

    options.sort(key=lambda item: item["score"], reverse=True)

    seen = set()
    prescription_notes = [
        note for note in prescription_notes
        if not (note["id"] in seen or seen.add(note["id"]))
    ]

    return {
        "suppressed": False,
        "reason": None,
        "options": options[:5],
        "prescription_notes": prescription_notes[:3],
        "excluded": excluded,
        "profile_applied": _profile_summary(profile),
        "disclaimer": (
            "These are general over-the-counter options for symptom relief, not a "
            "prescription. Read the label, check it against anything else you take, "
            "and ask a pharmacist if you are unsure - they are free to talk to."
        ),
    }


def _why(medicine, relevance):
    parts = []
    if relevance["matched_symptoms"]:
        listed = ", ".join(relevance["matched_symptoms"])
        parts.append(f"You reported {listed}, which this is used for.")
    if relevance["matched_conditions"]:
        listed = ", ".join(c.title() for c in relevance["matched_conditions"])
        parts.append(f"It is commonly used in {listed}.")
    return " ".join(parts)


def _profile_summary(profile):
    bits = []
    if profile["age"] is not None:
        bits.append(f"age {profile['age']}")
    if profile["pregnant"]:
        bits.append("pregnancy")
    if profile["conditions"]:
        bits.append(", ".join(sorted(profile["conditions"])))
    if profile["allergies"]:
        bits.append(f"allergies: {', '.join(profile['allergies'])}")
    return "; ".join(bits) or None


# --- Reference browsing ---------------------------------------------------
def search(query="", category=None, availability=None):
    """Filter the formulary for the Medicines page."""
    query = (query or "").strip().lower()
    results = []

    for medicine in load_medicines():
        if category and medicine["category"] != category:
            continue
        if availability and medicine["availability"] != availability:
            continue
        if query:
            haystack = " ".join([
                medicine["name"],
                medicine.get("drug_class", ""),
                medicine["category"],
                " ".join(medicine.get("common_brands", [])),
                " ".join(medicine.get("treats", [])),
                " ".join(medicine.get("conditions", [])),
            ]).lower()
            if query not in haystack:
                continue
        results.append(medicine)

    results.sort(key=lambda m: (m["availability"] != "otc", m["name"]))
    return results
