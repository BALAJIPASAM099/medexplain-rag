"""Development entry point:  python run.py"""
from __future__ import annotations

import config
from app import create_app
from app.services.assessment import system_status


app = create_app()


def _banner():
    status = system_status()
    gemini, retrieval = status["gemini"], status["retrieval"]
    print("")
    print("  MedExplain-RAG")
    print(f"  gemini      {'ready (' + str(gemini['sdk']) + ')' if gemini['available'] else 'offline fallback'}")
    if not gemini["available"] and gemini["message"]:
        print(f"              {gemini['message']}")
    print(f"  retrieval   {retrieval.get('documents', 0)} docs / "
          f"{retrieval.get('backend_label', 'n/a')} / {retrieval.get('engine', 'n/a')}")
    print(f"  medicines   {status['medicines']['count']} entries")
    print(f"  outcome     {'loaded' if status['outcome_model']['available'] else 'not trained (optional)'}")
    print(f"  database    {app.config['SQLALCHEMY_DATABASE_URI']}")
    print(f"  serving     http://{config.HOST}:{config.PORT}")
    print("")


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(line_buffering=True)
    _banner()
    app.run(debug=config.FLASK_DEBUG, host=config.HOST, port=config.PORT)
