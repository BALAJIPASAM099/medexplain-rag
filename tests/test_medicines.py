"""Safety tests for the medicine recommender and history store.

The gates here are the ones that matter most: an emergency must suppress all
suggestions, a prescription drug must never be suggested, and profile
contraindications must actually remove medicines rather than merely warn.

Run with:
    python -m pytest -q
"""
from __future__ import annotations

from app.services.llm.response_generator import assess_triage
from app.services.llm.symptom_extractor import analyse
from app.services.meds import recommender
from app.services.rag.retrieve import retrieve_documents
from app.services import history
from app.services.xai.explainer import explain


def run(message, profile=None):
    analysis = analyse(message)
    documents = retrieve_documents(message)
    explanation = explain(analysis, documents, message=message)
    triage = assess_triage(message, analysis, explanation)
    return recommender.suggest(analysis, explanation, triage, profile), triage


def names(relief):
    return {option["name"] for option in relief["options"]}


def excluded_names(relief):
    return {item["name"] for item in relief["excluded"]}


# --- Gate 1: emergency suppression ----------------------------------------
def test_emergency_suppresses_all_suggestions():
    relief, triage = run("crushing chest pain spreading to my arm and sweating")
    assert triage["level"] == "emergency"
    assert relief["suppressed"] is True
    assert relief["options"] == []
    assert relief["prescription_notes"] == []


def test_stroke_signs_suppress_suggestions():
    relief, triage = run("slurred speech and weakness on one side")
    assert triage["level"] == "emergency"
    assert relief["suppressed"] is True


# --- Gate 2: prescription medicines are never suggested -------------------
def test_prescription_medicines_are_never_in_options():
    for message in ("fever and a cough for three days", "wheezing and breathless",
                    "sore throat with fever", "burning when I pee"):
        relief, _ = run(message)
        for option in relief["options"]:
            medicine = recommender.get_medicine(option["id"])
            assert medicine["availability"] == "otc", f"{medicine['name']} is not OTC"


def test_prescription_items_appear_only_as_notes():
    relief, _ = run("fever, cough and breathlessness for three days")
    for note in relief["prescription_notes"]:
        medicine = recommender.get_medicine(note["id"])
        assert medicine["availability"] == "prescription"
        assert note["why_prescription"]


def test_antibiotics_are_never_suggested():
    for message in ("sore throat and fever", "cough with green mucus", "burning urination"):
        relief, _ = run(message)
        assert not any("antibiotic" in n.lower() for n in names(relief))


# --- Gate 3: profile exclusions -------------------------------------------
def test_aspirin_excluded_for_children():
    relief, _ = run("fever and body aches", {"age": 8})
    assert not any("Aspirin" in name for name in names(relief))
    assert any("Aspirin" in name for name in excluded_names(relief))


def test_nsaids_excluded_in_pregnancy():
    relief, _ = run("fever and body aches", {"age": 28, "pregnant": True})
    assert not any("Ibuprofen" in name for name in names(relief))


def test_nsaids_excluded_with_ulcer_history():
    relief, _ = run("fever and body aches", {"age": 45, "conditions": "stomach ulcer"})
    assert not any("Ibuprofen" in name for name in names(relief))
    assert not any("Aspirin" in name for name in names(relief))


def test_nsaids_excluded_in_kidney_disease():
    relief, _ = run("fever and body aches", {"age": 55, "conditions": "chronic kidney disease"})
    assert not any(n.startswith(("Ibuprofen", "Aspirin")) for n in names(relief))


def test_allergy_excludes_the_named_medicine():
    relief, _ = run("fever and body aches", {"age": 40, "allergies": "ibuprofen"})
    assert not any("Ibuprofen" in name for name in names(relief))


def test_nsaid_allergy_cross_reacts_to_the_whole_class():
    relief, _ = run("fever and body aches", {"age": 40, "allergies": "ibuprofen"})
    assert not any("Aspirin" in name for name in names(relief)), \
        "an ibuprofen allergy must also exclude aspirin"


