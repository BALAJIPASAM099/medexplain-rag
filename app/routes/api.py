"""JSON API. Assessments and history require a signed-in user and are scoped to them."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

import config
from app.services import history
from app.services.assessment import run_assessment, system_status
from app.services.meds import recommender
from app.services.rag.retrieve import load_documents
from app.utils import validation
from app.utils.identity import current_session_id, login_required


bp = Blueprint("api", __name__, url_prefix="/api")


def _not_found():
    return jsonify({"error": "Not found."}), 404


def _read_assessment_request():
    """Accept both JSON and multipart (text + image) submissions."""
    if request.mimetype == "multipart/form-data":
        form = request.form
        return (
            validation.clean_message(form.get("message")),
            validation.clean_uploads(request.files.getlist("images")),
            validation.clean_profile({field: form.get(field) for field in validation.PROFILE_FIELDS}),
            form.get("source") or "chat",
        )

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise validation.ValidationError("Send JSON or multipart form data.")
    return (
        validation.clean_message(payload.get("message")),
        [],
        validation.clean_profile(payload.get("profile") or {}),
        payload.get("source") or "chat",
    )


# --- Assessment -----------------------------------------------------------
@bp.post("/chat")
@login_required
def chat():
    message, uploads, profile, source = _read_assessment_request()
    if not message and not uploads:
        raise validation.ValidationError(
            "Describe what you are experiencing, or attach an image.", "message")

    result = run_assessment(message, uploads, profile)
    result["record_id"] = history.save(
        current_session_id(), message, result, bool(uploads), source)
    return jsonify(result)


@bp.get("/health")
def health():
    return jsonify(system_status())


@bp.get("/knowledge")
def knowledge():
    documents = load_documents()
    return jsonify({"count": len(documents), "documents": documents})


@bp.get("/medicines")
def medicines():
    return jsonify({
        "count": len(recommender.load_medicines()),
        "categories": recommender.categories(),
        "medicines": recommender.search(
            request.args.get("q", ""),
            request.args.get("category") or None,
            request.args.get("availability") or None,
        ),
    })


# --- History --------------------------------------------------------------
@bp.get("/history")
@login_required
def history_list():
    session_id = current_session_id()
    return jsonify({
        "items": history.list_for(
            session_id,
            limit=validation.clean_limit(request.args.get("limit")),
            triage_level=validation.clean_triage_level(request.args.get("level")),
            query=(request.args.get("q") or "").strip()[:100] or None,
        ),
        "stats": history.stats(session_id),
        "levels": list(config.TRIAGE_LEVELS),
    })


@bp.delete("/history")
@login_required
def history_clear():
    return jsonify({"deleted": history.clear(current_session_id())})


@bp.get("/history/<record_id>")
@login_required
def history_detail(record_id):
    record_id = validation.clean_record_id(record_id)
    record = history.get(current_session_id(), record_id) if record_id else None
    return jsonify(record) if record else _not_found()


@bp.patch("/history/<record_id>")
@login_required
def history_update(record_id):
    record_id = validation.clean_record_id(record_id)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "note" not in payload:
        raise validation.ValidationError("Send a JSON body with a note.", "note")

    note = validation.clean_note(payload.get("note"))
    record = history.update_note(current_session_id(), record_id, note) if record_id else None
    return jsonify(record) if record else _not_found()


@bp.delete("/history/<record_id>")
@login_required
def history_delete(record_id):
    record_id = validation.clean_record_id(record_id)
    if not record_id or not history.delete(current_session_id(), record_id):
        return _not_found()
    return jsonify({"deleted": True})
