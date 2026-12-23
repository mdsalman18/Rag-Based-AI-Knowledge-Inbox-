import re


_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _split_long_unit(text: str, max_chars: int) -> list[str]:
    """Split a long sentence on word boundaries without ever cutting a word."""
    words = text.split()
    if not words:
        return []
    parts: list[str] = []
    current: list[str] = []
    current_len = 0

    for word in words:
        added_len = len(word) if not current else len(word) + 1
        if current and current_len + added_len > max_chars:
            parts.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added_len

    if current:
        parts.append(" ".join(current))
    return parts


def _split_into_units(text: str, max_chars: int) -> list[str]:
    """Split text into paragraphs, then sentences, keeping every unit <= max_chars."""
    units: list[str] = []
    for paragraph in _PARAGRAPH_SPLIT.split(text.strip()):
        para = " ".join(paragraph.split())
        if not para:
            continue
        for sentence in _SENTENCE_SPLIT.split(para):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) <= max_chars:
                units.append(sentence)
            else:
                units.extend(_split_long_unit(sentence, max_chars))
    return units


def _tail_overlap(chunk_text: str, overlap_chars: int) -> str:
    """Return trailing whole words from chunk_text up to overlap_chars."""
    if overlap_chars <= 0 or not chunk_text:
        return ""
    words = chunk_text.split()
    selected: list[str] = []
    total = 0
    for word in reversed(words):
        added = len(word) if not selected else len(word) + 1
        if total + added > overlap_chars:
            break
        selected.append(word)
        total += added
    return " ".join(reversed(selected))


def chunk_text(text: str, max_chars: int = 800, overlap_chars: int = 150) -> list[str]:
    """Split text into overlapping chunks (~800 chars, ~150 overlap) without cutting words."""
    if not text or not text.strip():
        return []

    units = _split_into_units(text, max_chars)
    if not units:
        return []

    chunks: list[str] = []
    current = ""

    for unit in units:
        candidate = unit if not current else f"{current} {unit}"
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)
            overlap = _tail_overlap(current, overlap_chars)
            if overlap and len(overlap) + 1 + len(unit) <= max_chars:
                current = f"{overlap} {unit}"
            else:
                current = unit
        else:
            chunks.append(unit)
            current = ""

    if current:
        chunks.append(current)

    return chunks
