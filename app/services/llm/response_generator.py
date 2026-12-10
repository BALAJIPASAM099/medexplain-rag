"""Evidence-grounded answer generation.

The model is given ONLY the retrieved knowledge-base documents and the
structured analysis, and is instructed to cite document ids inline. Anything it
cannot support from that context it must decline to assert. When Gemini is
unavailable the deterministic composer below produces an answer assembled
directly from retrieved text, so the response is grounded either way.

Triage runs first and independently of the model: emergency detection is
rule-based on purpose, so it cannot be softened by a generation failure.
"""
from __future__ import annotations

import re

import config
from app.services.llm import gemini_client
from app.services.llm.symptom_extractor import phrase_present


# (regex, human-readable label shown to the user)
EMERGENCY_PATTERNS = (
    (r"can'?t breathe|cannot breathe|trouble breathing|struggling to breathe", "difficulty breathing"),
    (r"chest pain|chest pressure|crushing chest|pain in my chest", "chest pain"),
    (r"blue lips|turning blue", "bluish lips"),
    (r"passed out|fainted|unconscious|collapsed|blacked out", "loss of consciousness"),
    (r"slurred speech|face.{0,15}droop|weakness on one side|one side.{0,15}numb", "stroke warning signs"),
    (r"sudden(?:ly)? confus|worst headache|thunderclap", "sudden neurological change"),
    (r"coughing (?:up )?blood|vomiting blood|bleeding (?:heavily|won'?t stop)", "significant bleeding"),
    (r"throat.{0,15}swell|tongue.{0,15}swell|face.{0,15}swell|lips?.{0,15}swell|throat.{0,15}clos|anaphyla",
     "swelling of the face or airway"),
    (r"seizure|convulsion|fitting", "seizure"),
    (r"suicid|kill myself|end my life|harm myself|want to die", "thoughts of self-harm"),
)

CRISIS_SUPPORT = (
    "If you are thinking about harming yourself, please reach out right now to a "
    "crisis line in your country, or go to your nearest emergency department. "
    "In India, Tele-MANAS is available free on 14416. You deserve support from a real person."
)

EMERGENCY_SYMPTOMS = {
    "difficulty breathing", "chest pain", "blue lips", "slurred speech",
    "sudden confusion", "weakness on one side", "collapse", "fainting",
    "throat swelling", "seizure",
}

# Individually ambiguous, jointly alarming. Chest tightness alone is often
# anxiety or asthma; paired with breathlessness it warrants emergency triage.
EMERGENCY_COMBINATIONS = (
    ({"chest tightness", "chest pain"}, {"shortness of breath", "difficulty breathing"},
     "chest tightness with breathlessness"),
    ({"facial swelling", "throat swelling", "hives"}, {"difficulty breathing", "shortness of breath", "wheezing"},
     "possible anaphylaxis"),
    ({"fever"}, {"stiff neck"}, "fever with a stiff neck"),
)

URGENT_SYMPTOMS = {
    "shortness of breath", "high fever", "severe headache", "rapid breathing",
    "spreading redness", "blood in stool", "facial swelling", "stiff neck",
    "severe dehydration", "confusion",
}

TRIAGE_COPY = {
    "emergency": {
        "level": "emergency",
        "headline": "This may be a medical emergency.",
        "action": (
            "Call your local emergency number or go to the nearest emergency department now. "
            "Do not wait for an online answer, and do not drive yourself if you feel unwell."
        ),
    },
    "urgent": {
        "level": "urgent",
        "headline": "This should be assessed today.",
        "action": (
            "Contact your doctor, an urgent care service, or a medical helpline today. "
            "Seek emergency care immediately if symptoms worsen quickly."
        ),
    },
    "routine": {
        "level": "routine",
        "headline": "Worth a clinical opinion soon.",
        "action": (
            "Book an appointment with your doctor in the next few days, and sooner if "
            "things change or get worse."
        ),
    },
    "self-care": {
        "level": "self-care",
        "headline": "This usually settles with self-care.",
        "action": (
            "Monitor how you feel, rest, and stay hydrated. Contact a clinician if "
            "symptoms persist beyond a week, worsen, or new symptoms appear."
        ),
    },
}


