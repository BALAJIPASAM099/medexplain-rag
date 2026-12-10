"""HTTP-level tests: pages, the JSON API, validation, CSRF and session isolation.

These exercise the whole path a browser takes:
    request -> route -> validation -> pipeline / database -> response
"""
from __future__ import annotations

import io

import pytest

import config
from app import create_app


PAGES = ["/", "/assess", "/checker", "/medicines", "/conditions", "/knowledge", "/history", "/about"]


def post_chat(client, headers, **payload):
    return client.post("/api/chat", json=payload, headers=headers)


def tiny_png():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 60, 60)).save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


# --- Pages ----------------------------------------------------------------
@pytest.mark.parametrize("path", PAGES)
def test_pages_render(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert b"MedExplain" in response.data
    assert b'name="csrf-token"' in response.data


def test_medicine_detail_and_unknown_medicine(client):
    listing = client.get("/api/medicines").get_json()
    first = listing["medicines"][0]["id"]
    assert client.get(f"/medicines/{first}").status_code == 200
    assert client.get("/medicines/not-a-real-medicine").status_code == 404


def test_reference_pages_search_and_filter(client):
    assert b"Paracetamol" in client.get("/medicines?q=paracetamol").data
    assert b"No medicine matched" in client.get("/medicines?q=zzzzqqqq").data
    assert b"No condition matched" in client.get("/conditions?q=zzzzqqqq").data
    assert b"No document matched" in client.get("/knowledge?q=zzzzqqqq").data


def test_unknown_page_is_a_designed_404(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert b"couldn" in response.data and b"Back to home" in response.data


def test_security_headers_are_set(client):
    headers = client.get("/").headers
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


# --- API: read-only --------------------------------------------------------
def test_health_reports_every_subsystem(client):
    data = client.get("/api/health").get_json()
    assert data["status"] == "ok"
    assert data["retrieval"]["documents"] > 0
    assert data["features"]["explainable_ai"] is True


def test_knowledge_and_medicines_endpoints(client):
    assert client.get("/api/knowledge").get_json()["count"] > 0
    otc = client.get("/api/medicines?availability=otc").get_json()["medicines"]
    assert otc and all(item["availability"] == "otc" for item in otc)


def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.get_json() == {"error": "The link may be old, or the record may have been deleted."}


# --- API: assessment --------------------------------------------------------
def test_chat_runs_the_full_pipeline_and_saves_history(client, csrf_headers):
    response = post_chat(client, csrf_headers, message="fever, chills and a cough since last night")
    assert response.status_code == 200
    data = response.get_json()

    assert "fever" in data["symptoms"]
    assert data["evidence"], "retrieval should return supporting documents"
    assert data["explanation"]["candidates"], "conditions should be ranked"
    assert data["explanation"]["symptom_map"], "symptoms should map to evidence"
    assert data["triage"]["level"] in config.TRIAGE_LEVELS
    assert data["record_id"]

    items = client.get("/api/history").get_json()["items"]
    assert [item["id"] for item in items] == [data["record_id"]]
    assert "fever" in items[0]["symptoms"]


def test_chat_requires_a_csrf_token(client):
    response = client.post("/api/chat", json={"message": "fever"})
    assert response.status_code == 400
    assert response.get_json()["code"] == "csrf"


def test_chat_rejects_an_empty_message(client, csrf_headers):
    response = post_chat(client, csrf_headers, message="   ")
    assert response.status_code == 400
    assert response.get_json()["field"] == "message"


def test_chat_rejects_an_overlong_message(client, csrf_headers):
    response = post_chat(client, csrf_headers, message="a" * (config.MAX_MESSAGE_CHARS + 1))
    assert response.status_code == 400
    assert "too long" in response.get_json()["error"]


@pytest.mark.parametrize("profile, field", [
    ({"age": "abc"}, "age"),
    ({"age": 400}, "age"),
    ({"gender": "<script>"}, "gender"),
    ({"blood_pressure": "sky-high"}, "blood_pressure"),
])
def test_chat_rejects_an_invalid_profile(client, csrf_headers, profile, field):
    response = post_chat(client, csrf_headers, message="headache", profile=profile)
    assert response.status_code == 400
    assert response.get_json()["field"] == field


def test_chat_rejects_a_non_json_body(client, csrf_headers):
    response = client.post("/api/chat", data="hello", content_type="text/plain", headers=csrf_headers)
    assert response.status_code == 400


def test_profile_filters_medicines_end_to_end(client, csrf_headers):
    data = post_chat(client, csrf_headers, message="I have a headache and a fever",
                     profile={"age": 8}).get_json()
    assert "Aspirin" not in {option["name"] for option in data["relief"]["options"]}


# --- API: uploads -----------------------------------------------------------
def test_image_upload_is_accepted(client, csrf_headers):
    response = client.post("/api/chat", headers=csrf_headers, content_type="multipart/form-data",
                           data={"message": "red itchy rash on my arm", "images": (tiny_png(), "rash.png")})
    assert response.status_code == 200
    data = response.get_json()
    assert data["image"]["reports"][0]["ok"] is True
    assert client.get("/api/history").get_json()["items"][0]["has_images"] is True


def test_non_image_upload_is_rejected(client, csrf_headers):
    response = client.post("/api/chat", headers=csrf_headers, content_type="multipart/form-data",
                           data={"message": "rash", "images": (io.BytesIO(b"MZ fake exe"), "virus.exe")})
    assert response.status_code == 400
    assert response.get_json()["field"] == "images"


def test_corrupt_image_is_rejected(client, csrf_headers):
    response = client.post("/api/chat", headers=csrf_headers, content_type="multipart/form-data",
                           data={"images": (io.BytesIO(b"not really a png"), "broken.png", "image/png")})
    assert response.status_code == 400


def test_too_many_images_are_rejected(client, csrf_headers):
    files = [(tiny_png(), f"{index}.png") for index in range(config.MAX_IMAGES + 1)]
    response = client.post("/api/chat", headers=csrf_headers, content_type="multipart/form-data",
                           data={"message": "rash", "images": files})
    assert response.status_code == 400


def test_oversized_upload_returns_413(app, csrf_headers, client):
    app.config["MAX_CONTENT_LENGTH"] = 1024
    response = client.post("/api/chat", headers=csrf_headers, content_type="multipart/form-data",
                           data={"message": "rash", "images": (io.BytesIO(b"x" * 4096), "big.png", "image/png")})
    assert response.status_code == 413
    assert "limit" in response.get_json()["error"]


# --- API: history CRUD ------------------------------------------------------
def test_history_crud_roundtrip(client, csrf_headers):
    record_id = post_chat(client, csrf_headers, message="sore throat and sneezing").get_json()["record_id"]

    detail = client.get(f"/api/history/{record_id}").get_json()
    assert detail["payload"]["response"]

    updated = client.patch(f"/api/history/{record_id}", json={"note": "Saw the pharmacist."},
                           headers=csrf_headers)
    assert updated.status_code == 200 and updated.get_json()["note"] == "Saw the pharmacist."
    assert client.get("/api/history?q=pharmacist").get_json()["items"], "notes are searchable"

    assert client.get(f"/history/{record_id}/report").status_code == 200

    assert client.delete(f"/api/history/{record_id}", headers=csrf_headers).get_json() == {"deleted": True}
    assert client.get(f"/api/history/{record_id}").status_code == 404
    assert client.delete(f"/api/history/{record_id}", headers=csrf_headers).status_code == 404


def test_history_stats_and_filters(client, csrf_headers):
    post_chat(client, csrf_headers, message="crushing chest pain spreading to my arm and sweating")
    post_chat(client, csrf_headers, message="runny nose and sneezing")

    data = client.get("/api/history").get_json()
    assert data["stats"]["total"] == 2
    assert data["stats"]["by_level"]["emergency"] == 1
    assert len(data["stats"]["timeline"]) == 14 and data["stats"]["timeline"][-1]["n"] == 2
    assert data["stats"]["common_symptoms"]

    assert len(client.get("/api/history?level=emergency").get_json()["items"]) == 1
    assert len(client.get("/api/history?q=sneezing").get_json()["items"]) == 1
    assert client.delete("/api/history", headers=csrf_headers).get_json() == {"deleted": 2}
    assert client.get("/api/history").get_json()["stats"]["total"] == 0


@pytest.mark.parametrize("query", ["level=catastrophic", "limit=abc", "limit=0"])
def test_history_rejects_bad_query_parameters(client, query):
    assert client.get(f"/api/history?{query}").status_code == 400


@pytest.mark.parametrize("record_id", ["1", "../../etc/passwd", "g" * 32, "' OR 1=1 --"])
def test_malformed_history_ids_are_not_found(client, record_id):
    assert client.get(f"/api/history/{record_id}").status_code == 404


def test_note_validation(client, csrf_headers):
    record_id = post_chat(client, csrf_headers, message="headache").get_json()["record_id"]
    too_long = client.patch(f"/api/history/{record_id}", headers=csrf_headers,
                            json={"note": "x" * (config.MAX_NOTE_CHARS + 1)})
    assert too_long.status_code == 400
    assert client.patch(f"/api/history/{record_id}", headers=csrf_headers, json={}).status_code == 400


def test_stored_text_is_escaped_in_the_report(client, csrf_headers):
    payload = "<script>alert(1)</script> headache"
    record_id = post_chat(client, csrf_headers, message=payload).get_json()["record_id"]
    body = client.get(f"/history/{record_id}/report").data
    assert b"<script>alert(1)</script>" not in body
    assert b"&lt;script&gt;" in body


def test_app_factory_builds_independent_apps():
    first, second = create_app(config.TestConfig), create_app(config.TestConfig)
    assert first is not second
    assert {"pages", "api"} <= set(first.blueprints)
