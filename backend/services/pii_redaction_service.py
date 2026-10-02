from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Sequence

from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer,
    RecognizerRegistry,
    RecognizerResult,
)
from presidio_analyzer.nlp_engine import NoOpNlpEngine
from presidio_analyzer.predefined_recognizers import (
    CreditCardRecognizer,
    EmailRecognizer,
)
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig


EMAIL_ADDRESS = "EMAIL_ADDRESS"
TW_PHONE_NUMBER = "TW_PHONE_NUMBER"
TW_NATIONAL_ID = "TW_NATIONAL_ID"
CREDIT_CARD = "CREDIT_CARD"

SUPPORTED_ENTITY_TYPES = (
    EMAIL_ADDRESS,
    TW_PHONE_NUMBER,
    TW_NATIONAL_ID,
    CREDIT_CARD,
)
SAFE_REHYDRATABLE_TYPES = frozenset(
    {
        EMAIL_ADDRESS,
        TW_PHONE_NUMBER,
    }
)

PLACEHOLDER_PREFIXES = {
    EMAIL_ADDRESS: "EMAIL",
    TW_PHONE_NUMBER: "PHONE",
    TW_NATIONAL_ID: "TW_ID",
    CREDIT_CARD: "CREDIT_CARD",
}


class PiiRedactionError(RuntimeError):
    """Raised when local redaction cannot establish a safe external-AI input."""


