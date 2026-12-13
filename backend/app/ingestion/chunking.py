import re
from dataclasses import dataclass, field

HEADING_RE = re.compile(r"^(?:#{1,6}\s+.+|\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,80}|[A-Z][A-Z0-9 \-]{3,60})$")


@dataclass
class Chunk:
    text: str
    page: int
    section: str | None
    chunk_index: int
    metadata: dict = field(default_factory=dict)


def clean_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _detect_heading(line: str) -> str | None:
    line = line.strip()
    if line and len(line) <= 90 and not line.endswith((".", ",", ";", ":")) and HEADING_RE.match(line):
        return line.lstrip("# ").strip()
    return None


def _blocks(text: str, carry: str | None):
    """Split a page into (heading, text) blocks so a chunk never straddles two sections."""
    blocks, head, buf = [], carry, []
    for line in text.split("\n"):
        h = _detect_heading(line)
        if h:
            if buf:
                blocks.append((head, "\n".join(buf)))
            head, buf = h, []
        buf.append(line)
    if buf:
        blocks.append((head, "\n".join(buf)))
    return blocks, head


def _windows(text: str, size: int, overlap: int):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):  # prefer breaking on whitespace
            ws = text.rfind(" ", start + size // 2, end)
            end = ws if ws != -1 else end
        piece = text[start:end].strip()
        if piece:
            yield piece
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)


def chunk_pages(pages: list[tuple[int, str]], chunk_size: int = 800, overlap: int = 120) -> list[Chunk]:
    if chunk_size <= 0 or not (0 <= overlap < chunk_size):
        raise ValueError("overlap must be >= 0 and < chunk_size")
    chunks: list[Chunk] = []
    section: str | None = None
    for page_no, raw in pages:
        text = clean_text(raw)
        if not text:
            continue
        blocks, section_after = _blocks(text, section)
        for head, body in blocks:
            body = body.strip()
            if not head and not body:
                continue
            first_line = body.split("\n", 1)
            if head and (len(first_line) == 1 and _detect_heading(first_line[0])):
                continue  # heading with no content beneath it
            for piece in _windows(body, chunk_size, overlap):
                chunks.append(Chunk(piece, page_no, head, len(chunks)))
        section = section_after
    return chunks
