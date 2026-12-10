"""The assessment pipeline - one turn from words (and images) to an explained answer.

    text (+ images)
        -> symptom analysis      llm/symptom_extractor.py   (feature 1)
        -> image analysis        llm/vision.py              (feature 2)
        -> FAISS retrieval       rag/retrieve.py            (features 3, 4)
        -> explanation           xai/explainer.py           (features 7, 8)
        -> triage + generation   llm/response_generator.py  (feature 6)
        -> OTC self-care         meds/recommender.py
        -> outcome model         ml/outcome_model.py

Every stage is optional-safe: if Gemini, FAISS, sentence-transformers or the
trained model are missing, that layer degrades instead of failing.
"""
from __future__ import annotations

import logging
import time

import config
from app.services.llm import gemini_client, vision
from app.services.llm.response_generator import assess_triage, generate_response
from app.services.llm.symptom_extractor import analyse
from app.services.meds import recommender
from app.services.ml import outcome_model
from app.services.rag.retrieve import retrieval_info, retrieve_documents
from app.services.xai.explainer import explain
from app.utils.validation import ValidationError


logger = logging.getLogger(__name__)


def run_assessment(message, uploads=(), profile=None):
    """Run the full pipeline and return the JSON-serialisable result."""
    started = time.perf_counter()
    profile = profile or {}

    # Feature 2 - multimodal input.
    image_analysis = vision.analyse_images(list(uploads), message) if uploads else None
    if image_analysis:
        reports = image_analysis["reports"]
        rejected = [report for report in reports if not report.get("ok")]
        if rejected and len(rejected) == len(reports):
            raise ValidationError(rejected[0].get("error", "Image could not be processed."), "images")

    # Feature 1 - natural-language symptom analysis.
    analysis = analyse(message)
    image_findings = image_analysis["findings"] if image_analysis else []

    # Features 3 & 4 - RAG retrieval over the FAISS index.
    query_parts = [message] + [item["symptom"] for item in analysis["symptoms"]] + image_findings
    documents = retrieve_documents(" ".join(part for part in query_parts if part))

    # Features 7 & 8 - explanation and symptom-to-evidence mapping.
    explanation = explain(analysis, documents, image_findings, message=message)

    # Safety triage, then feature 6 - evidence-grounded generation.
    triage = assess_triage(message, analysis, explanation)
    reply = generate_response(message, analysis, documents, explanation, image_analysis, triage)

    # OTC self-care guidance, gated on triage and profile.
    relief = recommender.suggest(analysis, explanation, triage, profile)

    outcome = outcome_model.predict(analysis, profile) if outcome_model.is_available() else None

    elapsed = round((time.perf_counter() - started) * 1000)
    logger.info(
        "turn: %d symptom(s), %d doc(s), %d candidate(s), %d relief option(s), triage=%s, %dms",
        len(analysis["symptoms"]), len(documents), len(explanation["candidates"]),
        len(relief["options"]), triage["level"], elapsed,
    )

    return {
        "response": reply["text"],
        "generator": reply["generator"],
        "citations": reply["citations"],
        "symptoms": [item["symptom"] for item in analysis["symptoms"]],
        "analysis": analysis,
        "triage": triage,
        "explanation": explanation,
        "evidence": documents,
        "image": image_analysis,
        "relief": relief,
        "outcome": outcome,
        "meta": {
            "elapsed_ms": elapsed,
            "retrieval": retrieval_info(),
            "gemini": gemini_client.status(),
            "disclaimer": config.DISCLAIMER,
        },
    }


def system_status():
    """Subsystem status - drives the capability chips and the About page."""
    retrieval = retrieval_info()
    gemini = gemini_client.status()
    return {
        "status": "ok",
        "gemini": gemini,
        "retrieval": retrieval,
        "outcome_model": {"available": outcome_model.is_available()},
        "medicines": {"count": len(recommender.load_medicines())},
        "features": {
            "text_symptom_analysis": True,
            "multimodal_input": gemini["available"],
            "rag_retrieval": retrieval.get("documents", 0) > 0,
            "faiss_search": retrieval.get("engine") == "faiss",
            "evidence_grounded": True,
            "explainable_ai": True,
            "symptom_evidence_mapping": True,
            "otc_guidance": True,
        },
        "disclaimer": config.DISCLAIMER,
    }
