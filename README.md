# AI Knowledge Inbox

A small, single-user RAG app for saving notes and web links, then asking questions over them and getting answers with source citations.

## How it works

```
+-------------------+       HTTP/JSON        +----------------------------------+
|  React + Vite UI  | <--------------------> |          FastAPI Backend         |
|  (localhost:5173) |                        |          (localhost:8000)        |
+-------------------+                        +----------------------------------+
                                                |              |              |
                                        BackgroundTask   Hybrid Search       RAG
                                                |        (NumPy + FTS5)       |
                                                v              v              v
                                             +--------+   +---------+   +----------+
                                             |  URL   |   | SQLite  |   |  Gemini  |
                                             |Fetcher |   |  + FTS5 |   |   SDK    |
                                             +--------+   +---------+   +----------+
```

When you save a note or URL via `POST /ingest`, the server checks input length, validates URLs against SSRF, deduplicates using a SHA-256 hash, and returns `202 Accepted` right away. A background task fetches the page (if it's a URL), splits the text into chunks, generates embeddings with Gemini, and writes everything to SQLite (`items`, `chunks`, and an FTS5 table `chunks_fts`).

When you ask a question via `POST /query`, the backend embeds the question, runs both cosine similarity (via NumPy) and FTS5 keyword search, merges the two rankings with Reciprocal Rank Fusion, and checks `MIN_SIMILARITY` so unrelated questions are refused instead of guessed. For anything that passes, Gemini writes a plain-text answer with `[1]`-style citations, and any invalid citation markers are stripped before returning the response.

## Folder structure

```text
ai-knowledge-inbox/
├── .gitignore
├── README.md
├── backend/
│   ├── .env.example
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── config.py
│   │   ├── errors.py
│   │   ├── logging_config.py
│   │   ├── main.py
│   │   ├── schemas.py
│   │   ├── api/
│   │   │   ├── ingest.py
│   │   │   ├── items.py
│   │   │   └── query.py
│   │   ├── db/
│   │   │   ├── database.py
│   │   │   └── repository.py
│   │   └── services/
│   │       ├── ai_client.py
│   │       ├── chunker.py
│   │       ├── ingestion.py
│   │       ├── rag.py
│   │       ├── retriever.py
│   │       └── url_fetcher.py
│   ├── eval/
│   │   ├── questions.json
│   │   ├── run_eval.py
│   │   └── sample_notes.json
│   └── tests/
│       ├── conftest.py
│       ├── test_ai_client.py
│       ├── test_api.py
│       ├── test_chunker.py
│       ├── test_citations.py
│       └── test_url_safety.py
└── frontend/
    ├── index.html
    ├── package.json
    ├── package-lock.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── main.jsx
        ├── styles.css
        ├── api/
        │   └── client.js
        ├── components/
        │   ├── AddItemForm.jsx
        │   ├── AnswerView.jsx
        │   ├── AskForm.jsx
        │   ├── ItemList.jsx
        │   └── SourceCard.jsx
        └── hooks/
            ├── useItems.js
            └── useQuery.js
```

## Getting a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and sign in.
2. Click **Create API key**.
3. Copy `backend/.env.example` to `backend/.env` and put your key in `GEMINI_API_KEY`. Don't commit `.env`.

## Environment variables (`backend/.env`)

```env
GEMINI_API_KEY=your-gemini-api-key-here
GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite
GEMINI_EMBED_MODEL=gemini-embedding-2
DB_PATH=inbox.db
MIN_SIMILARITY=0.60
TOP_K=8
```

- `GEMINI_API_KEY` (required): Your key from Google AI Studio.
- `GEMINI_CHAT_MODEL`: Main model used to write answers (default `gemini-3.5-flash-lite`).
- `GEMINI_FALLBACK_MODEL`: Backup model used if the main one times out or fails (default `gemini-3.1-flash-lite`).
- `GEMINI_EMBED_MODEL`: Embedding model for chunks and questions (default `gemini-embedding-2`, 768 dimensions).
- `DB_PATH`: Where the SQLite file lives (default `inbox.db`).
- `MIN_SIMILARITY`: Minimum cosine similarity needed to answer when there's no keyword match (default `0.60`).
- `TOP_K`: How many chunks to pull per question (default `8`).

## Database (SQLite)

There's no separate DB server to install or run. On startup, `backend/app/db/database.py` creates `backend/inbox.db` (or whatever `DB_PATH` points to) with three tables:

- `items` — saved notes and URLs, their status, progress, and metadata
- `chunks` — split text chunks and their `float32` embedding BLOBs
- `chunks_fts` — SQLite FTS5 virtual table for BM25 keyword search

If you want to peek at what's saved:

```bash
cd backend
.venv\Scripts\python -c "import sqlite3; c=sqlite3.connect('inbox.db'); print(c.execute('SELECT id, type, status, chunk_count FROM items').fetchall())"
```

To wipe everything and start fresh, stop the backend and delete `backend/inbox.db`.

## Running it locally

### Backend

**Windows (PowerShell)**
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# add your GEMINI_API_KEY in .env
uvicorn app.main:app --reload --port 8000
```

**macOS / Linux**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# add your GEMINI_API_KEY in .env
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Quick `curl` examples

Save a note:
```bash
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"type":"note","content":"FastAPI uses Pydantic v2 for request validation."}'
```

Save a URL:
```bash
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"type":"url","url":"https://example.com"}'
```

List saved items:
```bash
curl http://localhost:8000/items
```

Ask a question:
```bash
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question":"What does FastAPI use for validation?"}'
```

## Design notes & tradeoffs

### Why chunk this way
`backend/app/services/chunker.py` splits text by paragraph first, then by sentence, aiming for ~800 characters per chunk with ~150 characters of overlap, and never splits mid-word. Splitting on paragraphs and sentences keeps related ideas together instead of cutting mid-thought. Around 800 characters is big enough to hold a self-contained fact while letting up to 8 chunks fit comfortably in the prompt, and the 150-character overlap helps keep context intact across boundaries.

### Why SQLite + NumPy instead of a vector database
For a single-user local inbox with hundreds or a few thousand chunks, storing `float32` vectors as SQLite BLOBs and running cosine similarity in NumPy takes only a couple milliseconds. It avoids running Docker, Postgres, or a separate vector DB, and keeps metadata, FTS5 keyword search, and embeddings in one file.

### What breaks at scale
- Brute-force NumPy search scans every chunk in memory ($O(N)$ per query), which will get slow and memory-heavy past ~50k–100k chunks.
- FastAPI `BackgroundTasks` run inside the web worker process, so a server restart interrupts active jobs (on startup we mark unfinished items as `failed` so they don't hang).
- SQLite allows only one writer at a time, so heavy concurrent ingestion would hit write contention.
- Gemini free-tier rate limits (`429`) will throttle large bulk imports.

### What I'd change for production
- Move ingestion to a real job queue (Celery, RQ, or Cloud Tasks) with retries and dead-letter handling.
- Swap SQLite + NumPy for Postgres with `pgvector` (HNSW index) or a dedicated vector store.
- Add auth, per-user data isolation, query/embedding caching, and proper metrics/tracing.
- Route outbound URL fetches through an isolated egress proxy with DNS pinning.

### Known limitations
- **Large pages & free-tier quotas**: Long pages (like full Wikipedia articles) are embedded in batches and wait out `429` retry delays automatically, but very large pages can still hit per-minute or daily free-tier limits and fail.
- **JS-rendered sites**: Fetching uses `httpx` + `BeautifulSoup` on raw HTML, so client-rendered SPAs may return very little text.
- **DNS rebinding (TOCTOU)**: `validate_url` checks DNS before `httpx` opens the socket, so a malicious DNS server could swap the IP in between. Production needs a DNS-pinning transport or egress proxy.
- **Single-user only**: No login or multi-user separation.

## Tests & evaluation

Run the unit and API tests (uses a stubbed AI client, so no API key or network needed):
```bash
cd backend
.venv\Scripts\pytest -v
```

Run the mini evaluation against the live Gemini API:
```bash
cd backend
.venv\Scripts\python eval/run_eval.py
```

Live evaluation results (`gemini-embedding-2` + `gemini-3.5-flash-lite`, `MIN_SIMILARITY=0.60`):
- Retrieval hit rate: **8/8 (100%)**
- Correct refusals on unanswerable questions: **2/2 (100%)**
- Answerable cosine similarities ranged from `0.7223` to `0.8423`; unanswerable ones were `0.4916` and `0.5189`.

Offline `pytest` suite: **37/37 passed**.
