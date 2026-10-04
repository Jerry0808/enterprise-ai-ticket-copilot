from __future__ import annotations

import hashlib
import math
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from dotenv import load_dotenv
from google import genai
from google.genai import types

from models import KnowledgeEntry
from services.embedding_validation import EmbeddingValidationError, validate_embedding_vector


BACKEND_DIR = Path(__file__).resolve().parents[1]
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSION = 3072
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"
DOCUMENT_TASK_TYPE = "RETRIEVAL_DOCUMENT"
DEFAULT_TOP_K = 3


class EmbeddingServiceError(RuntimeError):
    """Raised when the external embedding boundary cannot return valid vectors."""


@dataclass(frozen=True)
class RankedKnowledge:
    knowledge: KnowledgeEntry
    similarity: float


class SemanticRetrievalService:
    """Ranks database Knowledge Articles against one Ticket using Gemini embeddings."""

    def __init__(self, client: genai.Client | None = None) -> None:
        self._client = client
        self._cache_lock = threading.Lock()
        self._knowledge_fingerprint: str | None = None
        self._knowledge_vectors: tuple[tuple[float, ...], ...] = ()

    def retrieve(
        self,
        *,
        subject: str,
        description: str,
        knowledge_entries: Sequence[KnowledgeEntry],
        top_k: int = DEFAULT_TOP_K,
    ) -> list[RankedKnowledge]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not knowledge_entries:
            return []

        articles = sorted(knowledge_entries, key=lambda article: article.id)
        document_vectors = self._get_knowledge_vectors(articles)
        query_vector = self._embed_texts(
            [self._build_ticket_text(subject, description)],
            task_type=QUERY_TASK_TYPE,
        )[0]

        ranked = [
            RankedKnowledge(
                knowledge=article,
                similarity=self._cosine_similarity(query_vector, document_vector),
            )
            for article, document_vector in zip(articles, document_vectors)
        ]
        ranked.sort(
            key=lambda result: (-result.similarity, result.knowledge.id)
        )
        return ranked[: min(top_k, len(ranked))]

    def clear_cache(self) -> None:
        """Clear the process-local document cache, primarily for controlled tests."""

        with self._cache_lock:
            self._knowledge_fingerprint = None
            self._knowledge_vectors = ()

    def _get_knowledge_vectors(
        self,
        articles: Sequence[KnowledgeEntry],
    ) -> tuple[tuple[float, ...], ...]:
        fingerprint = self._fingerprint(articles)

        # A single lock prevents concurrent first requests from rebuilding the same
        # document cache. The cache is small (30 articles in the current MVP).
        with self._cache_lock:
            if fingerprint == self._knowledge_fingerprint:
                return self._knowledge_vectors

            vectors = self._embed_texts(
                [self._build_knowledge_text(article) for article in articles],
                task_type=DOCUMENT_TASK_TYPE,
            )
            cached_vectors = tuple(tuple(vector) for vector in vectors)
            self._knowledge_fingerprint = fingerprint
            self._knowledge_vectors = cached_vectors
            return cached_vectors

    def _get_client(self) -> genai.Client:
        if self._client is None:
            load_dotenv(BACKEND_DIR / ".env")
            self._client = genai.Client()
        return self._client

    def _embed_texts(
        self,
        texts: Sequence[str],
        *,
        task_type: str,
    ) -> list[list[float]]:
        try:
            response = self._get_client().models.embed_content(
                model=EMBEDDING_MODEL,
                contents=list(texts),
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=EMBEDDING_DIMENSION,
                ),
            )
        except Exception as error:
            raise EmbeddingServiceError(
                "The embedding provider is temporarily unavailable."
            ) from error

        embeddings = response.embeddings
        if embeddings is None or len(embeddings) != len(texts):
            actual_count = 0 if embeddings is None else len(embeddings)
            raise EmbeddingServiceError(
                "The embedding provider returned an incomplete response: "
                f"expected {len(texts)}, received {actual_count}."
            )

        vectors: list[list[float]] = []
        for embedding in embeddings:
            try:
                vectors.append(validate_embedding_vector(embedding.values, dimension=EMBEDDING_DIMENSION))
            except EmbeddingValidationError:
                raise EmbeddingServiceError("The embedding provider returned an invalid vector.") from None
        return vectors

    @staticmethod
    def _build_ticket_text(subject: str, description: str) -> str:
        return f"Subject: {subject}\nDescription: {description}"

    @staticmethod
    def _build_knowledge_text(article: KnowledgeEntry) -> str:
        return f"Title: {article.title}\nContent: {article.content}"

    @staticmethod
    def _fingerprint(articles: Sequence[KnowledgeEntry]) -> str:
        digest = hashlib.sha256()
        for article in articles:
            for value in (article.id, article.title, article.content):
                encoded = value.encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
        return digest.hexdigest()

    @staticmethod
    def _cosine_similarity(
        left: Sequence[float],
        right: Sequence[float],
    ) -> float:
        if not left or not right or len(left) != len(right):
            raise EmbeddingServiceError("Cannot compare incompatible embedding vectors.")
        try:
            validate_embedding_vector(left, dimension=len(left))
            validate_embedding_vector(right, dimension=len(left))
        except EmbeddingValidationError:
            raise EmbeddingServiceError("Cannot compare invalid embedding vectors.") from None

        dot_product = math.fsum(a * b for a, b in zip(left, right))
        left_magnitude = math.sqrt(math.fsum(value * value for value in left))
        right_magnitude = math.sqrt(math.fsum(value * value for value in right))
        if left_magnitude == 0 or right_magnitude == 0:
            raise EmbeddingServiceError("Cannot compare a zero embedding vector.")
        return dot_product / (left_magnitude * right_magnitude)


semantic_retrieval_service = SemanticRetrievalService()
