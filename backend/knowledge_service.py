"""Knowledge source extraction, chunking, and employee-scoped retrieval."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import KnowledgeChunk, KnowledgeSource, employee_knowledge_sources

MAX_SOURCE_CHARACTERS = 250_000
CHUNK_CHARACTERS = 1_000
CHUNK_OVERLAP = 120

_TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
_STOP_WORDS = {
    "a", "an", "and", "are", "at", "be", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "of", "on", "or", "our", "the", "to",
    "us", "was", "we", "what", "when", "where", "which", "who", "with",
    "you", "your",
}


@dataclass(frozen=True)
class KnowledgePassage:
    source_id: int
    title: str
    source_type: str
    content: str
    question: str | None = None

    def as_context(self) -> str:
        if self.source_type == "faq" and self.question:
            return f"Source: {self.title}\nQuestion: {self.question}\nAnswer: {self.content}"
        return f"Source: {self.title}\nBusiness information: {self.content}"


def chunk_text(text: str) -> list[str]:
    """Split extracted text into bounded, overlapping retrieval chunks."""
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    if len(text) > MAX_SOURCE_CHARACTERS:
        raise ValueError("Extracted text exceeds the 250,000 character limit.")

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_CHARACTERS, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start + CHUNK_CHARACTERS // 2, end),
                           text.rfind(" ", start + CHUNK_CHARACTERS // 2, end))
            if boundary > start:
                end = boundary
        value = text[start:end].strip()
        if value:
            chunks.append(value)
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def load_employee_knowledge(db: Session, employee_id: int) -> tuple[KnowledgePassage, ...]:
    """Load a detached employee-scoped knowledge snapshot for a voice session."""
    rows = db.execute(
        select(
            KnowledgeChunk.source_id,
            KnowledgeChunk.content,
            KnowledgeSource.title,
            KnowledgeSource.source_type,
            KnowledgeSource.question,
        )
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .join(
            employee_knowledge_sources,
            employee_knowledge_sources.c.source_id == KnowledgeSource.id,
        )
        .where(employee_knowledge_sources.c.employee_id == employee_id)
        .order_by(KnowledgeSource.id, KnowledgeChunk.position)
    ).all()
    return tuple(
        KnowledgePassage(
            source_id=row.source_id,
            title=row.title,
            source_type=row.source_type,
            content=row.content,
            question=row.question,
        )
        for row in rows
    )


def _tokens(text: str) -> list[str]:
    return [
        token
        for token in _TOKEN_PATTERN.findall(text.casefold())
        if token not in _STOP_WORDS and len(token) > 1
    ]


class KnowledgeIndex:
    """Precompute a small BM25-style lexical index once per voice session."""

    def __init__(self, passages: tuple[KnowledgePassage, ...] | list[KnowledgePassage]):
        self.passages = tuple(passages)
        self.document_frequency: dict[str, int] = {}
        self.postings: dict[str, list[tuple[int, int]]] = {}
        self.lengths: list[int] = []

        for index, passage in enumerate(self.passages):
            words = _tokens(passage.content + " " + (passage.question or ""))
            self.lengths.append(len(words))
            frequencies: dict[str, int] = {}
            for word in words:
                frequencies[word] = frequencies.get(word, 0) + 1
            for term, frequency in frequencies.items():
                self.document_frequency[term] = self.document_frequency.get(term, 0) + 1
                self.postings.setdefault(term, []).append((index, frequency))
        self.average_length = max(1.0, sum(self.lengths) / max(1, len(self.lengths)))

    def search(self, query: str, *, limit: int = 3) -> tuple[KnowledgePassage, ...]:
        """Return the highest matching passages, or empty when no terms match."""
        query_terms = set(_tokens(query))
        if not query_terms or not self.passages or limit < 1:
            return ()

        scores: dict[int, float] = {}
        total = len(self.passages)
        for term in query_terms:
            frequency_in_docs = self.document_frequency.get(term, 0)
            if not frequency_in_docs:
                continue
            inverse_frequency = math.log1p(
                (total - frequency_in_docs + 0.5) / (frequency_in_docs + 0.5)
            )
            for index, frequency in self.postings[term]:
                normalized = frequency + 1.2 * (
                    0.25 + 0.75 * self.lengths[index] / self.average_length
                )
                scores[index] = scores.get(index, 0.0) + inverse_frequency * (
                    frequency * 2.2 / normalized
                )

        ranked = sorted(scores, key=lambda index: (-scores[index], index))
        return tuple(self.passages[index] for index in ranked[:limit])


def retrieve_relevant_knowledge(
    passages: tuple[KnowledgePassage, ...] | list[KnowledgePassage],
    query: str,
    *,
    limit: int = 3,
) -> tuple[KnowledgePassage, ...]:
    """Rank exact lexical matches locally; worker sessions should reuse an index."""
    return KnowledgeIndex(passages).search(query, limit=limit)
