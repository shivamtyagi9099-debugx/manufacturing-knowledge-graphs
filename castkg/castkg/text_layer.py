"""Build the TEXT layer of the graph.

    (:Document)-[:HAS_CHUNK]->(:Chunk)-[:NEXT]->(:Chunk)
    (:Chunk)-[:MENTIONS {count}]->(:Defect | :Cause | :Part | :Machine ...)

Chunking: each Markdown document is split at its headings; paragraphs are packed
into chunks of at most ~140 words, and every chunk starts with the document title
and section heading so it still makes sense on its own.
Mentions: a deterministic dictionary match of entity names/aliases (text_match.py).
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from . import cypher_lib
from .config import KG_DIR
from .text_match import Entity, Matcher

MAX_WORDS = 140


@dataclass
class ChunkRow:
    id: str
    doc_id: str
    seq: int
    text: str


def _paragraphs(lines: list[str]) -> list[str]:
    paras, buf = [], []
    for line in lines:
        if not line.strip():
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        stripped = line.strip()
        if re.match(r"^(\d+\.|[-*])\s", stripped) and buf and not re.match(r"^(\d+\.|[-*])\s", buf[-1]):
            paras.append(" ".join(buf))      # a list starts a new paragraph
            buf = []
        buf.append(stripped)
    if buf:
        paras.append(" ".join(buf))
    return paras


def split_markdown(doc_id: str, title: str, text: str) -> list[ChunkRow]:
    """Split one Markdown document into chunk rows."""
    sections: list[tuple[str, list[str]]] = []
    heading, body = "", []
    for line in text.splitlines():
        if line.startswith("# "):
            continue                                  # document title (we use `title`)
        if line.startswith("## "):
            if body:
                sections.append((heading, body))
            heading, body = line[3:].strip(), []
            continue
        s = line.strip()
        if s.startswith("*") and s.endswith("*") and not s.startswith("**"):
            continue                                  # italic provenance line
        body.append(line)
    if body:
        sections.append((heading, body))

    chunks: list[ChunkRow] = []
    for heading, lines in sections:
        prefix = f"{title} - {heading}: " if heading else f"{title}: "
        current: list[str] = []
        for para in _paragraphs(lines):
            words = len(para.split())
            if current and sum(len(p.split()) for p in current) + words > MAX_WORDS:
                chunks.append(ChunkRow("", doc_id, 0, prefix + " ".join(current)))
                current = []
            current.append(para)
        if current:
            chunks.append(ChunkRow("", doc_id, 0, prefix + " ".join(current)))
    for i, c in enumerate(chunks, start=1):
        c.seq = i
        c.id = f"{doc_id}#{i:02d}"
    return chunks


def load_entities(graph) -> list[Entity]:
    rows = graph.read(cypher_lib.library("05_text_layer.cypher")["entity_dictionary"])
    return [Entity(r["id"], r["label"], r["name"] or r["id"], tuple(r["aliases"] or ())) for r in rows]


def build_text_layer(graph, log=print) -> dict[str, int]:
    lib = cypher_lib.library("05_text_layer.cypher")
    docs = graph.read(lib["list_documents"])
    graph.write(lib["delete_chunks"])
    all_chunks: list[ChunkRow] = []
    for d in docs:
        path = KG_DIR / "documents" / d["file"]
        all_chunks += split_markdown(d["id"], d["title"], path.read_text(encoding="utf-8"))

    rows = [{"id": c.id, "doc_id": c.doc_id, "seq": c.seq, "text": c.text} for c in all_chunks]
    graph.write(lib["create_chunks"], rows=rows)
    pairs = [{"a": a.id, "b": b.id} for a, b in zip(all_chunks, all_chunks[1:]) if a.doc_id == b.doc_id]
    graph.write(lib["link_next_chunks"], pairs=pairs)

    matcher = Matcher(load_entities(graph))
    by_label: dict[str, list[dict]] = defaultdict(list)
    for c in all_chunks:
        for entity_id, (entity, n) in matcher.counts(c.text).items():
            by_label[entity.label].append({"chunk_id": c.id, "entity_id": entity_id, "count": n})
    mentions = 0
    for label, mrows in sorted(by_label.items()):
        graph.write(cypher_lib.with_label(lib["create_mentions"], label), rows=mrows)
        mentions += len(mrows)
    log(f"  text layer: {len(docs)} documents -> {len(all_chunks)} chunks, {mentions} MENTIONS links")
    return {"documents": len(docs), "chunks": len(all_chunks), "mentions": mentions}


def embed_chunks(graph, client, settings, log=print, batch_size: int = 16) -> int:
    lib = cypher_lib.library("05_text_layer.cypher")
    todo = graph.read(lib["chunks_to_embed"], model=settings.embed_model)
    if not todo:
        log("  embeddings: all chunks already have embeddings")
        return 0
    doc_prefix, _ = settings.embed_prefixes
    done = 0
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        vectors = client.embed(settings.embed_model, [doc_prefix + r["text"] for r in batch])
        dim = len(vectors[0])
        if dim != settings.embed_dim:
            raise ValueError(f"{settings.embed_model} returns {dim}-dimensional vectors but EMBED_DIM={settings.embed_dim}. "
                             f"Set EMBED_DIM={dim} in .env and run: python -m castkg build --reset")
        graph.write(lib["set_embeddings"], rows=[{"id": r["id"], "embedding": v} for r, v in zip(batch, vectors)],
                    model=settings.embed_model)
        done += len(batch)
    log(f"  embeddings: {done} chunks embedded with {settings.embed_model} ({settings.embed_dim} dimensions)")
    return done
