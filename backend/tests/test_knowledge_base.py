import io
import unittest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
import main
from document_extraction import DocumentExtractionError, extract_document_text
from knowledge_service import KnowledgeIndex, KnowledgePassage, load_employee_knowledge
from models import Base, Employee, KnowledgeChunk, KnowledgeSource, employee_knowledge_sources


class KnowledgeBaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.Session = sessionmaker(bind=cls.engine, autoflush=False)

        def override_get_db():
            session = cls.Session()
            try:
                yield session
            finally:
                session.close()

        main.app.dependency_overrides[database.get_db] = override_get_db

    @classmethod
    def tearDownClass(cls):
        main.app.dependency_overrides.clear()
        cls.engine.dispose()

    def setUp(self):
        with self.Session() as session:
            session.execute(delete(employee_knowledge_sources))
            session.execute(delete(KnowledgeChunk))
            session.execute(delete(KnowledgeSource))
            session.execute(delete(Employee))
            session.add_all(
                [
                    Employee(
                        name="Asha",
                        role="Sales",
                        instructions="Help callers.",
                        language="en-IN",
                        code_mixing=False,
                        voice="Nalini",
                    ),
                    Employee(
                        name="Maya",
                        role="Support",
                        instructions="Help customers.",
                        language="en-IN",
                        code_mixing=False,
                        voice="Nalini",
                    ),
                ]
            )
            session.commit()
            self.employee_ids = [row.id for row in session.query(Employee).order_by(Employee.id)]
        self.client = TestClient(main.app)

    def test_document_text_extraction_and_file_guards(self):
        self.assertEqual(
            extract_document_text("policy.txt", b"UTF-8 business policy"),
            "UTF-8 business policy",
        )
        self.assertEqual(
            extract_document_text("hours.csv", b"day,hours\nMonday,9 to 5"),
            "day | hours\nMonday | 9 to 5",
        )
        with self.assertRaises(DocumentExtractionError):
            extract_document_text("invoice.exe", b"data")
        with self.assertRaises(DocumentExtractionError):
            extract_document_text("broken.pdf", b"not a pdf")

    def test_docx_upload_extracts_and_persists_after_refresh(self):
        document = Document()
        document.add_paragraph("Return window: 30 days with a receipt.")
        stream = io.BytesIO()
        document.save(stream)
        response = self.client.post(
            "/api/knowledge/upload",
            data={"title": "Returns", "employee_ids": f"[{self.employee_ids[0]}]"},
            files={
                "file": (
                    "returns.docx",
                    stream.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        source_id = response.json()["id"]
        self.assertIn("30 days", response.json()["content"])

        # A second request reads the committed source, assigned employee, and search chunk.
        refreshed = self.client.get(f"/api/knowledge/{source_id}")
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.json()["employee_ids"], [self.employee_ids[0]])
        with self.Session() as session:
            self.assertGreater(
                session.query(KnowledgeChunk).filter_by(source_id=source_id).count(), 0
            )

    def test_manual_and_faq_crud_preserves_employee_associations(self):
        created = self.client.post(
            "/api/knowledge",
            json={
                "title": "Store location",
                "source_type": "manual",
                "content": "Our main store is in Jubilee Hills, Hyderabad.",
                "employee_ids": self.employee_ids,
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        source_id = created.json()["id"]
        self.assertCountEqual(created.json()["employee_ids"], self.employee_ids)

        faq = self.client.post(
            "/api/knowledge",
            json={
                "title": "Opening hours",
                "source_type": "faq",
                "question": "When are you open?",
                "content": "We are open Monday through Saturday from nine to five.",
                "employee_ids": [self.employee_ids[0]],
            },
        )
        self.assertEqual(faq.status_code, 201, faq.text)
        faq_id = faq.json()["id"]

        updated = self.client.patch(
            f"/api/knowledge/{source_id}",
            json={
                "title": "Updated store location",
                "content": "The store is at 10 Example Road, Jubilee Hills.",
                "employee_ids": [self.employee_ids[1]],
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["employee_ids"], [self.employee_ids[1]])
        with self.Session() as session:
            passages = load_employee_knowledge(session, self.employee_ids[1])
            self.assertEqual(len(passages), 1)
            unmodified_employee_passages = load_employee_knowledge(session, self.employee_ids[0])
            self.assertEqual(len(unmodified_employee_passages), 1)
            self.assertEqual(unmodified_employee_passages[0].title, "Opening hours")

        deleted = self.client.delete(f"/api/knowledge/{faq_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/api/knowledge/{faq_id}").status_code, 404)

    def test_local_retrieval_returns_only_matching_employee_information(self):
        passages = (
            # Source text is deliberately distinct so the ranking is deterministic.
            KnowledgePassage(
                1, "Returns", "faq", "Returns are accepted within thirty days.", "What is the return window?"
            ),
            KnowledgePassage(
                2, "Address", "manual", "The office is located in Jubilee Hills."
            ),
        )
        index = KnowledgeIndex(passages)
        self.assertEqual(index.search("How many days for returns?")[0].title, "Returns")
        self.assertEqual(index.search("What are the payment options?"), ())

    def test_missing_employee_assignment_is_rejected(self):
        response = self.client.post(
            "/api/knowledge",
            json={
                "title": "Pricing",
                "source_type": "manual",
                "content": "Prices are confirmed by the sales team.",
                "employee_ids": [999999],
            },
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
