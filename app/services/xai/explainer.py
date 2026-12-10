"""Explainable reasoning: why was this condition suggested?

Nothing here is a black box. Every candidate condition carries the exact
symptoms that supported it, the retrieved documents that back those symptoms,
the typical symptoms that were NOT reported, and an arithmetic score breakdown
the interface renders as-is.

Scoring (all components in 0..1, weights declared in WEIGHTS):

  coverage     how much of the condition's typical picture the patient reported
  specificity  how much of what the patient reported this condition explains
  evidence     strongest retrieval similarity among documents naming it
  penalty      symptoms the patient explicitly denied that are typical of it

  raw = w.coverage*coverage + w.specificity*specificity + w.evidence*evidence
  score = max(0, raw - penalty)

Confidence is deliberately capped and labelled. This is a triage aid, not a
diagnosis, and the ranking should never read as clinical certainty.
"""
from __future__ import annotations

import logging
import re
from functools import lru_cache

import pandas as pd

import config
from app.services.llm.symptom_extractor import phrase_present


logger = logging.getLogger(__name__)


WEIGHTS = {"coverage": 0.40, "specificity": 0.30, "evidence": 0.30}
DENIAL_PENALTY = 0.12
MAX_CONFIDENCE = 0.92

CONFIDENCE_BANDS = (
    (0.62, "strong match", "The reported pattern lines up closely with this condition."),
    (0.40, "possible match", "Several reported symptoms fit, but the picture is incomplete."),
    (0.20, "weak match", "Only a limited overlap - treat this as background information."),
    (0.00, "insufficient evidence", "Too little overlap to suggest this with any confidence."),
)


