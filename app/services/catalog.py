"""Read-only reference queries behind the Conditions, Sources and Checker pages."""
from __future__ import annotations

from app.services.meds import recommender
from app.services.rag.retrieve import load_documents
from app.services.xai.explainer import load_conditions


def _names(document_or_medicine):
    return {str(name).lower() for name in document_or_medicine.get("conditions", [])}


def symptom_groups():
    """Symptoms grouped by body system, largest group first, for the checker."""
    groups = {}
    for entry in load_conditions():
        groups.setdefault(entry["category"], set()).update(entry["symptoms"])
    return {
        category: sorted(symptoms)
        for category, symptoms in sorted(groups.items(), key=lambda pair: -len(pair[1]))
    }


def condition_names():
    return [entry["condition"] for entry in load_conditions()]


def condition_categories():
    return sorted({entry["category"] for entry in load_conditions()})


def symptom_count():
    return len({symptom for entry in load_conditions() for symptom in entry["symptoms"]})


def search_conditions(query="", category=None):
    """Conditions with their linked sources, warning signs and OTC options."""
    query = (query or "").strip().lower()
    documents = load_documents()
    medicines = recommender.load_medicines()
    results = []

    for entry in load_conditions():
        name = entry["condition"].lower()
        if category and entry["category"] != category:
            continue
        if query and query not in name and not any(query in s for s in entry["symptoms"]):
            continue

        linked = [document for document in documents if name in _names(document)]
        red_flags, seen = [], set()
        for document in linked:
            for flag in document.get("red_flags", []):
                if flag.lower() not in seen:
                    seen.add(flag.lower())
                    red_flags.append(flag)

        results.append({
            **entry,
            "documents": [{"id": d["id"], "title": d["title"]} for d in linked[:3]],
            "red_flags": red_flags[:5],
            "medicines": [
                {"id": m["id"], "name": m["name"]}
                for m in medicines
                if m["availability"] == "otc" and name in _names(m)
            ][:4],
        })
    return results


def document_categories():
    return sorted({document.get("category", "general") for document in load_documents()})


def search_documents(query="", category=None):
    query = (query or "").strip().lower()
    results = []
    for document in load_documents():
        if category and document.get("category") != category:
            continue
        if query:
            haystack = " ".join([
                document["title"], document["content"],
                " ".join(document.get("conditions", [])),
                " ".join(document.get("symptoms", [])),
            ]).lower()
            if query not in haystack:
                continue
        results.append(document)
    return results


def related_medicines(medicine, limit=3):
    return [
        item for item in recommender.load_medicines()
        if item["id"] != medicine["id"] and item["category"] == medicine["category"]
    ][:limit]


def corpus_counts():
    """Real counts for the landing page - nothing here is hard-coded."""
    medicines = recommender.load_medicines()
    return {
        "documents": len(load_documents()),
        "conditions": len(load_conditions()),
        "symptoms": symptom_count(),
        "medicines": len(medicines),
        "otc": sum(1 for m in medicines if m["availability"] == "otc"),
    }
