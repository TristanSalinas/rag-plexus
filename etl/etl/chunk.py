"""Header-aware chunking with tiktoken-based sizing.

Splits extracted Markdown into chunks sized well under the e5 512-token input
limit (target <= ~420 tokens with ~15% overlap), tagging each chunk with the
nearest preceding header as its `section`. Output records match the pg `chunks`
table columns so embed.py can upsert them directly.
"""
from __future__ import annotations

import hashlib
import re

import tiktoken

CHUNK_MAX_TOKENS = 420       # keep chunks under the e5 512-token cap
CHUNK_OVERLAP_TOKENS = 48    # ~15% overlap for context continuity
MIN_TAIL_TOKENS = 48         # merge a tiny trailing chunk into the previous one
MIN_CHUNK_TOKENS = 16        # drop fragment chunks below this (noise)

_HEADER_RE = re.compile(r"^(#{1,6})\s+(.*)$")

_enc: tiktoken.Encoding | None = None


def _encoder() -> tiktoken.Encoding:
    global _enc
    if _enc is None:
        _enc = tiktoken.get_encoding("cl100k_base")
    return _enc


def count_tokens(text: str) -> int:
    return len(_encoder().encode(text))


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    return [p for p in (s.strip() for s in parts) if p]


def _blocks_from_section(body: str) -> list[tuple[str, int]]:
    """Break a section body into blocks, each <= CHUNK_MAX_TOKENS."""
    enc = _encoder()
    blocks: list[tuple[str, int]] = []
    for para in re.split(r"\n\s*\n", body):
        para = para.strip()
        if not para:
            continue
        ntok = len(enc.encode(para))
        if ntok <= CHUNK_MAX_TOKENS:
            blocks.append((para, ntok))
            continue
        # Paragraph too big: pack its sentences, hard-splitting any monster sentence.
        cur = ""
        for sent in _split_sentences(para):
            if len(enc.encode(sent)) > CHUNK_MAX_TOKENS:
                if cur:
                    blocks.append((cur, len(enc.encode(cur))))
                    cur = ""
                ids = enc.encode(sent)
                while ids:
                    piece = ids[:CHUNK_MAX_TOKENS]
                    blocks.append((enc.decode(piece), len(piece)))
                    ids = ids[CHUNK_MAX_TOKENS:]
                continue
            candidate = f"{cur} {sent}".strip() if cur else sent
            if cur and len(enc.encode(candidate)) > CHUNK_MAX_TOKENS:
                blocks.append((cur, len(enc.encode(cur))))
                cur = sent
            else:
                cur = candidate
        if cur:
            blocks.append((cur, len(enc.encode(cur))))
    return blocks


def _pack(blocks: list[tuple[str, int]]) -> list[str]:
    """Greedily pack blocks into chunks <= CHUNK_MAX_TOKENS with token overlap."""
    chunks: list[list[tuple[str, int]]] = []
    cur: list[tuple[str, int]] = []
    cur_tok = 0
    for text, ntok in blocks:
        if cur and cur_tok + ntok > CHUNK_MAX_TOKENS:
            chunks.append(cur)
            overlap: list[tuple[str, int]] = []
            otok = 0
            for x in reversed(cur):
                if otok + x[1] > CHUNK_OVERLAP_TOKENS:
                    break
                overlap.insert(0, x)
                otok += x[1]
            cur = list(overlap)
            cur_tok = otok
        cur.append((text, ntok))
        cur_tok += ntok
    if cur:
        chunks.append(cur)

    texts = ["\n\n".join(t for t, _ in group) for group in chunks]
    if len(texts) >= 2 and count_tokens(texts[-1]) < MIN_TAIL_TOKENS:
        texts[-2] = f"{texts[-2]}\n\n{texts[-1]}"
        texts.pop()
    return texts


def _split_sections(markdown: str, page_title: str) -> list[tuple[str, str]]:
    """Group content by nearest preceding header -> [(section_title, body)]."""
    sections: list[tuple[str, str]] = []
    cur_title = page_title or ""
    cur_lines: list[str] = []

    def flush() -> None:
        if any(line.strip() for line in cur_lines):
            sections.append((cur_title, "\n".join(cur_lines).strip()))

    for line in markdown.splitlines():
        m = _HEADER_RE.match(line)
        if m:
            flush()
            cur_title = m.group(2).strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    flush()

    if not sections:
        sections = [(page_title or "", markdown.strip())]
    return sections


def chunk_page(*, url: str, title: str, content: str, content_hash: str) -> list[dict]:
    """Chunk one extracted page into records matching the pg `chunks` columns."""
    url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    records: list[dict] = []
    idx = 0
    for section_title, body in _split_sections(content, title):
        for text in _pack(_blocks_from_section(body)):
            if not text.strip() or count_tokens(text) < MIN_CHUNK_TOKENS:
                continue
            records.append(
                {
                    "id": f"{url_hash}:{idx}",
                    "url": url,
                    "title": title,
                    "section": section_title,
                    "chunk_index": idx,
                    "content_hash": content_hash,
                    "text": text,
                }
            )
            idx += 1
    return records
