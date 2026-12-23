import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.db.database import get_connection, init_db
from app.db.repository import create_item
from app.services.ai_client import GeminiAIClient
from app.services.ingestion import compute_content_hash, ingest_item_background
from app.services.rag import answer_question
from tests.conftest import FakeAIClient


async def main(offline: bool) -> None:
    eval_dir = Path(__file__).resolve().parent
    notes = json.loads((eval_dir / "sample_notes.json").read_text(encoding="utf-8"))
    questions = json.loads((eval_dir / "questions.json").read_text(encoding="utf-8"))

    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(db_path)

    settings = Settings(db_path=db_path)
    if not offline and not settings.gemini_api_key:
        raise SystemExit(
            "Error: GEMINI_API_KEY is not set in backend/.env. "
            "Add your key to backend/.env or pass --offline to run with FakeAIClient."
        )
    ai_client = FakeAIClient() if offline else GeminiAIClient(settings)
    mode = "offline (FakeAIClient)" if offline else f"live ({settings.gemini_chat_model})"
    print(f"Running evaluation in {mode} mode...\n")

    conn = get_connection(db_path)
    try:
        for idx, note in enumerate(notes, start=1):
            item_id = f"eval-{idx}"
            create_item(
                conn,
                item_id=item_id,
                item_type="note",
                title=note["title"],
                url=None,
                content=note["content"],
                content_hash=compute_content_hash("note", note["content"]),
                status="pending",
                created_at="2026-01-01T00:00:00Z",
            )
            await ingest_item_background(item_id, db_path, ai_client)

        answerable_total = 0
        retrieval_hits = 0
        unanswerable_total = 0
        correct_refusals = 0

        for q in questions:
            res = await answer_question(q["question"], conn, ai_client, settings)
            titles = [s.title for s in res.sources]
            if q["answerable"]:
                answerable_total += 1
                hit = res.answered and (q["expected_title"] in titles)
                if hit:
                    retrieval_hits += 1
                status = "HIT" if hit else "MISS"
                print(f"[{status}] Q: {q['question']} -> sources={titles}")
            else:
                unanswerable_total += 1
                refused = not res.answered
                if refused:
                    correct_refusals += 1
                status = "REFUSED_OK" if refused else "FALSE_ANSWER"
                print(f"[{status}] Q: {q['question']} -> answered={res.answered}")

        print("\n--- Evaluation Summary ---")
        print(f"Mode: {mode}")
        print(f"Retrieval hit rate: {retrieval_hits}/{answerable_total} ({retrieval_hits / answerable_total:.0%})")
        print(f"Correct refusals:   {correct_refusals}/{unanswerable_total} ({correct_refusals / unanswerable_total:.0%})")
    finally:
        conn.close()
        for suffix in ("", "-wal", "-shm"):
            p = Path(db_path + suffix)
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run AI Knowledge Inbox RAG evaluation.")
    parser.add_argument("--offline", action="store_true", help="Force offline mode with FakeAIClient.")
    args = parser.parse_args()
    asyncio.run(main(offline=args.offline))

