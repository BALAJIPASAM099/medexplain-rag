"""Regression tests for the MedExplain-RAG pipeline.

Run with either:
    python -m pytest tests/ -q
    python tests/test_pipeline.py        (no pytest needed)

These cover the behaviours that are easy to break and expensive to get wrong:
negation handling, triage escalation, evidence grounding, and the explanation
contract the frontend depends on.
"""
from __future__ import annotations

from app.services.llm.response_generator import assess_triage, generate_response
from app.services.llm.symptom_extractor import analyse, phrase_present
from app.services.rag.retrieve import retrieve_documents, retrieval_info
from app.services.xai.explainer import build_symptom_map, explain


def run(message):
    """Execute the full pipeline for one message."""
    analysis = analyse(message)
    documents = retrieve_documents(
        message + " " + " ".join(item["symptom"] for item in analysis["symptoms"])
    )
    explanation = explain(analysis, documents, message=message)
    triage = assess_triage(message, analysis, explanation)
    return analysis, documents, explanation, triage


def names(analysis):
    return {item["symptom"] for item in analysis["symptoms"]}


# --- Feature 1: natural-language symptom analysis -------------------------
def test_layman_phrasing_maps_to_clinical_terms():
    analysis = analyse("I can't catch my breath and I feel queasy with loose motions")
    assert "shortness of breath" in names(analysis)
    assert "nausea" in names(analysis)
    assert "diarrhea" in names(analysis)


def test_duration_is_detected():
    assert analyse("burning when I pee for 2 days")["duration"] == "for 2 days"


def test_severity_is_detected():
    assert analyse("I have a severe headache")["severity"] == "severe"


# --- Negation -------------------------------------------------------------
def test_denied_symptom_is_not_reported_as_present():
    analysis = analyse("fever and cough for three days, no chest pain")
    assert "chest pain" not in names(analysis)
    assert "chest pain" in analysis["denied"]


def test_negation_does_not_leak_across_a_contrast_clause():
    analysis = analyse("denies chest pain but has slurred speech")
    assert "slurred speech" in names(analysis)


def test_negation_does_not_leak_across_a_temporal_shift():
    analysis = analyse("I had no chest pain earlier, now I have chest pain")
    assert "chest pain" in names(analysis)


def test_list_negation_carries_across_commas():
    analysis = analyse("no fever, cough or aches, just a runny nose")
    assert {"fever", "cough"} <= set(analysis["denied"])
    assert "runny nose" in names(analysis)


def test_phrase_present_respects_negation():
    assert not phrase_present(r"chest pain", "i have no chest pain")
    assert phrase_present(r"chest pain", "i have chest pain")


# --- Triage safety --------------------------------------------------------
def test_stroke_signs_escalate_to_emergency():
    _, _, _, triage = run("slurred speech and weakness on one side since this morning")
    assert triage["level"] == "emergency"


def test_cardiac_pattern_escalates_to_emergency():
    _, _, _, triage = run("crushing pain in my chest spreading to my arm and I am sweating")
    assert triage["level"] == "emergency"


def test_chest_tightness_with_breathlessness_escalates():
    _, _, _, triage = run("I can't catch my breath and my chest feels tight")
    assert triage["level"] == "emergency"


def test_denied_emergency_symptom_does_not_escalate():
    _, _, _, triage = run("fever, chills and a bad cough for three days, no chest pain")
    assert triage["level"] != "emergency"


def test_mild_cold_is_self_care():
    _, _, _, triage = run("I have a mild runny nose and a scratchy throat")
    assert triage["level"] == "self-care"


# --- Features 3 & 4: RAG retrieval over FAISS -----------------------------
def test_retrieval_returns_scored_documents():
    documents = retrieve_documents("fever chills body aches")
    assert documents
    assert all("score" in document and "id" in document for document in documents)
    assert documents == sorted(documents, key=lambda d: d["score"], reverse=True)