def test_unrelated_allergy_does_not_over_exclude():
    relief, _ = run("fever and body aches", {"age": 40, "allergies": "penicillin"})
    assert any("Ibuprofen" in name for name in names(relief))


def test_exclusions_state_their_reason():
    relief, _ = run("fever and body aches", {"age": 8})
    for item in relief["excluded"]:
        assert item["reasons"] and all(reason.strip() for reason in item["reasons"])


# --- Gate 4: suggestions always carry their safety information ------------
def test_every_option_carries_dose_and_cautions():
    relief, _ = run("fever, body aches and a headache")
    assert relief["options"]
    for option in relief["options"]:
        assert option["adult_dose"]
        assert option["why_suggested"]
        assert option["source"]


def test_relief_carries_a_disclaimer():
    relief, _ = run("sore throat and a cough")
    assert relief["disclaimer"]


# --- Relevance ------------------------------------------------------------
def test_suggestions_are_relevant_to_the_symptoms():
    relief, _ = run("sneezing, runny nose and itchy eyes")
    assert any("Cetirizine" in name or "Loratadine" in name for name in names(relief))


def test_weakly_related_medicines_are_filtered_out():
    relief, _ = run("fever, chills and body aches for two days")
    # Nasal decongestant should not surface for a purely systemic presentation.
    assert not any("Xylometazoline" in name for name in names(relief))


def test_unrecognised_input_suggests_nothing():
    relief, _ = run("asdfgh qwerty zzz")
    assert relief["options"] == []


# --- Reference browsing ---------------------------------------------------
def test_formulary_loads_and_is_well_formed():
    medicines = recommender.load_medicines()
    assert len(medicines) >= 20
    for medicine in medicines:
        assert medicine["id"] and medicine["name"] and medicine["source"]
        assert medicine["availability"] in {"otc", "prescription"}
        if medicine["availability"] == "prescription":
            assert medicine.get("why_prescription"), f"{medicine['name']} needs why_prescription"


def test_search_filters_by_availability():
    for medicine in recommender.search(availability="otc"):
        assert medicine["availability"] == "otc"


def test_search_finds_by_brand_name():
    assert any("Paracetamol" in m["name"] for m in recommender.search("crocin"))


def test_get_medicine_returns_none_for_unknown_id():
    assert recommender.get_medicine("med-999") is None


# --- History store --------------------------------------------------------
def test_history_roundtrip_and_session_isolation():
    session = history.new_session_id()
    other = history.new_session_id()

    result = {
        "symptoms": ["fever", "cough"],
        "triage": {"level": "self-care"},
        "explanation": {"candidates": [{"condition": "Influenza", "score": 0.7}]},
    }
    record_id = history.save(session, "fever and cough", result)
    assert record_id

    rows = history.list_for(session)
    assert len(rows) == 1
    assert rows[0]["top_condition"] == "Influenza"

    assert history.list_for(other) == [], "sessions must not see each other's history"
    assert history.get(other, record_id) is None

    detail = history.get(session, record_id)
    assert detail["payload"]["symptoms"] == ["fever", "cough"]

    assert history.delete(session, record_id) is True
    assert history.list_for(session) == []


def test_history_filters_and_stats():
    session = history.new_session_id()
    for level, message in [("emergency", "chest pain"), ("self-care", "runny nose"),
                           ("self-care", "sore throat")]:
        history.save(session, message, {
            "symptoms": [], "triage": {"level": level}, "explanation": {"candidates": []},
        })

    assert len(history.list_for(session, triage_level="self-care")) == 2
    assert len(history.list_for(session, query="chest")) == 1

    stats = history.stats(session)
    assert stats["total"] == 3
    assert stats["by_level"]["self-care"] == 2

    history.clear(session)
    assert history.list_for(session) == []