GENERATION_PROMPT = """You are MedExplain-RAG, a careful preliminary health information assistant.

Answer using ONLY the RETRIEVED EVIDENCE below. If the evidence does not cover
something, say so plainly instead of filling the gap from memory.

PATIENT MESSAGE:
{message}

STRUCTURED ANALYSIS:
- Reported symptoms: {symptoms}
- Explicitly denied: {denied}
- Duration: {duration}
- Severity: {severity}
{image_block}
LEADING CANDIDATE CONDITIONS (already ranked by the explainability engine):
{candidates}

RETRIEVED EVIDENCE:
{evidence}

TRIAGE DECISION (already made by a rule-based safety layer - do not contradict it):
{triage}

Write the reply in this structure, using plain language a non-medical reader
understands, and no markdown headings:

1. One sentence acknowledging what the person described.
2. What the evidence suggests, citing document ids inline like [kb-002]. Name
   the candidate conditions as possibilities, never as a diagnosis.
3. What they should do next, consistent with the triage decision.
4. Which specific changes should prompt them to seek care sooner.

Rules:
- Every clinical claim must carry a [kb-xxx] citation from the retrieved evidence.
- Never state a definitive diagnosis, and never prescribe a specific drug or dose.
- Do not invent statistics, studies, or document ids.
- Keep it under 220 words. Warm, direct, not alarming.
"""


# --- Triage ---------------------------------------------------------------
def assess_triage(message, analysis, explanation):
    """Rule-based urgency. Deliberately independent of the LLM."""
    lowered = (message or "").lower()
    reported = {item["symptom"] for item in analysis.get("symptoms", [])}
    denied = set(analysis.get("denied", []))

    phrase_triggers = [
        label for pattern, label in EMERGENCY_PATTERNS
        if phrase_present(pattern, lowered)
    ]
    active = reported - denied
    symptom_triggers = sorted(active & EMERGENCY_SYMPTOMS)
    combination_triggers = [
        label for left, right, label in EMERGENCY_COMBINATIONS
        if (active & left) and (active & right)
    ]

    if phrase_triggers or symptom_triggers or combination_triggers:
        result = dict(TRIAGE_COPY["emergency"])
        merged = list(dict.fromkeys(phrase_triggers + combination_triggers + symptom_triggers))
        result["triggers"] = merged[:4]
        result["why"] = "Emergency warning signs were detected in what you described."
        if "thoughts of self-harm" in merged:
            result["action"] = f"{CRISIS_SUPPORT} {result['action']}"
        return result

    red_flags = [flag["flag"] for flag in explanation.get("red_flags", [])]
    urgent_triggers = sorted(active & URGENT_SYMPTOMS)

    if urgent_triggers or red_flags:
        result = dict(TRIAGE_COPY["urgent"])
        result["triggers"] = urgent_triggers or red_flags[:3]
        result["why"] = "Symptoms were matched to documented warning signs in the knowledge base."
        return result

    top = explanation.get("candidates") or []
    severity = analysis.get("severity")

    if severity == "severe" or (top and top[0]["score"] >= 0.62 and top[0]["category"] in {"emergency", "cardiovascular"}):
        result = dict(TRIAGE_COPY["routine"])
        result["triggers"] = ["severe symptoms reported"] if severity == "severe" else []
        result["why"] = "Severity or the leading candidate condition warrants a clinical opinion."
        return result

    if not reported:
        result = dict(TRIAGE_COPY["routine"])
        result["triggers"] = []
        result["why"] = "No specific symptoms were recognised, so this cannot be triaged confidently."
        return result

    result = dict(TRIAGE_COPY["self-care"])
    result["triggers"] = []
    result["why"] = "No emergency or urgent warning signs were matched."
    return result


# --- Prompt assembly ------------------------------------------------------
def _format_evidence(documents):
    if not documents:
        return "(no documents retrieved)"
    return "\n\n".join(
        f"[{document['id']}] {document['title']} "
        f"(similarity {document.get('score', 0):.2f}, source: {document.get('source', 'n/a')})\n"
        f"{document['content']}"
        for document in documents
    )


