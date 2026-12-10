"""Pre-build the FAISS index so the first user query is fast.

    python scripts/build_index.py          # build (reuses cache if unchanged)
    python scripts/build_index.py --force  # discard cache and re-embed

Optional: the app builds the index lazily on first request anyway.
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
from app.services.rag import retrieve  # noqa: E402


def build_index(force=False):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

    if force and config.INDEX_DIR.exists():
        for item in config.INDEX_DIR.iterdir():
            if item.name == ".gitkeep":
                continue
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        print("Cleared cached index.")

    retrieve._store = None  # force a rebuild within this process
    store = retrieve.get_store()
    info = store.info()

    print("")
    print("  MedExplain-RAG index built")
    print(f"  documents   {info['documents']}")
    print(f"  backend     {info['backend_label']}")
    print(f"  search      {info['engine']}")
    print(f"  dimension   {info['dimension']}")
    print(f"  location    {config.INDEX_DIR}")

    if info["backend"] == "tfidf":
        print("")
        print("  Note: running on the TF-IDF fallback. For true semantic search,")
        print("  add GEMINI_API_KEY to .env or pip install sentence-transformers.")
    print("")
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the MedExplain-RAG FAISS index.")
    parser.add_argument("--force", action="store_true", help="re-embed from scratch")
    build_index(force=parser.parse_args().force)