class TaiwanNationalIdRecognizer(PatternRecognizer):
    """Detect Taiwan National IDs only when their checksum is valid."""

    LETTER_CODES = {
        "A": 10,
        "B": 11,
        "C": 12,
        "D": 13,
        "E": 14,
        "F": 15,
        "G": 16,
        "H": 17,
        "I": 34,
        "J": 18,
        "K": 19,
        "L": 20,
        "M": 21,
        "N": 22,
        "O": 35,
        "P": 23,
        "Q": 24,
        "R": 25,
        "S": 26,
        "T": 27,
        "U": 28,
        "V": 29,
        "W": 32,
        "X": 30,
        "Y": 31,
        "Z": 33,
    }

    def __init__(self) -> None:
        super().__init__(
            supported_entity=TW_NATIONAL_ID,
            supported_language="en",
            patterns=[
                Pattern(
                    name="taiwan-national-id",
                    regex=r"(?<![A-Za-z0-9])[A-Za-z][12]\d{8}(?![A-Za-z0-9])",
                    score=0.85,
                )
            ],
        )

    def validate_result(self, pattern_text: str) -> bool:
        value = pattern_text.upper()
        if len(value) != 10 or value[0] not in self.LETTER_CODES:
            return False

        code = self.LETTER_CODES[value[0]]
        digits = [int(character) for character in value[1:]]
        weighted_sum = (code // 10) + ((code % 10) * 9)
        weighted_sum += sum(
            digit * weight
            for digit, weight in zip(digits, range(8, 0, -1))
        )
        weighted_sum += digits[-1]
        return weighted_sum % 10 == 0


@dataclass(frozen=True)
class DetectedPiiEntity:
    field_name: str
    entity_type: str
    start: int
    end: int
    score: float
    placeholder: str


@dataclass(frozen=True)
class PiiRedactionResult:
    redacted_text: str
    detected_entities: tuple[DetectedPiiEntity, ...]
    placeholder_mapping: Mapping[str, str]
    safe_rehydratable_types: frozenset[str]

    def rehydrate_safe(self, text: str) -> str:
        return _rehydrate_safe(
            text=text,
            detected_entities=self.detected_entities,
            placeholder_mapping=self.placeholder_mapping,
            safe_rehydratable_types=self.safe_rehydratable_types,
        )


@dataclass(frozen=True)
class TicketTextRedaction:
    redacted_subject: str
    redacted_description: str
    redacted_summary: str
    detected_entities: tuple[DetectedPiiEntity, ...]
    placeholder_mapping: Mapping[str, str]
    safe_rehydratable_types: frozenset[str]

    def rehydrate_safe(self, text: str) -> str:
        """Restore only low-risk contact placeholders inside an AI draft."""

        return _rehydrate_safe(
            text=text,
            detected_entities=self.detected_entities,
            placeholder_mapping=self.placeholder_mapping,
            safe_rehydratable_types=self.safe_rehydratable_types,
        )


def _rehydrate_safe(
    *,
    text: str,
    detected_entities: Sequence[DetectedPiiEntity],
    placeholder_mapping: Mapping[str, str],
    safe_rehydratable_types: frozenset[str],
) -> str:
    """Restore only explicitly approved placeholder types."""

    entity_types = {
        entity.placeholder: entity.entity_type
        for entity in detected_entities
    }
    result = text
    for placeholder, original_value in placeholder_mapping.items():
        if entity_types.get(placeholder) in safe_rehydratable_types:
            result = result.replace(placeholder, original_value)
    return result


class PiiRedactionService:
    """Locally detects and tokenizes the limited PII set used by MVP v1."""

    def __init__(
        self,
        *,
        analyzer: AnalyzerEngine | None = None,
        anonymizer: AnonymizerEngine | None = None,
    ) -> None:
        self._analyzer = analyzer or self._create_analyzer()
        self._anonymizer = anonymizer or AnonymizerEngine()

    def redact_text(self, text: str) -> PiiRedactionResult:
        """Redact one free-text value with a self-contained placeholder mapping."""

        try:
            redacted, entities, mapping = self._redact_fields((("text", text),))
        except PiiRedactionError:
            raise
        except Exception as error:
            raise PiiRedactionError(
                "Local PII protection could not safely process the text."
            ) from error

        return PiiRedactionResult(
            redacted_text=redacted["text"],
            detected_entities=tuple(entities),
            placeholder_mapping=MappingProxyType(mapping),
            safe_rehydratable_types=SAFE_REHYDRATABLE_TYPES,
        )

    @staticmethod
    def _create_analyzer() -> AnalyzerEngine:
        registry = RecognizerRegistry(supported_languages=["en"])
        registry.add_recognizer(EmailRecognizer())
        registry.add_recognizer(
            PatternRecognizer(
                supported_entity=TW_PHONE_NUMBER,
                supported_language="en",
                patterns=[
                    Pattern(
                        name="taiwan-mobile",
                        regex=(
                            r"(?<!\d)(?:"
                            r"\+886[\s-]?9\d{2}[\s-]?\d{3}[\s-]?\d{3}"
                            r"|09\d{2}[\s-]?\d{3}[\s-]?\d{3}"
                            r")(?!\d)"
                        ),
                        score=0.85,
                    )
                ],
            )
        )
        registry.add_recognizer(TaiwanNationalIdRecognizer())
        registry.add_recognizer(CreditCardRecognizer())

        nlp_engine = NoOpNlpEngine(
            models=[{"lang_code": "en", "model_name": ""}]
        )
        return AnalyzerEngine(
            registry=registry,
            nlp_engine=nlp_engine,
            supported_languages=["en"],
        )

    def redact_ticket_text(
        self,
        *,
        subject: str,
        description: str,
        summary: str = "",
    ) -> TicketTextRedaction:
        try:
            redacted, entities, mapping = self._redact_fields(
                (
                    ("subject", subject),
                    ("description", description),
                    ("summary", summary),
                )
            )
        except PiiRedactionError:
            raise
        except Exception as error:
            raise PiiRedactionError(
                "Local PII protection could not safely process the Ticket."
            ) from error

        return TicketTextRedaction(
            redacted_subject=redacted["subject"],
            redacted_description=redacted["description"],
            redacted_summary=redacted["summary"],
            detected_entities=tuple(entities),
            placeholder_mapping=MappingProxyType(mapping),
            safe_rehydratable_types=SAFE_REHYDRATABLE_TYPES,
        )

    def _redact_fields(
        self,
        fields: Sequence[tuple[str, str]],
    ) -> tuple[dict[str, str], list[DetectedPiiEntity], dict[str, str]]:
        counters = {entity_type: 0 for entity_type in SUPPORTED_ENTITY_TYPES}
        redacted_fields: dict[str, str] = {}
        detected_entities: list[DetectedPiiEntity] = []
        placeholder_mapping: dict[str, str] = {}

        for field_name, text in fields:
            analyzer_results = self._analyzer.analyze(
                text=text,
                entities=list(SUPPORTED_ENTITY_TYPES),
                language="en",
                score_threshold=0.5,
            )
            ordered_results = sorted(
                analyzer_results,
                key=lambda result: (result.start, result.end, result.entity_type),
            )
            output_parts: list[str] = []
            cursor = 0
            for result in ordered_results:
                if result.start < cursor:
                    continue
                counters[result.entity_type] += 1
                placeholder = (
                    f"[{PLACEHOLDER_PREFIXES[result.entity_type]}_"
                    f"{counters[result.entity_type]}]"
                )
                original_value = text[result.start : result.end]
                output_parts.append(text[cursor : result.start])
                output_parts.append(
                    self._replace_with_placeholder(
                        original_value=original_value,
                        entity_type=result.entity_type,
                        score=result.score,
                        placeholder=placeholder,
                    )
                )
                placeholder_mapping[placeholder] = original_value
                detected_entities.append(
                    DetectedPiiEntity(
                        field_name=field_name,
                        entity_type=result.entity_type,
                        start=result.start,
                        end=result.end,
                        score=result.score,
                        placeholder=placeholder,
                    )
                )
                cursor = result.end
            output_parts.append(text[cursor:])
            redacted_fields[field_name] = "".join(output_parts)

        return redacted_fields, detected_entities, placeholder_mapping

    def _replace_with_placeholder(
        self,
        *,
        original_value: str,
        entity_type: str,
        score: float,
        placeholder: str,
    ) -> str:
        result = self._anonymizer.anonymize(
            text=original_value,
            analyzer_results=[
                RecognizerResult(
                    entity_type=entity_type,
                    start=0,
                    end=len(original_value),
                    score=score,
                )
            ],
            operators={
                entity_type: OperatorConfig(
                    "replace",
                    {"new_value": placeholder},
                )
            },
        )
        if result.text != placeholder:
            raise PiiRedactionError(
                "Local PII protection returned an unexpected redaction result."
            )
        return result.text


pii_redaction_service = PiiRedactionService()
