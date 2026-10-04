from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from services.embedding_validation import EmbeddingValidationError, validate_embedding_vector
from services.semantic_retrieval_service import EmbeddingServiceError, SemanticRetrievalService


class EmbeddingValidationTests(unittest.TestCase):
    def valid(self):
        return [1.0] + [0.0] * 3071

    def test_valid_3072_vector_is_copied_without_normalization(self):
        original = self.valid()
        vector = validate_embedding_vector(original)
        self.assertEqual(vector, original)
        self.assertIsNot(vector, original)
        self.assertEqual(validate_embedding_vector(tuple(original)), original)

    def test_wrong_dimension_nonfinite_nonnumeric_and_zero_are_rejected(self):
        invalid = [None, "not-a-vector", [1.0], [0.0] * 3072]
        invalid += [[value] + self.valid()[1:] for value in (
            float("nan"), float("inf"), -float("inf"), "synthetic-secret", None, True, 10 ** 400,
        )]
        for value in invalid:
            with self.subTest(kind=type(value).__name__), self.assertRaises(EmbeddingValidationError) as caught:
                validate_embedding_vector(value)
            self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_article_provider_boundary_rejects_invalid_output(self):
        models = Mock()
        service = SemanticRetrievalService(client=SimpleNamespace(models=models))
        for vector in ([1.0], [0.0] * 3072, [float("nan")] + self.valid()[1:],
                       [float("inf")] + self.valid()[1:], [-float("inf")] + self.valid()[1:],
                       ["synthetic-secret"] + self.valid()[1:]):
            with self.subTest(kind=type(vector[0]).__name__):
                models.embed_content.return_value = SimpleNamespace(embeddings=[SimpleNamespace(values=vector)])
                with self.assertRaises(EmbeddingServiceError):
                    service._embed_texts(["synthetic safe text"], task_type="RETRIEVAL_DOCUMENT")
        self.assertEqual(models.embed_content.call_count, 6)

    def test_cosine_boundary_does_not_rank_nonfinite_or_zero_vectors(self):
        for vector in ([float("nan"), 1.0], [float("inf"), 1.0], [0.0, 0.0], ["bad", 1.0]):
            with self.assertRaises(EmbeddingServiceError):
                SemanticRetrievalService._cosine_similarity(vector, [1.0, 0.0])
        self.assertEqual(SemanticRetrievalService._cosine_similarity([1.0, 0.0], [1.0, 0.0]), 1.0)
