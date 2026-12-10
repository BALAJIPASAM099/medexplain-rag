"""Thin wrapper around the Gemini API.

Supports both official SDKs:
  * google-genai        (new, `from google import genai`)   - preferred
  * google-generativeai (legacy, `import google.generativeai`)

Every entry point degrades gracefully. If no key is configured, the SDK is
missing, or the network call fails, the caller receives `None` and falls back
to the deterministic rule-based path. The app therefore always runs, with or
without Gemini.
"""
from __future__ import annotations

import io
import logging
import threading

import config


logger = logging.getLogger(__name__)

_lock = threading.Lock()
_state = {"ready": False, "sdk": None, "client": None, "error": None}


# --- Client bootstrap -----------------------------------------------------
def _bootstrap():
    """Resolve an SDK once, caching the outcome (including failure)."""
    if _state["ready"]:
        return _state

    with _lock:
        if _state["ready"]:
            return _state
        _state["ready"] = True

        if not config.gemini_enabled():
            _state["error"] = (
                "GEMINI_API_KEY is not set. Add your key to .env to enable "
                "Gemini-powered analysis. Running in offline fallback mode."
            )
            return _state

        try:
            from google import genai  # type: ignore

            _state["client"] = genai.Client(api_key=config.GEMINI_API_KEY)
            _state["sdk"] = "google-genai"
            return _state
        except ImportError:
            pass
        except Exception as exc:  # pragma: no cover - network/credential issues
            _state["error"] = f"Could not start google-genai client: {exc}"
            return _state

        try:
            import google.generativeai as legacy  # type: ignore

            legacy.configure(api_key=config.GEMINI_API_KEY)
            _state["client"] = legacy
            _state["sdk"] = "google-generativeai"
            return _state
        except ImportError:
            _state["error"] = (
                "No Gemini SDK installed. Run: pip install google-genai"
            )
        except Exception as exc:  # pragma: no cover
            _state["error"] = f"Could not configure google-generativeai: {exc}"

        return _state


def is_available():
    return _bootstrap()["client"] is not None


def status():
    """Diagnostics surfaced on /api/health and in the UI footer."""
    state = _bootstrap()
    return {
        "available": state["client"] is not None,
        "sdk": state["sdk"],
        "model": config.GEMINI_MODEL if state["client"] else None,
        "message": state["error"],
    }


# --- Text / vision generation --------------------------------------------
def generate_text(prompt, images=None, temperature=0.3, system_instruction=None):
    """Return model text, or None when Gemini is unavailable or errors.

    `images` is a list of (mime_type, bytes) tuples; passing any makes this a
    multimodal call.
    """
    state = _bootstrap()
    client = state["client"]
    if client is None:
        return None

    try:
        if state["sdk"] == "google-genai":
            return _generate_new_sdk(client, prompt, images, temperature, system_instruction)
        return _generate_legacy_sdk(client, prompt, images, temperature, system_instruction)
    except Exception as exc:  # pragma: no cover - network/quota issues
        logger.warning("Gemini generation failed: %s", exc)
        return None


def _generate_new_sdk(client, prompt, images, temperature, system_instruction):
    from google.genai import types  # type: ignore

    parts = [types.Part.from_text(text=prompt)]
    for mime_type, payload in images or []:
        parts.append(types.Part.from_bytes(data=payload, mime_type=mime_type))

    settings = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=1600,
        system_instruction=system_instruction,
    )
    result = client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=[types.Content(role="user", parts=parts)],
        config=settings,
    )
    text = (getattr(result, "text", "") or "").strip()
    return text or None


def _generate_legacy_sdk(legacy, prompt, images, temperature, system_instruction):
    from PIL import Image  # pillow ships with the legacy SDK path

    model = legacy.GenerativeModel(
        config.GEMINI_MODEL,
        system_instruction=system_instruction,
    )
    contents = [prompt]
    for _mime_type, payload in images or []:
        contents.append(Image.open(io.BytesIO(payload)))

    result = model.generate_content(
        contents,
        generation_config={"temperature": temperature, "max_output_tokens": 1600},
    )
    text = (getattr(result, "text", "") or "").strip()
    return text or None


# --- Embeddings -----------------------------------------------------------
def embed(texts, task_type="RETRIEVAL_DOCUMENT"):
    """Embed a list of strings. Returns a list of vectors, or None on failure."""
    state = _bootstrap()
    client = state["client"]
    if client is None or not texts:
        return None

    try:
        if state["sdk"] == "google-genai":
            from google.genai import types  # type: ignore

            result = client.models.embed_content(
                model=config.GEMINI_EMBED_MODEL,
                contents=list(texts),
                config=types.EmbedContentConfig(task_type=task_type),
            )
            return [list(item.values) for item in result.embeddings]

        vectors = []
        for text in texts:
            result = client.embed_content(
                model=config.GEMINI_EMBED_MODEL,
                content=text,
                task_type=task_type.lower(),
            )
            vectors.append(list(result["embedding"]))
        return vectors
    except Exception as exc:  # pragma: no cover
        logger.warning("Gemini embedding failed: %s", exc)
        return None
