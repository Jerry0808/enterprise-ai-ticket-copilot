"""Citation-bearing internal draft separated from customer-sendable representation."""
from dataclasses import dataclass
from html import escape
import re
from uuid import UUID

from pydantic import BaseModel
from sqlmodel import Session, select

from document_rag_models import DocumentRagDraft, DocumentRetrievalRun
from models import Ticket
from services.document_ai_safety_service import prepare_document_for_external_ai
from services.document_retrieval_service import sources_for_run
from services.ticket_ai_workflow_service import ResolvedTicketAiConflict, redact_ticket_for_external_ai
from services.operation_logging import observe_operation


PROMPT_VERSION = "document_grounded_v1.1_citations_v2_conditions_cited_sources"
CONDITIONAL_ACTION_POLICY = """
Conditional operational action contract:
Preserve every source prerequisite, exception, and condition together with its
consequence. A procedure listed in a source is not evidence that it is applicable
to this ticket. Required checks preceding an action are prerequisites, not steps
you may assume have already happened. Only explicit ticket facts can establish
completed checks or approval; retrieved policy text describes rules, not events.
If any required prerequisite is not established, do not state a definite future,
already completed, or guaranteed operational action. Explain what must first be
confirmed and that the procedure applies only after its conditions are satisfied.
Adding "according to procedure" does not preserve a missing condition.
Do not assume internal verification, carrier eligibility, escalation approval,
refund eligibility, appeal initiation, or transfer has occurred.
When explicit ticket facts establish all prerequisites, an action explicitly
supported by the source may be described without inventing its execution or
outcome. When a source has no prerequisite, do not invent one or unnecessarily
weaken a supported action. Preserve supported informational statements, including
the usual 5–10 business days after refund approval and original payment method;
these are not guarantees of an exact arrival date or of this ticket's eligibility.
Before returning the draft, check each operational claim against its source and
the ticket facts. Remove unsupported certainty, not legitimate policy information.
"""
LABEL = re.compile(r"\[S(\d+)\]")
CITATION_GROUP = re.compile(r"[ \t]*\[S\d+\](?:[ \t]*[,，、][ \t]*\[S\d+\])*")


class CitationValidationError(ValueError):
    """Safe reason code only; never include provider output in exceptions."""


class InternalReply(BaseModel):
    internal_reply: str


@dataclass(frozen=True)
class DraftRepresentations:
    internal_reply: str
    customer_reply: str


def validate_citations(internal, labels):
    if not isinstance(internal, str) or not internal.strip():
        raise CitationValidationError("empty_draft")
    allowed = set(labels)
    # Unknown labels have no evidence: discard the marker, never invent a source.
    # The remaining prose still requires human review; this is not claim verification.
    internal = LABEL.sub(lambda match: match.group(0) if "S" + match.group(1) in allowed else "", internal)
    if re.search(r"\[S[^\]]*\]", LABEL.sub("", internal)):
        raise CitationValidationError("malformed_source_label")
    customer = CITATION_GROUP.sub("", internal).strip()
    if not customer:
        raise CitationValidationError("empty_customer_representation")
    return DraftRepresentations(internal.strip(), customer)


def generate_document_reply(ticket, sources, *, client=None):
    from google import genai
    from google.genai import types
    from services.llm_service import CUSTOMER_REPLY_POLICY, LLM_MODEL
    protected = redact_ticket_for_external_ai(ticket=ticket)
    context = []
    for source in sources:
        prepared = prepare_document_for_external_ai(
            f"[{source.source_label}] Document: {source.document_title}\nVersion: {source.version}\n"
            f"Section: {source.section}\nPages: {source.page_start}-{source.page_end}\n"
            f"Authority: {source.source_type}\nContent: {source.content}")
        context.append(escape(prepared.outbound_text))
    policy = CUSTOMER_REPLY_POLICY + CONDITIONAL_ACTION_POLICY + """

Internal review representation contract (the JSON field is internal_reply):
Append supplied [S1], [S2], etc. to policy/process claims using only labels actually
provided. These labels are internal review metadata, not customer-facing text.
Every specific policy, timeline, amount, procedure, or commitment must cite its
supporting supplied source. Cite only sources supporting that statement, not all
retrieved candidates. Do not add unrelated citations to increase citation count.
Each citation must be one complete label, for example [S1][S2], never [S1, S2].
Source precedence: authoritative policy > internal SOP > derived guidance.
SOP/guidance cannot override policy or invent company capabilities. Retrieval does
not establish relevance: if sources do not answer the actual issue, explicitly
state what needs confirmation, do not infer missing policy or operational promises.
Preserve all prerequisite conditions and exceptions. Citation validity is not
factual verification; the human reviewer must verify claim versus source.
"""
    if client is None:
        client = genai.Client(http_options=types.HttpOptions(timeout=60000,
            retry_options=types.HttpRetryOptions(attempts=1)))
    response = client.models.generate_content(model=LLM_MODEL,
        contents=f"<customer_ticket>\nSubject: {escape(protected.redacted_subject)}\n"
                 f"Message: {escape(protected.redacted_description)}\n"
                 f"Summary: {escape(protected.redacted_summary)}\n</customer_ticket>\n"
                 f"<reference_data>\n{'\n\n'.join(context)}\n</reference_data>",
        config={"system_instruction": policy, "response_mime_type": "application/json", "response_schema": InternalReply})
    if not isinstance(response.parsed, InternalReply):
        raise CitationValidationError("invalid_structured_output")
    # Structured output can contain double-escaped paragraph separators.
    # Decode only newlines, never arbitrary Unicode/HTML or other escapes.
    reply = response.parsed.internal_reply.replace("\\r\\n", "\n").replace("\\n", "\n")
    representations = validate_citations(reply, [s.source_label for s in sources])
    return DraftRepresentations(protected.rehydrate_safe(representations.internal_reply),
                                protected.rehydrate_safe(representations.customer_reply))


@observe_operation("grounded_reply")
def generate_and_save_document_draft(engine, ticket_id, run_id, generate=generate_document_reply):
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        run = session.get(DocumentRetrievalRun, UUID(str(run_id)))
        if not ticket or not run or run.ticket_id != ticket_id:
            raise ValueError("Retrieval run does not belong to ticket")
        if ticket.status.lower() == "resolved":
            raise ResolvedTicketAiConflict("Resolved ticket cannot receive AI drafts")
        sources = sources_for_run(session, run.id)
        session.expunge(ticket)
    if not sources:
        raise ValueError("No persisted document evidence")
    generated = generate(ticket, sources)
    # Never trust injected/provider representations without validating again.
    expected = validate_citations(generated.internal_reply, [s.source_label for s in sources])
    if expected.customer_reply != generated.customer_reply:
        raise CitationValidationError("customer_representation_mismatch")
    with Session(engine) as session, session.begin():
        from services.llm_service import LLM_MODEL
        current = session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).one()
        if current.status.lower() == "resolved":
            raise ResolvedTicketAiConflict("Ticket resolved during generation")
        draft = DocumentRagDraft(ticket_id=ticket_id, retrieval_run_id=run.id,
            internal_reply=expected.internal_reply, customer_reply=expected.customer_reply,
            model=LLM_MODEL, prompt_version=PROMPT_VERSION)
        session.add(draft)
        current.ai_suggested_reply = generated.customer_reply
        session.add(current)
        session.flush()
        # Quality research is not part of the formal generation transaction.
        draft_id = draft.id
    return draft_id
