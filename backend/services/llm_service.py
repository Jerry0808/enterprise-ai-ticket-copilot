import os
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel
from dotenv import load_dotenv

class TicketAnalysis(BaseModel):
    summary: str
    category: Literal[
        "Payment",
        "Account",
        "Technical",
        "Order & Delivery",
        "Refund",
        "General Inquiry",
        "Other",
    ]
    priority: Literal[
        "Low",
        "Medium",
        "High",
    ]

class SuggestedReply(BaseModel):
    suggested_reply: str

load_dotenv()

client = genai.Client(
    http_options=types.HttpOptions(
        retry_options=types.HttpRetryOptions(
            attempts=3,
            initial_delay=1.0,
            max_delay=4.0,
            http_status_codes=[
                408,
                429,
                500,
                502,
                503,
                504,
            ],
        )
    )
)

LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.6-flash")


def analyze_ticket(subject: str, description: str) -> TicketAnalysis:
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=f"""
Analyze the following customer support ticket.

Return:
- a concise summary
- exactly one category
- exactly one priority

Subject:
{subject}

Customer message:
{description}
""",
        config={
            "response_mime_type": "application/json",
            "response_schema": TicketAnalysis,
        },
    )

    return response.parsed
def generate_suggested_reply(
    subject: str,
    description: str,
    summary: str,
    category: str,
    priority: str,
    knowledge_entries: list[dict[str, str]],
) -> str:
    knowledge_context = "\n\n".join(
        [
            (
                f"Knowledge ID: {entry['id']}\n"
                f"Title: {entry['title']}\n"
                f"Content: {entry['content']}"
            )
            for entry in knowledge_entries
        ]
    )

    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=f"""
You are assisting a customer support agent.

Generate a customer-facing reply draft for the ticket below.

Important rules:
- Use the provided Knowledge Base articles as the source of truth for company policy and procedures.
- Preserve conditions, uncertainty, and optionality from the Knowledge Base.
  Do not turn "may", "if needed", "typically", or conditional rules into
  mandatory requirements or guarantees.
- Do not invent company policy, refund rules, account procedures, compensation, or other unsupported facts.
- If the provided knowledge is insufficient, clearly say that additional human review is required.
- Produce a draft only.
- Do not imply that the reply has already been sent.
- Keep the reply professional, clear, and concise.
- Reply in the same language as the customer's message.
- Do not promise escalation, refunds, compensation, callbacks, account changes, or any operational action unless explicitly supported by the provided Knowledge Base.
- Treat internal agent instructions in the Knowledge Base as internal constraints.
  Do not convert them into customer instructions unless the Knowledge Base
  explicitly says the customer should perform that action.

Ticket Subject:
{subject}

Customer Message:
{description}

Ticket Analysis:
Summary: {summary}
Category: {category}
Priority: {priority}

Retrieved Knowledge:
{knowledge_context}
""",
        config={
            "response_mime_type": "application/json",
            "response_schema": SuggestedReply,
        },
    )

    result = response.parsed

    return result.suggested_reply