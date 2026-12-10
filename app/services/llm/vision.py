"""Multimodal input: analyse uploaded images alongside the text complaint.

Gemini vision describes what is visible and maps it onto the same canonical
symptom vocabulary the text pipeline uses, so image findings flow into
retrieval and the explanation exactly like typed symptoms do.

Without a Gemini key the module still validates and describes the upload, but
reports honestly that visual analysis is unavailable rather than guessing.
"""
from __future__ import annotations

import io
import json
import logging
import re

import config
from app.services.llm import gemini_client


logger = logging.getLogger(__name__)


VISION_PROMPT = """You are assisting a preliminary, non-diagnostic health assessment.
Look at the image the patient uploaded.

{context}

Return ONLY JSON in this shape:
{{"description": "<two sentences describing objectively what is visible>",
  "findings": ["<lowercase clinical observation terms, e.g. redness, swelling, rash>"],
  "body_region": "<region shown, or null>",
  "concerns": ["<visible features that warrant clinical attention>"],
  "quality": "clear"|"unclear",
  "limitations": "<one sentence on what this image cannot show>"}}

Rules:
- Describe only what is actually visible. Never state a diagnosis.
- If the image is not health-related, set findings to [] and say so in description.
- Use terms from this vocabulary where they fit: redness, swelling, rash, hives,
  itching, pus, blistering, discolouration, dry skin, scaly patches, wound,
  bruising, spreading redness, lesion, pale skin.
"""


def validate(mime_type, payload):
    """Return an error string, or None when the upload is acceptable."""
    if mime_type not in config.ALLOWED_IMAGE_TYPES:
        allowed = ", ".join(sorted(t.split("/")[1] for t in config.ALLOWED_IMAGE_TYPES))
        return f"Unsupported image type. Please upload one of: {allowed}."
    if not payload:
        return "The uploaded image was empty."
    if len(payload) > config.MAX_CONTENT_LENGTH:
        return f"Image is larger than the {config.MAX_UPLOAD_MB} MB limit."
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(payload))
        image.verify()
    except ImportError:
        pass  # Pillow optional; Gemini validates server-side anyway
    except Exception:
        return "That file could not be read as an image."
    return None


def _describe_locally(payload):
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(payload))
        return f"{image.format} image, {image.width}x{image.height} pixels."
    except Exception:
        return "Image received."


def _parse_json_object(raw):
    if not raw:
        return None
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def analyse_image(payload, mime_type, message=""):
    """Analyse one image, optionally in the context of the typed complaint."""
    error = validate(mime_type, payload)
    if error:
        return {"ok": False, "error": error, "findings": []}

    if not gemini_client.is_available():
        return {
            "ok": True,
            "available": False,
            "description": _describe_locally(payload),
            "findings": [],
            "body_region": None,
            "concerns": [],
            "quality": "unclear",
            "limitations": (
                "Visual analysis needs a Gemini API key. Add GEMINI_API_KEY to .env "
                "to enable image understanding."
            ),
        }

    context = (
        f'The patient also wrote: "{message.strip()}"'
        if message.strip()
        else "The patient uploaded this image without additional text."
    )
    raw = gemini_client.generate_text(
        VISION_PROMPT.format(context=context),
        images=[(mime_type, payload)],
        temperature=0.1,
        system_instruction="You are a careful medical image describer. You output JSON only.",
    )

    parsed = _parse_json_object(raw)
    if parsed is None:
        return {
            "ok": True,
            "available": False,
            "description": _describe_locally(payload),
            "findings": [],
            "body_region": None,
            "concerns": [],
            "quality": "unclear",
            "limitations": "The image could not be analysed. Please try a clearer photo.",
        }

    findings = [
        str(item).strip().lower()
        for item in parsed.get("findings", [])
        if str(item).strip()
    ][:8]

    return {
        "ok": True,
        "available": True,
        "description": str(parsed.get("description", "")).strip(),
        "findings": findings,
        "body_region": parsed.get("body_region") or None,
        "concerns": [str(item).strip() for item in parsed.get("concerns", []) if str(item).strip()][:5],
        "quality": parsed.get("quality", "clear"),
        "limitations": str(parsed.get("limitations", "")).strip()
        or "A photograph cannot show depth, warmth, pain, or how the problem is changing.",
    }


def analyse_images(uploads, message=""):
    """Analyse every upload and merge their findings.

    `uploads` is a list of (filename, mime_type, bytes).
    """
    reports = []
    for filename, mime_type, payload in uploads:
        report = analyse_image(payload, mime_type, message)
        report["filename"] = filename
        reports.append(report)

    merged, seen = [], set()
    for report in reports:
        for finding in report.get("findings", []):
            if finding not in seen:
                seen.add(finding)
                merged.append(finding)

    return {"reports": reports, "findings": merged}
