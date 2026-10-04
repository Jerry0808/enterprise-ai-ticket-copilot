"""Local preparation boundary for future document AI input, not enterprise DLP.

No provider calls, database writes, content logging, or rehydration. Persisted
source content must remain unchanged; only outbound copies may be redacted.
"""
from dataclasses import dataclass, field
import hashlib

from services.pii_redaction_service import (
    PiiRedactionService, SUPPORTED_ENTITY_TYPES, pii_redaction_service,
)


DOCUMENT_SAFETY_POLICY = "document_pii_redaction_v1"


class DocumentAiSafetyError(RuntimeError):
    """Safe failure without the underlying detector exception or input."""


@dataclass(frozen=True)
class DocumentSafetyMetadata:
    policy_version: str
    redacted_entity_count: int
    entity_types: tuple[str, ...]
    outbound_sha256: str


@dataclass(frozen=True)
class PreparedDocumentAiInput:
    # repr must not implicitly log text, including unsupported secret formats.
    outbound_text: str = field(repr=False)
    metadata: DocumentSafetyMetadata


def prepare_document_for_external_ai(
    content: str, *, pii_service: PiiRedactionService | None = None,
) -> PreparedDocumentAiInput:
    """Fail closed; return only redacted text and allowlisted metadata.

    Phase 5 must use this on the complete final embedding input, including any
    title/section prefix, immediately before submission. No raw fallback.
    """
    try:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Document text is required")
        protected = (pii_service or pii_redaction_service).redact_text(content)
        outbound = protected.redacted_text
        if not isinstance(outbound, str) or not outbound.strip():
            raise ValueError("Invalid redaction output")
        for entity in protected.detected_entities:
            if entity.entity_type not in SUPPORTED_ENTITY_TYPES or entity.placeholder not in outbound:
                raise ValueError("Invalid redaction metadata")
        for original in protected.placeholder_mapping.values():
            if not isinstance(original, str) or not original or original in outbound:
                raise ValueError("Detected personal information was not removed")
        return PreparedDocumentAiInput(
            outbound_text=outbound,
            metadata=DocumentSafetyMetadata(
                policy_version=DOCUMENT_SAFETY_POLICY,
                redacted_entity_count=len(protected.detected_entities),
                entity_types=tuple(sorted({entity.entity_type for entity in protected.detected_entities})),
                outbound_sha256=hashlib.sha256(outbound.encode("utf-8")).hexdigest(),
            ),
        )
    except Exception:
        # Suppress detector context: it may contain the original input. Callers
        # may log this fixed error, but never content or exception tracebacks.
        raise DocumentAiSafetyError("Document AI input blocked by local safety processing.") from None