# --- Condition catalogue --------------------------------------------------
@lru_cache(maxsize=1)
def load_conditions():
    """Condition -> typical symptom set, from the curated dataset."""
    try:
        frame = pd.read_csv(config.CONDITIONS_PATH)
    except (FileNotFoundError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        logger.error("Could not load condition catalogue: %s", exc)
        return []

    conditions = []
    for _, row in frame.iterrows():
        symptoms = [item.strip().lower() for item in str(row.get("symptoms", "")).split(",")]
        symptoms = [item for item in symptoms if item]
        if not symptoms:
            continue
        conditions.append({
            "condition": str(row.get("condition", "")).strip(),
            "symptoms": symptoms,
            "onset": str(row.get("onset", "") or "").strip() or None,
            "category": str(row.get("category", "") or "general").strip(),
        })
    return conditions


def _tokens(term):
    return {token for token in re.split(r"[^a-z0-9]+", term.lower()) if len(token) > 2}


def _matches(reported, typical):
    """True when a reported symptom and a typical symptom mean the same thing."""
    if reported == typical:
        return True
    if reported in typical or typical in reported:
        return True
    left, right = _tokens(reported), _tokens(typical)
    if not left or not right:
        return False
    overlap = left & right
    # Require meaningful overlap, not a single shared filler token.
    return bool(overlap) and len(overlap) >= min(len(left), len(right))


def _band(score):
    for threshold, label, note in CONFIDENCE_BANDS:
        if score >= threshold:
            return label, note
    return CONFIDENCE_BANDS[-1][1], CONFIDENCE_BANDS[-1][2]


# --- Evidence linking -----------------------------------------------------
def _evidence_for(condition_name, symptoms, documents):
    """Retrieved documents that mention the condition or its symptoms."""
    linked = []
    for document in documents:
        names = [str(item).lower() for item in document.get("conditions", [])]
        doc_symptoms = [str(item).lower() for item in document.get("symptoms", [])]
        haystack = f"{document.get('title', '')} {document.get('content', '')}".lower()

        names_condition = condition_name.lower()
        by_name = any(names_condition in name or name in names_condition for name in names)
        by_text = names_condition in haystack
        shared = [
            symptom for symptom in symptoms
            if any(_matches(symptom, candidate) for candidate in doc_symptoms)
        ]

        if not (by_name or by_text or shared):
            continue

        relevance = float(document.get("score", 0.0))
        if by_name or by_text:
            relevance += 0.15  # a document naming the condition is stronger support

        linked.append({
            "id": document.get("id"),
            "title": document.get("title"),
            "source": document.get("source"),
            "category": document.get("category"),
            "similarity": round(float(document.get("score", 0.0)), 3),
            "relevance": round(min(relevance, 1.0), 3),
            "names_condition": bool(by_name or by_text),
            "shared_symptoms": shared,
            "excerpt": _excerpt(document.get("content", ""), symptoms),
        })

    linked.sort(key=lambda item: item["relevance"], reverse=True)
    return linked[:3]


def _excerpt(content, symptoms, limit=260):
    """Pull the sentence that actually mentions a reported symptom."""
    sentences = re.split(r"(?<=[.!?])\s+", content.strip())
    for sentence in sentences:
        lowered = sentence.lower()
        if any(symptom in lowered for symptom in symptoms):
            return sentence[:limit].strip()
    return (sentences[0] if sentences else content)[:limit].strip()


# --- Main entry point -----------------------------------------------------
def explain(analysis, documents, image_findings=None, top_n=4, message=""):
    """Rank candidate conditions and justify each one."""
    reported = [item["symptom"] for item in analysis.get("symptoms", [])]
    denied = list(analysis.get("denied", []))
    image_findings = list(image_findings or [])

    observed = reported + [f for f in image_findings if f not in reported]
    if not observed:
        return {
            "candidates": [],
            "symptom_map": [],
            "red_flags": _red_flags(observed, documents, message),
            "weights": WEIGHTS,
            "observed": [],
            "note": "No recognisable symptoms were described, so no condition can be ranked.",
        }

    candidates = []
    for entry in load_conditions():
        typical = entry["symptoms"]

        matched = []
        for symptom in observed:
            hit = next((t for t in typical if _matches(symptom, t)), None)
            if hit:
                matched.append({
                    "reported": symptom,
                    "typical": hit,
                    "from_image": symptom in image_findings and symptom not in reported,
                })
        if not matched:
            continue

        contradicting = [
            symptom for symptom in denied
            if any(_matches(symptom, t) for t in typical)
        ]
        matched_typical = {item["typical"] for item in matched}
        missing = [item for item in typical if item not in matched_typical]

        coverage = len(matched_typical) / len(typical)
        specificity = len(matched) / len(observed)
        evidence = _evidence_for(entry["condition"], [m["reported"] for m in matched], documents)
        evidence_score = max((item["relevance"] for item in evidence), default=0.0)

        raw = (
            WEIGHTS["coverage"] * coverage
            + WEIGHTS["specificity"] * specificity
            + WEIGHTS["evidence"] * evidence_score
        )
        penalty = DENIAL_PENALTY * len(contradicting)
        score = max(0.0, min(raw - penalty, MAX_CONFIDENCE))
        label, note = _band(score)

        candidates.append({
            "condition": entry["condition"],
            "category": entry["category"],
            "onset": entry["onset"],
            "score": round(score, 3),
            "confidence_label": label,
            "confidence_note": note,
            "matched_symptoms": matched,
            "missing_symptoms": missing[:5],
            "contradicting_symptoms": contradicting,
            "evidence": evidence,
            "breakdown": {
                "coverage": {
                    "value": round(coverage, 3),
                    "weight": WEIGHTS["coverage"],
                    "detail": f"{len(matched_typical)} of {len(typical)} typical symptoms reported",
                },
                "specificity": {
                    "value": round(specificity, 3),
                    "weight": WEIGHTS["specificity"],
                    "detail": f"explains {len(matched)} of {len(observed)} reported symptoms",
                },
                "evidence": {
                    "value": round(evidence_score, 3),
                    "weight": WEIGHTS["evidence"],
                    "detail": (
                        f"strongest of {len(evidence)} retrieved document(s)"
                        if evidence else "no supporting document retrieved"
                    ),
                },
                "penalty": {
                    "value": round(penalty, 3),
                    "detail": (
                        f"patient denied: {', '.join(contradicting)}"
                        if contradicting else "no contradicting symptoms"
                    ),
                },
            },
            "reasoning": _reasoning(entry["condition"], matched, missing, contradicting, evidence),
        })

    candidates.sort(key=lambda item: item["score"], reverse=True)
    candidates = [item for item in candidates if item["score"] > 0][:top_n]

    return {
        "candidates": candidates,
        "symptom_map": build_symptom_map(observed, candidates, documents, image_findings),
        "red_flags": _red_flags(observed, documents, message),
        "weights": WEIGHTS,
        "observed": observed,
        "note": None,
    }


def _reasoning(condition, matched, missing, contradicting, evidence):
    """One plain-language paragraph: the 'why' behind the ranking."""
    names = [item["reported"] for item in matched]
    listed = ", ".join(names[:-1]) + (f" and {names[-1]}" if len(names) > 1 else names[0])

    parts = [f"{condition} was suggested because you reported {listed}, which appear in its typical pattern."]

    from_image = [item["reported"] for item in matched if item["from_image"]]
    if from_image:
        parts.append(f"{', '.join(from_image).capitalize()} came from the image you uploaded.")

    if evidence:
        titles = ", ".join(f'"{item["title"]}"' for item in evidence[:2])
        parts.append(f"This is supported by retrieved guidance: {titles}.")
    else:
        parts.append("No retrieved document directly backs this, so confidence is limited.")

    if missing:
        parts.append(f"You did not mention {', '.join(missing[:3])}, which are also typical.")

    if contradicting:
        parts.append(f"You ruled out {', '.join(contradicting)}, which lowers this ranking.")

    return " ".join(parts)


def build_symptom_map(observed, candidates, documents, image_findings=None):
    """Feature 8: symptom -> supporting evidence -> possible condition."""
    image_findings = set(image_findings or [])
    chains = []

    for symptom in observed:
        conditions = [
            {"condition": candidate["condition"], "score": candidate["score"]}
            for candidate in candidates
            if any(match["reported"] == symptom for match in candidate["matched_symptoms"])
        ]

        evidence = []
        for document in documents:
            doc_symptoms = [str(item).lower() for item in document.get("symptoms", [])]
            if any(_matches(symptom, candidate) for candidate in doc_symptoms):
                evidence.append({
                    "id": document.get("id"),
                    "title": document.get("title"),
                    "source": document.get("source"),
                    "similarity": round(float(document.get("score", 0.0)), 3),
                })
            if len(evidence) == 2:
                break

        chains.append({
            "symptom": symptom,
            "origin": "image" if symptom in image_findings else "text",
            "evidence": evidence,
            "conditions": conditions[:3],
            "unresolved": not conditions,
        })

    chains.sort(key=lambda chain: (chain["unresolved"], -len(chain["conditions"])))
    return chains


def _red_flags(observed, documents, message=""):
    """Emergency indicators present in the report, cited to their document.

    Matching here is deliberately stricter than condition matching. A red flag
    only fires when the patient's wording is at least as specific as the flag:
    reporting "headache" must not trigger "sudden severe headache". Concretely,
    every meaningful token of the flag has to be present - either in one
    reported symptom, or verbatim in the original message.
    """
    text = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (message or "").lower()))
    observed_tokens = [_tokens(symptom) for symptom in observed]

    flags = []
    seen = set()
    for document in documents:
        for flag in document.get("red_flags", []):
            flag_text = str(flag).lower().strip()
            if not flag_text or flag_text in seen:
                continue

            flag_tokens = _tokens(flag_text)
            if not flag_tokens:
                continue

            in_message = phrase_present(re.escape(flag_text), text)
            in_symptom = any(flag_tokens <= tokens for tokens in observed_tokens)
            if not (in_message or in_symptom):
                continue

            seen.add(flag_text)
            flags.append({
                "flag": flag_text,
                "source_id": document.get("id"),
                "source_title": document.get("title"),
                "matched_on": "message" if in_message else "symptom",
            })
    return flags
