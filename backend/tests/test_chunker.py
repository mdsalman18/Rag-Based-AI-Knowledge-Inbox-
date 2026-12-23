from app.services.chunker import chunk_text


def test_chunk_empty_returns_empty() -> None:
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []


def test_chunk_short_text_single_chunk() -> None:
    text = "Short note about Python and FastAPI."
    assert chunk_text(text) == [text]


def test_chunk_splits_paragraphs_and_sentences_with_overlap() -> None:
    para1 = " ".join(f"alpha{i}." for i in range(90))
    para2 = " ".join(f"beta{i}." for i in range(90))
    text = f"{para1}\n\n{para2}"

    chunks = chunk_text(text, max_chars=800, overlap_chars=150)
    assert len(chunks) >= 2
    assert all(len(c) <= 800 for c in chunks)

    # Verify consecutive chunks share whole-word overlap
    first_words = set(chunks[0].split()[-10:])
    second_words = set(chunks[1].split()[:20])
    assert first_words & second_words


def test_chunk_never_cuts_words() -> None:
    words = [f"word_{i}" for i in range(300)]
    text = " ".join(words)
    chunks = chunk_text(text, max_chars=800, overlap_chars=150)
    allowed_words = set(words)
    for chunk in chunks:
        for token in chunk.split():
            assert token in allowed_words

