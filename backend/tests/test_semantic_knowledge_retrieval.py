from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

from sqlmodel import Session, select

from support import BackendTestCase, main
from services.semantic_retrieval_service import (
    DOCUMENT_TASK_TYPE,
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL,
    QUERY_TASK_TYPE,
    EmbeddingServiceError,
    SemanticRetrievalService,
)
from models import KnowledgeEntry, TicketKnowledge


class SemanticKnowledgeRetrievalTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.service = main.semantic_retrieval_service
        self.service.clear_cache()

    def tearDown(self):
        self.service.clear_cache()
        super().tearDown()

    def _add_ranked_fixture(self):
        ticket = self.create_ticket(category="Payment")
        articles = [
            self.add_knowledge(
                knowledge_id="KB-A",
                title="Account answer",
                category="Account",
            ),
            self.add_knowledge(
                knowledge_id="KB-B",
                title="Payment answer",
                category="Payment",
            ),
            self.add_knowledge(
                knowledge_id="KB-C",
                title="Technical answer",
                category="Technical",
            ),
            self.add_knowledge(
                knowledge_id="KB-D",
                title="Other answer",
                category="Other",
            ),
        ]
        return ticket, articles

    @staticmethod
    def _embedding_side_effect(texts, *, task_type):
        if task_type == QUERY_TASK_TYPE:
            return [[1.0, 0.0]]

        vectors_by_title = {
            "Account answer": [1.0, 0.0],
            "Payment answer": [0.9, 0.1],
            "Technical answer": [0.8, 0.2],
            "Other answer": [0.0, 1.0],
        }
        return [
            next(
                vector
                for title, vector in vectors_by_title.items()
                if f"Title: {title}\n" in text
            )
            for text in texts
        ]

    def test_missing_ticket_returns_not_found_without_embedding(self):
        with patch.object(self.service, "_embed_texts") as embed:
            response = self.client.post("/tickets/999999/knowledge/retrieve")

        self.assertEqual(response.status_code, 404)
        embed.assert_not_called()

    def test_embedding_boundary_uses_selected_model_dimension_and_task_type(self):
        embedding = SimpleNamespace(values=[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1))
        models = Mock()
        models.embed_content.return_value = SimpleNamespace(embeddings=[embedding])
        service = SemanticRetrievalService(
            client=SimpleNamespace(models=models)
        )

        vectors = service._embed_texts(
            ["Subject: test\nDescription: test"],
            task_type=QUERY_TASK_TYPE,
        )

        self.assertEqual(len(vectors), 1)
        self.assertEqual(len(vectors[0]), EMBEDDING_DIMENSION)
        call = models.embed_content.call_args
        self.assertEqual(call.kwargs["model"], EMBEDDING_MODEL)
        self.assertEqual(call.kwargs["contents"], ["Subject: test\nDescription: test"])
        self.assertEqual(call.kwargs["config"].task_type, QUERY_TASK_TYPE)
        self.assertEqual(
            call.kwargs["config"].output_dimensionality,
            EMBEDDING_DIMENSION,
        )

    def test_empty_knowledge_returns_safe_empty_result_without_embedding(self):
        ticket = self.create_ticket()

        with patch.object(self.service, "_embed_texts") as embed:
            response = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ticket_id": ticket.id, "results": []})
        embed.assert_not_called()

    def test_returns_global_ranked_top_three_with_public_contract(self):
        ticket, _ = self._add_ranked_fixture()

        with patch.object(
            self.service,
            "_embed_texts",
            side_effect=self._embedding_side_effect,
        ):
            response = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["ticket_id"], ticket.id)
        self.assertEqual(len(payload["results"]), 3)
        self.assertEqual(
            [result["kb_id"] for result in payload["results"]],
            ["KB-A", "KB-B", "KB-C"],
        )
        self.assertEqual(
            [result["rank"] for result in payload["results"]],
            [1, 2, 3],
        )
        self.assertEqual(payload["results"][0]["category"], "Account")
        self.assertEqual(payload["results"][0]["title"], "Account answer")
        self.assertIsInstance(payload["results"][0]["similarity"], float)

        # Ticket category is Payment, but global retrieval may rank Account first.
        self.assertNotEqual(payload["results"][0]["category"], ticket.category)

    def test_successful_retrieval_does_not_create_ticket_knowledge_links(self):
        ticket, _ = self._add_ranked_fixture()

        with patch.object(
            self.service,
            "_embed_texts",
            side_effect=self._embedding_side_effect,
        ):
            response = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(response.status_code, 200)
        with Session(self.engine) as session:
            links = session.exec(select(TicketKnowledge)).all()
        self.assertEqual(links, [])

    def test_embedding_failure_returns_503_without_business_data_changes(self):
        ticket = self.create_ticket(status="open")
        knowledge = self.add_knowledge(
            knowledge_id="KB-FAIL",
            title="Failure case",
            category="Other",
        )
        self.link_knowledge(ticket.id, knowledge.id)
        ticket_before = self.get_ticket(ticket.id).model_dump()

        with patch.object(
            self.service,
            "_embed_texts",
            side_effect=EmbeddingServiceError("upstream failed"),
        ):
            response = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Semantic retrieval is temporarily unavailable",
        )
        self.assertEqual(self.get_ticket(ticket.id).model_dump(), ticket_before)
        with Session(self.engine) as session:
            links = session.exec(
                select(TicketKnowledge).where(
                    TicketKnowledge.ticket_id == ticket.id
                )
            ).all()
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].knowledge_id, knowledge.id)

    def test_unchanged_knowledge_reuses_cached_document_embeddings(self):
        ticket, _ = self._add_ranked_fixture()

        with patch.object(
            self.service,
            "_embed_texts",
            side_effect=self._embedding_side_effect,
        ) as embed:
            first = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )
            second = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        document_calls = [
            call
            for call in embed.call_args_list
            if call.kwargs["task_type"] == DOCUMENT_TASK_TYPE
        ]
        query_calls = [
            call
            for call in embed.call_args_list
            if call.kwargs["task_type"] == QUERY_TASK_TYPE
        ]
        self.assertEqual(len(document_calls), 1)
        self.assertEqual(len(query_calls), 2)

    def test_knowledge_content_change_invalidates_document_cache(self):
        ticket, articles = self._add_ranked_fixture()

        with patch.object(
            self.service,
            "_embed_texts",
            side_effect=self._embedding_side_effect,
        ) as embed:
            first = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )
            with Session(self.engine) as session:
                article = session.get(KnowledgeEntry, articles[0].id)
                article.content = "Updated verified guidance."
                session.add(article)
                session.commit()
            second = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        document_calls = [
            call
            for call in embed.call_args_list
            if call.kwargs["task_type"] == DOCUMENT_TASK_TYPE
        ]
        self.assertEqual(len(document_calls), 2)


if __name__ == "__main__":
    import unittest

    unittest.main()
