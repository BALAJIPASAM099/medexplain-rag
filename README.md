# MedExplain-RAG

**Live Demo:** [https://medexplain-rag-czrp.onrender.com](https://medexplain-rag-czrp.onrender.com)  
**Repository:** [https://github.com/BALAJIPASAM099/medexplain-rag](https://github.com/BALAJIPASAM099/medexplain-rag)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/BALAJIPASAM099/medexplain-rag)

**An Evidence-Grounded Multimodal Framework for Explainable Preliminary Health Assessment**

## Description

A Flask web application that takes a plain-language description of how someone feels —
optionally with photographs — retrieves matching guidance from a curated medical knowledge
base using semantic search, and answers with an explanation you can audit: which symptoms it
found, which documents support each suggestion, and the arithmetic behind every score.

> **This is an information tool, not a diagnosis.** It does not replace assessment by a
> licensed clinician. Emergency triage is rule-based and deliberately errs toward caution.

---

## Features

The seven features come from the project brief, `C7 FEATURES.docx` (its numbering skips 5).

| # | Feature | Where it lives |
|---|---------|----------------|
| 1 | **Text-based symptom analysis** — plain language, no medical terms needed | `app/services/llm/symptom_extractor.py` |
| 2 | **Multimodal input** — text, images, or both together | `app/services/llm/vision.py` |
| 3 | **RAG medical knowledge retrieval** — answers from a curated corpus, not model memory | `app/services/rag/retrieve.py` |
| 4 | **FAISS semantic search** — meaning-based retrieval over embeddings | `app/services/rag/embeddings.py`, `retrieve.py` |
| 6 | **Evidence-grounded responses** — every claim cites a document id | `app/services/llm/response_generator.py` |
| 7 | **Explainable AI** *(main proposed feature)* — why a condition was suggested, with a transparent score | `app/services/xai/explainer.py` |
| 8 | **Symptom-to-evidence mapping** — symptom → evidence → possible condition | `app/services/xai/explainer.py` |

Supporting features added around them:

- **Accounts** — register, sign in and sign out. Passwords are hashed; Assess, Checker and
  History need an account, the reference pages stay public.
- **Rule-based triage** — four levels (`emergency`, `urgent`, `routine`, `self-care`), decided
  before any language model runs.
- **OTC self-care guidance** behind four safety gates — never a prescription medicine, nothing
  at all in an emergency, and filtered for age, pregnancy, conditions and allergies.
- **Symptom checker** — tick-box entry routed through the identical pipeline.
- **Assessment history** — search, triage filter, insights (triage mix, 14-day activity, most
  reported symptoms), a personal note per assessment, delete, and a **printable report**.
- **Reference pages** — searchable medicines, conditions and the full source corpus.
- **Structured outcome model** — a small gradient-boosted classifier shown with its own metrics.

### How the explanation score is built

```
score = 0.40 × coverage      how much of the condition's typical picture was reported
      + 0.30 × specificity   how much of what the patient reported this explains
      + 0.30 × evidence      strongest retrieval similarity among documents naming it
      − 0.12 × (denied symptoms typical of this condition)
```

Capped at **0.92** and labelled *strong / possible / weak match* — never a bare percentage that
reads as clinical certainty.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, Flask 3 (application factory + blueprints) |
| Database | SQLite via Flask-SQLAlchemy (any SQLAlchemy URL works through `DATABASE_URL`) |
| Security | Hashed passwords (Werkzeug scrypt), Flask-WTF CSRF protection, signed HttpOnly session cookie, Content-Security-Policy |
| Retrieval | FAISS (`IndexFlatIP`), embeddings from Gemini → sentence-transformers → TF-IDF |
| AI | Google Gemini (optional) for extraction, vision and generation |
| ML | scikit-learn gradient boosting (optional outcome model) |
| Templates | Jinja2, with reusable macros in `templates/components/` |
| Styling | Tailwind CSS v4 — theme tokens, a component layer, and utilities |
| Motion | GSAP + ScrollTrigger, Lenis smooth scroll, vanilla ES modules |
| Tests | pytest |

No React: Framer-Motion-style behaviour (springs, staggers, shared-element indicators) and
React-Bits-style micro-interactions (spotlight, magnetic, tilt) are implemented with GSAP and
plain JavaScript.

---

## Architecture

```
Browser (Jinja pages + ES modules)
   │  fetch JSON, CSRF header
   ▼
Flask routes            app/routes/pages.py · auth.py · api.py · errors.py
   │  validation        app/utils/validation.py
   ▼
Services (business logic)
   ├─ assessment.py     orchestrates one turn
   │    ├─ llm/symptom_extractor.py   lexicon + Gemini, negation-aware
   │    ├─ llm/vision.py              image findings
   │    ├─ rag/retrieve.py            FAISS cosine search
   │    ├─ xai/explainer.py           ranking, evidence links, symptom map
   │    ├─ llm/response_generator.py  rule-based triage, grounded answer
   │    ├─ meds/recommender.py        OTC options behind four gates
   │    └─ ml/outcome_model.py        optional probability + contributions
   ├─ history.py        CRUD + statistics
   └─ catalog.py        reference-page queries
   ▼
Models (SQLAlchemy)     User 1─1 VisitorSession 1─* Assessment 1─* AssessmentSymptom
   ▼
JSON / HTML response → rendered and animated in the browser
```

Every AI layer is optional-safe and degrades instead of failing:

| Missing | Behaviour |
|---|---|
| `GEMINI_API_KEY` | Lexicon-only extraction, deterministic grounded composer, image analysis disabled |
| `faiss-cpu` | Exact numpy inner-product search (identical results at this corpus size) |
| `sentence-transformers` | Gemini embeddings, else TF-IDF |
| Trained model | Outcome panel hidden |

---

## System Requirements

- Python **3.10+** (developed on 3.11)
- ~400 MB disk for the Python dependencies
- A modern browser
- Node.js 18+ **only** if you want to change the stylesheet or update the vendored libraries
- A Gemini API key is optional

---

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
```

Use a virtual environment: `faiss-cpu`, `numpy` and `scikit-learn` pin tightly against each
other (`numpy<2.0`), and installing them globally can break other projects.

## Environment Setup

```bash
copy .env.example .env            # Windows   (cp on macOS / Linux)
```

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | *(placeholder)* | Optional. Free key at https://aistudio.google.com/app/apikey |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Text + vision model |
| `GEMINI_EMBED_MODEL` | `models/gemini-embedding-001` | Embedding model |
| `EMBEDDING_BACKEND` | `auto` | `auto` \| `gemini` \| `local` \| `tfidf` |
| `RAG_TOP_K` | `4` | Documents retrieved per query |
| `RAG_MIN_SCORE` | `0.18` | Relevance floor for supporting evidence |
| `MAX_UPLOAD_MB` | `8` | Per-request upload limit |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Where the dev server listens |
| `SECRET_KEY` | *(generated)* | Signs sessions and CSRF tokens. Blank = a random key is created in `instance/secret_key` |
| `SESSION_COOKIE_SECURE` | `0` | Set `1` behind HTTPS |
| `DATABASE_URL` | SQLite in `instance/` | Any SQLAlchemy URL |

The app runs **without** a Gemini key. The key adds Gemini-quality symptom understanding,
image analysis and natural answer generation.

## Database Setup

Nothing to do. Tables are created automatically on first start in
`instance/medexplain.sqlite3`.

| Table | Purpose | Key columns |
|---|---|---|
| `users` | One account | `name`, `email` (unique), `password_hash`, `visitor_session_id` → history bucket |
| `visitor_sessions` | The history bucket a user owns | `id`, `created_at`, `last_seen_at` |
| `assessments` | One assessment | `session_id` → visitor (cascade), `triage_level` (checked), `source`, `top_condition`, `top_score`, `note`, `payload` (JSON) |
| `assessment_symptoms` | Symptoms found in it | `assessment_id` → assessment (cascade), `name` (indexed, unique per assessment) |

To reset, stop the app and delete `instance/medexplain.sqlite3`.

## Running the Application

```bash
python scripts/build_index.py          # optional: pre-build the index
python scripts/train_outcome_model.py  # optional: train the outcome model
python run.py
```

Open **http://127.0.0.1:5000**, choose **Create account**, and start an assessment. There are
no default accounts or passwords.

---

## Project Structure

```
RAG2/
├── run.py                    entry point
├── config.py                 all configuration; reads .env
├── requirements.txt
├── .env.example
├── app/
│   ├── __init__.py           application factory, security headers
│   ├── extensions.py         db, csrf
│   ├── routes/               pages.py · auth.py · api.py · errors.py
│   ├── models/               user.py · assessment.py (4 tables)
│   ├── services/
│   │   ├── assessment.py     the pipeline
│   │   ├── accounts.py       register + authenticate
│   │   ├── history.py        history CRUD + stats
│   │   ├── catalog.py        reference queries
│   │   └── llm/ rag/ xai/ meds/ ml/
│   ├── utils/                validation.py · identity.py
│   ├── templates/
│   │   ├── base.html
│   │   ├── components/       navbar · footer · ui macros · auth macros
│   │   └── pages/            home · login · register · assess · checker · medicines · medicine_detail
│   │                         conditions · knowledge · history · report · about · error
│   └── static/
│       ├── src/              Tailwind source: main.css, tokens, base, components/
│       ├── css/app.css       built stylesheet (committed)
│       ├── js/               main · navigation · animations · forms
│       │   ├── lib/          dom · api · motion · toast
│       │   ├── components/   modal · micro · triage · relief · results
│       │   └── pages/        home · auth · assess · checker · history
│       ├── vendor/           gsap, ScrollTrigger, lenis (served locally)
│       └── images/
├── data/                     knowledge base, conditions, medicines, training CSV
├── scripts/                  build_index.py · train_outcome_model.py · vendor.mjs
├── tests/                    test_pipeline · test_medicines · test_app · test_auth
└── instance/                 database, secret key, index cache, model (gitignored)
```

### Frontend build (only when changing styles)

```bash
npm install
npm run build        # app/static/src/main.css → app/static/css/app.css
npm run watch        # rebuild on change
npm run vendor       # refresh app/static/vendor from node_modules
```

---

## API Documentation

All responses are JSON. State-changing requests need the `X-CSRFToken` header (the token is in
each page's `<meta name="csrf-token">`). Assessment and history endpoints need a signed-in
session and return `401 {"code": "auth"}` without one; history is scoped to the account.
Errors look like `{"error": "message", "field": "name-or-null"}`.

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/chat` | Run an assessment. JSON `{message, profile?, source?}` or multipart with `images` |
| `GET` | `/api/health` | Subsystem status |
| `GET` | `/api/knowledge` | The full corpus |
| `GET` | `/api/medicines` | Formulary; filters `q`, `category`, `availability` |
| `GET` | `/api/history` | Items + statistics; filters `q`, `level`, `limit` |
| `GET` | `/api/history/<id>` | One assessment in full |
| `PATCH` | `/api/history/<id>` | Update the personal note: `{note}` |
| `DELETE` | `/api/history/<id>` | Delete one |
| `DELETE` | `/api/history` | Delete all for this browser |

`POST /api/chat` returns `response`, `citations`, `symptoms`, `analysis`, `triage`,
`explanation` (candidates, score breakdowns, `symptom_map`, red flags), `evidence`, `image`,
`relief`, `outcome`, `meta` and `record_id`.

Limits: message ≤ 2000 characters, ≤ 4 images (PNG / JPEG / WebP / HEIC), 8 MB per request,
note ≤ 500 characters.

## Usage

| Page | What it does |
|---|---|
| `/` | Overview of what the system does and how |
| `/register`, `/login` | Create an account / sign in (`POST /logout` signs out) |
| `/assess` | Conversational assessment with the explainability inspector (Reasoning · Relief · Map · Evidence · Model) |
| `/checker` | Structured tick-box symptom entry |
| `/medicines`, `/medicines/<id>` | Searchable formulary and detail pages |
| `/conditions` | The condition table the ranker scores against |
| `/knowledge` | Every retrievable document |
| `/history` | Past assessments, insights, notes |
| `/history/<id>/report` | Printable summary to take to a clinician |
| `/about` | Pipeline, scoring, safety rules, limitations |

## Testing

```bash
python -m pytest -q
```

123 tests:

- `test_pipeline.py` — negation scope, triage escalation, retrieval, score bounds, symptom map.
- `test_medicines.py` — the four medicine safety gates and the history store.
- `test_app.py` — every page, the JSON API, validation, CSRF, uploads (wrong type, corrupt,
  too many, oversized), history CRUD, output escaping.
- `test_auth.py` — registration rules, hashed passwords, sign-in and sign-out, safe redirects,
  which pages need an account, and that one user cannot see another's history.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `numpy.dtype size changed` | A global numpy 2.x is being used. Create the virtual environment and reinstall. |
| "Gemini offline" chip | No key in `.env`. Expected — the app works offline; add a key to enable AI analysis. |
| Image analysis says it needs a key | Image understanding requires Gemini. |
| "Your session expired" on submit | The page was open across a restart with a new `SECRET_KEY`. Reload. |
| Styles did not change after editing `src/*.css` | Run `npm run build`. |
| Outcome panel says "Not trained" | Run `python scripts/train_outcome_model.py`. |
| Port in use | Set `PORT` in `.env`. |

## Limitations

- The knowledge base is 28 documents — a demonstration corpus, not a clinical reference.
- Ranking reflects symptom overlap with a curated table, not prevalence, history or tests.
- The outcome model is trained on 349 rows; on this dataset it measures 0.72 test accuracy,
  0.79 ROC AUC and 0.65 cross-validated accuracy. The UI labels it indicative only.
- Photographs cannot show depth, warmth, pain or change over time.
- Accounts have no email verification or password reset, and sign-in is not rate-limited.
- No base paper was supplied with the project materials; the implementation follows
  `C7 FEATURES.docx`.

## Future Enhancements

- Email verification, password reset and sign-in rate limiting.
- A larger, versioned knowledge base with an admin upload and re-index flow.
- Follow-up questions that narrow the ranking conversationally.
- Multilingual symptom input.
- Clinician-validated evaluation of ranking and triage quality.
- A production deployment profile (WSGI server, PostgreSQL, rate limiting).