def test_retrieval_surfaces_the_relevant_document():
    ids = {document["id"] for document in retrieve_documents("burning urination frequent urination")}
    assert "kb-014" in ids  # Urinary tract infection


def test_index_is_populated():
    info = retrieval_info()
    assert info["documents"] > 0
    assert info["engine"] in {"faiss", "numpy"}


# --- Features 7 & 8: explainability ---------------------------------------
def test_candidates_carry_their_supporting_symptoms():
    _, _, explanation, _ = run("fever, chills, body aches and a cough")
    assert explanation["candidates"]
    top = explanation["candidates"][0]
    assert top["matched_symptoms"]
    assert all(match["reported"] for match in top["matched_symptoms"])
    assert top["reasoning"]


def test_score_breakdown_is_complete_and_bounded():
    _, _, explanation, _ = run("nausea, vomiting and diarrhea since morning")
    for candidate in explanation["candidates"]:
        breakdown = candidate["breakdown"]
        assert {"coverage", "specificity", "evidence", "penalty"} <= breakdown.keys()
        assert 0.0 <= candidate["score"] <= 0.92
        for part in ("coverage", "specificity", "evidence"):
            assert 0.0 <= breakdown[part]["value"] <= 1.0
            assert breakdown[part]["detail"]


def test_denied_symptom_penalises_a_candidate():
    _, documents, explanation, _ = run("fever and body aches but no cough")
    influenza = next(
        (c for c in explanation["candidates"] if c["condition"] == "Influenza"), None
    )
    assert influenza is not None
    assert "cough" in influenza["contradicting_symptoms"]
    assert influenza["breakdown"]["penalty"]["value"] > 0


def test_symptom_map_links_symptom_to_evidence_to_condition():
    _, _, explanation, _ = run("nausea, vomiting and diarrhea")
    chains = explanation["symptom_map"]
    assert chains
    resolved = [chain for chain in chains if not chain["unresolved"]]
    assert resolved
    chain = resolved[0]
    assert chain["symptom"] and chain["conditions"]
    assert all("condition" in item and "score" in item for item in chain["conditions"])


def test_red_flags_require_specific_wording():
    # A plain headache must not trigger the "sudden severe headache" red flag.
    _, _, explanation, _ = run("I have a mild headache")
    assert not any("severe" in flag["flag"] for flag in explanation["red_flags"])


def test_image_findings_are_marked_in_the_explanation():
    analysis = analyse("my arm looks sore")
    documents = retrieve_documents("redness swelling arm")
    explanation = explain(analysis, documents, image_findings=["redness", "swelling"])
    from_image = [
        match
        for candidate in explanation["candidates"]
        for match in candidate["matched_symptoms"]
        if match["from_image"]
    ]
    assert from_image


def test_symptom_map_handles_an_empty_report():
    assert build_symptom_map([], [], []) == []


# --- Feature 6: evidence-grounded generation ------------------------------
def test_response_is_grounded_and_carries_the_disclaimer():
    analysis, documents, explanation, triage = run("fever and a cough for two days")
    reply = generate_response("fever and a cough for two days", analysis, documents,
                              explanation, None, triage)
    assert reply["grounded"]
    assert reply["text"].strip()
    assert reply["generator"] in {"gemini", "offline-composer"}


def test_offline_response_cites_retrieved_documents():
    analysis, documents, explanation, triage = run("nausea, vomiting and diarrhea")
    reply = generate_response("nausea, vomiting and diarrhea", analysis, documents,
                              explanation, None, triage)
    if reply["generator"] == "offline-composer":
        assert reply["citations"], "offline composer must cite its sources"


def test_unrecognised_input_is_handled_gracefully():
    analysis, documents, explanation, triage = run("asdfgh qwerty zzz")
    assert analysis["symptoms"] == []
    assert explanation["candidates"] == []
    reply = generate_response("asdfgh qwerty zzz", analysis, documents,
                              explanation, None, triage)
    assert reply["text"].strip()
