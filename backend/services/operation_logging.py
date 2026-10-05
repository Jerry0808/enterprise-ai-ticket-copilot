"""Metadata-only operational logs, not persistent business/audit history."""
from __future__ import annotations

import json
import logging
import os
from functools import wraps
from time import perf_counter
from typing import Callable, ParamSpec, TypeVar

from httpx import ConnectError, TimeoutException
from sqlalchemy.exc import SQLAlchemyError


LOGGER_NAME = "ticket_copilot.operations"
logger = logging.getLogger(LOGGER_NAME)
# Configure only our application logger; leave framework/provider loggers alone.
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False
# Demo startup opts in to metadata-only diagnostics; no framework/provider logs.
if diagnostic_path := os.getenv("DEMO_OPERATION_LOG"):
    handler = logging.FileHandler(diagnostic_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

P = ParamSpec("P")
R = TypeVar("R")


def safe_exception_metadata(error: Exception) -> dict[str, str | int | None]:
    """Only class names and numeric status, never exception text or response bodies."""
    metadata: dict[str, str | int | None] = {"exception_class": type(error).__name__}
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "code", None)
        if type(code) is int and 100 <= code <= 599:
            metadata["http_status"] = code
        if current is not error:
            metadata["cause_class"] = type(current).__name__
        current = current.__cause__
    return metadata


def safe_error_type(error: Exception, stage: str) -> str:
    """Inspect types/status codes only; never stringify an exception or payload."""
    current: BaseException | None = error
    fallback = {
        "retrieval": "retrieval_error",
        "knowledge_linking": "persistence_error",
        "email_inbound_sync": "provider_error",
        "email_outbound_send": "smtp_error",
    }.get(stage, "provider_error")
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names = {cls.__name__ for cls in type(current).__mro__}
        if "PiiRedactionError" in names:
            return "pii_guard_error"
        if isinstance(current, SQLAlchemyError) or names & {
            "KnowledgePersistenceError", "EmailPersistenceError", "EmailPostSendPersistenceError",
        }:
            return "persistence_error"
        if names & {"TicketNotFoundError", "EmailTicketNotFoundError"}:
            return "not_found"
        if names & {"InvalidFinalResponseError", "NonEmailTicketError"}:
            return "validation_error"
        if "TicketAlreadyResolvedError" in names:
            return "already_resolved"
        if "DuplicateEmailDeliveryError" in names:
            return "duplicate_send"
        if "InboundEmailContextMissingError" in names:
            return "missing_email_context"
        if "EmailOutboundConfigurationError" in names:
            return "configuration_error"
        if isinstance(current, ConnectError):
            return "connect_error"
        if isinstance(current, (TimeoutException, TimeoutError)):
            return "timeout_error"
        if getattr(current, "code", None) in (502, 503, 504):
            return "provider_unavailable"
        current = current.__cause__
    return fallback


def _write(fields: dict[str, str | int | None]) -> None:
    # Call sites below explicitly construct these fields; no caller text/dicts enter.
    level = logging.WARNING if fields["status"] in ("failed", "partial_failure") else logging.INFO
    logger.log(level, json.dumps(fields, sort_keys=True))


def observe_operation(stage: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Time existing synchronous business boundaries without changing their result."""
    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        @wraps(function)
        def observed(*args: P.args, **kwargs: P.kwargs) -> R:
            start = perf_counter()
            ticket_id = kwargs.get("ticket_id")
            if ticket_id is None and (ticket := kwargs.get("ticket")) is not None:
                ticket_id = ticket.id
            fields: dict[str, str | int | None] = {
                "ticket_id": ticket_id if type(ticket_id) is int else None,
                "stage": stage,
            }
            try:
                result = function(*args, **kwargs)
            except Exception as error:
                fields.update(status="failed", elapsed_ms=max(0, round((perf_counter() - start) * 1000)),
                              error_type=safe_error_type(error, stage))
                fields.update(safe_exception_metadata(error))
                if type(error).__name__ == "EmailPostSendPersistenceError":
                    fields["smtp_submission"] = "accepted"
                _write(fields)
                raise
            fields.update(status="succeeded", elapsed_ms=max(0, round((perf_counter() - start) * 1000)))
            if stage in ("retrieval", "knowledge_linking"):
                fields["result_count"] = len(result)
            elif stage == "ai_workflow":
                statuses = (result.analysis.status, result.retrieval.status, result.reply.status)
                if statuses[0] in ("succeeded", "skipped") and all(value == "succeeded" for value in statuses[1:]):
                    fields["status"] = "completed"
                elif "failed" in statuses:
                    fields["status"] = "partial_failure"
                else:
                    fields["status"] = "incomplete"
                fields.update(analysis_status=statuses[0], retrieval_status=statuses[1], reply_status=statuses[2])
                # These operations never ran, so zero is not a measured provider latency.
                for name, status in zip(("ai_analysis", "retrieval", "grounded_reply"), statuses):
                    if status == "skipped":
                        _write({"ticket_id": fields["ticket_id"], "stage": name, "status": "skipped", "elapsed_ms": 0})
            elif stage == "email_inbound_sync":
                fields.update(fetched_count=result.fetched, created_count=result.created,
                              duplicate_count=result.skipped_duplicates, malformed_count=result.skipped_malformed)
            elif stage == "email_outbound_send":
                fields["smtp_submission"] = "accepted"
            _write(fields)
            return result
        return observed
    return decorate