def _format_candidates(candidates):
    if not candidates:
        return "(none ranked)"
    return "\n".join(
        f"- {candidate['condition']} - {candidate['confidence_label']} "
        f"(score {candidate['score']:.2f}); matched: "
        f"{', '.join(match['reported'] for match in candidate['matched_symptoms'])}"
        for candidate in candidates
    )


def _image_block(image_analysis):
    if not image_analysis or not image_analysis.get("reports"):
        return ""
    lines = ["- Image analysis:"]
    for report in image_analysis["reports"]:
        if report.get("description"):
            lines.append(f"  * {report['description']}")
        if report.get("findings"):
            lines.append(f"    visible findings: {', '.join(report['findings'])}")
    lines.append("  * Treat image findings as suggestive only; photographs cannot confirm anything.")
    return "\n".join(lines) + "\n"


# --- Deterministic fallback ----------------------------------------------
def _compose_offline(message, analysis, explanation, documents, triage, image_analysis):
    symptoms = [item["symptom"] for item in analysis.get("symptoms", [])]
    parts = []

    if symptoms:
        listed = ", ".join(symptoms[:-1]) + (f" and {symptoms[-1]}" if len(symptoms) > 1 else symptoms[0])
        opening = f"Thanks for describing that. I picked out {listed}"
        if analysis.get("duration"):
            opening += f", going on {analysis['duration']}"
        parts.append(opening + ".")
    else:
        parts.append(
            "I could not pick out specific symptoms from that. Describing what you feel, "
            "where, and how long it has been going on will let me help more."
        )

    if image_analysis and image_analysis.get("reports"):
        for report in image_analysis["reports"]:
            if report.get("description"):
                parts.append(f"From the image you shared: {report['description']}")

    candidates = explanation.get("candidates") or []
    if candidates:
        named = ", ".join(
            f"{candidate['condition']} ({candidate['confidence_label']})"
            for candidate in candidates[:3]
        )
        parts.append(
            f"Based on the retrieved guidance, the patterns that fit best are {named}. "
            "These are possibilities to discuss with a clinician, not a diagnosis."
        )

    for document in documents[:2]:
        parts.append(f"{document['content']} [{document['id']}]")

    parts.append(f"{triage['headline']} {triage['action']}")
    parts.append(config.DISCLAIMER)
    return "\n\n".join(parts)


# --- Public API -----------------------------------------------------------
def generate_response(message, analysis, documents, explanation=None, image_analysis=None, triage=None):
    """Produce the grounded reply. Falls back to deterministic composition."""
    explanation = explanation or {"candidates": [], "red_flags": []}
    triage = triage or assess_triage(message, analysis, explanation)

    symptoms = [item["symptom"] for item in analysis.get("symptoms", [])]

    if gemini_client.is_available():
        prompt = GENERATION_PROMPT.format(
            message=message.strip() or "(no text provided)",
            symptoms=", ".join(symptoms) or "none identified",
            denied=", ".join(analysis.get("denied", [])) or "none",
            duration=analysis.get("duration") or "not stated",
            severity=analysis.get("severity") or "not stated",
            image_block=_image_block(image_analysis),
            candidates=_format_candidates(explanation.get("candidates")),
            evidence=_format_evidence(documents),
            triage=f"{triage['level']} - {triage['headline']} {triage['action']}",
        )
        generated = gemini_client.generate_text(
            prompt,
            temperature=0.25,
            system_instruction=(
                "You are a cautious health information assistant. You ground every claim "
                "in the supplied evidence, cite document ids, and never diagnose."
            ),
        )
        if generated:
            return {
                "text": generated.strip(),
                "grounded": True,
                "generator": "gemini",
                "citations": sorted(set(re.findall(r"kb-\d{3}", generated))),
            }

    text = _compose_offline(message, analysis, explanation, documents, triage, image_analysis)
    return {
        "text": text,
        "grounded": True,
        "generator": "offline-composer",
        "citations": sorted(set(re.findall(r"kb-\d{3}", text))),
    }
