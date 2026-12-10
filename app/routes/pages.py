"""Server-rendered pages."""
from __future__ import annotations

from flask import Blueprint, abort, render_template, request

from app.services import catalog, history
from app.services.assessment import system_status
from app.services.meds import recommender
from app.services.rag.retrieve import retrieval_info
from app.services.xai.explainer import DENIAL_PENALTY, MAX_CONFIDENCE, WEIGHTS
from app.utils import validation
from app.utils.identity import current_session_id, login_required


bp = Blueprint("pages", __name__)


@bp.get("/")
def home():
    return render_template(
        "pages/home.html", active_page="home",
        counts=catalog.corpus_counts(), status=system_status(), weights=WEIGHTS,
        conditions=catalog.condition_names(),
    )


@bp.get("/assess")
@login_required
def assess():
    return render_template("pages/assess.html", active_page="assess")


@bp.get("/checker")
@login_required
def checker():
    return render_template("pages/checker.html", active_page="checker",
                           symptom_groups=catalog.symptom_groups())


@bp.get("/medicines")
def medicines():
    query = request.args.get("q", "").strip()
    category = request.args.get("category") or None
    availability = request.args.get("availability") or None
    return render_template(
        "pages/medicines.html", active_page="medicines",
        medicines=recommender.search(query, category, availability),
        all_categories=recommender.categories(),
        query=query, category=category, availability=availability,
    )


@bp.get("/medicines/<medicine_id>")
def medicine_detail(medicine_id):
    medicine = recommender.get_medicine(medicine_id)
    if medicine is None:
        abort(404)
    return render_template("pages/medicine_detail.html", active_page="medicines",
                           medicine=medicine, related=catalog.related_medicines(medicine))


@bp.get("/conditions")
def conditions():
    query = request.args.get("q", "").strip()
    category = request.args.get("category") or None
    return render_template(
        "pages/conditions.html", active_page="conditions",
        conditions=catalog.search_conditions(query, category),
        all_categories=catalog.condition_categories(),
        symptom_count=catalog.symptom_count(),
        query=query, category=category,
    )


@bp.get("/knowledge")
def knowledge():
    query = request.args.get("q", "").strip()
    category = request.args.get("category") or None
    return render_template(
        "pages/knowledge.html", active_page="knowledge",
        documents=catalog.search_documents(query, category),
        all_categories=catalog.document_categories(),
        retrieval=retrieval_info(),
        query=query, category=category,
    )


@bp.get("/history")
@login_required
def history_page():
    return render_template("pages/history.html", active_page="history")


@bp.get("/history/<record_id>/report")
@login_required
def history_report(record_id):
    """A printable summary of one assessment, to take to a clinician."""
    record_id = validation.clean_record_id(record_id)
    record = history.get(current_session_id(), record_id) if record_id else None
    if record is None:
        abort(404)
    return render_template("pages/report.html", active_page="history", record=record)


@bp.get("/about")
def about():
    status = system_status()
    return render_template(
        "pages/about.html", active_page="about",
        retrieval=status["retrieval"], gemini=status["gemini"],
        weights=WEIGHTS, penalty=DENIAL_PENALTY, max_confidence=MAX_CONFIDENCE,
        medicine_count=status["medicines"]["count"],
        outcome_available=status["outcome_model"]["available"],
    )
