"""Provider-independent embedding validation; no clients or persistence."""
import math


class EmbeddingValidationError(ValueError):
    """Contains only a fixed validation reason, never vector contents."""


def validate_embedding_vector(value: object, *, dimension: int = 3072) -> list[float]:
    """Return a new finite, numeric, nonzero vector of the expected dimension."""
    if isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 1:
        raise EmbeddingValidationError("Expected dimension must be a positive integer.")
    if not isinstance(value, (list, tuple)) or len(value) != dimension:
        raise EmbeddingValidationError("Unexpected embedding vector dimension.")
    vector: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise EmbeddingValidationError("Embedding elements must be numeric.")
        try:
            number = float(item)
        except (OverflowError, ValueError):
            raise EmbeddingValidationError("Embedding elements must be finite.") from None
        if not math.isfinite(number):
            raise EmbeddingValidationError("Embedding elements must be finite.")
        vector.append(number)
    if not any(vector):
        raise EmbeddingValidationError("Embedding vector must not be all zero.")
    return vector
