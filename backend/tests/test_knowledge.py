from support import BackendTestCase


class KnowledgeApiTests(BackendTestCase):
    def test_get_knowledge_filters_by_exact_category(self):
        self.add_knowledge(
            knowledge_id="TEST-PAYMENT",
            category="Payment",
            title="Payment guidance",
        )
        self.add_knowledge(
            knowledge_id="TEST-ACCOUNT",
            category="Account",
            title="Account guidance",
        )

        response = self.client.get(
            "/knowledge",
            params={"category": "Payment"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [entry["id"] for entry in response.json()],
            ["TEST-PAYMENT"],
        )

    def test_link_and_read_ticket_knowledge(self):
        ticket = self.create_ticket()
        knowledge = self.add_knowledge(
            knowledge_id="TEST-LINK",
            category="Payment",
        )

        link_response = self.client.post(
            f"/tickets/{ticket.id}/knowledge",
            json={"knowledge_ids": [knowledge.id]},
        )
        read_response = self.client.get(
            f"/tickets/{ticket.id}/knowledge",
        )

        self.assertEqual(link_response.status_code, 200)
        self.assertEqual(
            link_response.json(),
            {
                "ticket_id": ticket.id,
                "knowledge_ids": [knowledge.id],
            },
        )
        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(
            [entry["id"] for entry in read_response.json()],
            [knowledge.id],
        )

    def test_linking_to_missing_ticket_returns_current_not_found(self):
        knowledge = self.add_knowledge(
            knowledge_id="TEST-MISSING-TICKET",
            category="Payment",
        )

        response = self.client.post(
            "/tickets/999999/knowledge",
            json={"knowledge_ids": [knowledge.id]},
        )

        self.assertEqual(response.status_code, 404)

    def test_linking_missing_knowledge_returns_current_not_found(self):
        ticket = self.create_ticket()

        response = self.client.post(
            f"/tickets/{ticket.id}/knowledge",
            json={"knowledge_ids": ["DOES-NOT-EXIST"]},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.client.get(
                f"/tickets/{ticket.id}/knowledge"
            ).json(),
            [],
        )

    def test_reading_knowledge_for_missing_ticket_returns_not_found(self):
        response = self.client.get("/tickets/999999/knowledge")

        self.assertEqual(response.status_code, 404)

    def test_duplicate_link_is_idempotent_under_current_contract(self):
        ticket = self.create_ticket()
        knowledge = self.add_knowledge(
            knowledge_id="TEST-DUPLICATE",
            category="Payment",
        )
        path = f"/tickets/{ticket.id}/knowledge"
        payload = {"knowledge_ids": [knowledge.id]}

        first_response = self.client.post(path, json=payload)
        second_response = self.client.post(path, json=payload)
        linked = self.client.get(path).json()

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(
            [entry["id"] for entry in linked],
            [knowledge.id],
        )
