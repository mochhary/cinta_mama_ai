import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app import main


class KnowledgeBaseCrudTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="kb-crud-test-"))
        self.original_kb_path = main.KNOWLEDGE_BASE_PATH
        self.original_upload_dir = main.UPLOAD_DIR
        self.original_vector_store = main.vector_store
        self.original_ingest_document = main.ingest_document
        self.delete_by_source = Mock(return_value=1)
        main.KNOWLEDGE_BASE_PATH = str(self.root)
        main.UPLOAD_DIR = self.root / "uploads"
        main.vector_store = SimpleNamespace(
            delete_by_source=self.delete_by_source,
            list_sources=Mock(return_value=[]),
        )
        main.ingest_document = Mock(return_value=1)
        self.client = TestClient(main.app)

    def tearDown(self):
        main.KNOWLEDGE_BASE_PATH = self.original_kb_path
        main.UPLOAD_DIR = self.original_upload_dir
        main.vector_store = self.original_vector_store
        main.ingest_document = self.original_ingest_document
        shutil.rmtree(self.root)

    def test_create_read_update_and_delete_text_document(self):
        created = self.client.post(
            "/documents/content",
            json={"filename": "guide.md", "content": "# Guide\nOriginal text"},
        )
        self.assertEqual(created.status_code, 201)
        path = created.json()["path"]

        read = self.client.get("/documents/content", params={"path": path})
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json()["content"], "# Guide\nOriginal text")

        updated = self.client.put(
            "/documents/content",
            params={"path": path},
            json={"content": "# Guide\nUpdated text"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual((self.root / path).read_text(encoding="utf-8"), "# Guide\nUpdated text")

        deleted = self.client.delete("/documents/content", params={"path": path})
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse((self.root / path).exists())
        self.delete_by_source.assert_called_once_with(main.OPENSEARCH_INDEX, "guide.md")

    def test_duplicate_create_is_rejected(self):
        payload = {"filename": "guide.md", "content": "Material"}
        self.assertEqual(self.client.post("/documents/content", json=payload).status_code, 201)
        duplicate = self.client.post("/documents/content", json=payload)
        self.assertEqual(duplicate.status_code, 409)

    def test_failed_update_restores_previous_file_and_index(self):
        created = self.client.post(
            "/documents/content",
            json={"filename": "guide.md", "content": "Previous content"},
        )
        path = created.json()["path"]
        main.ingest_document.side_effect = [RuntimeError("index unavailable"), 1]

        response = self.client.put(
            "/documents/content",
            params={"path": path},
            json={"content": "Unindexed update"},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual((self.root / path).read_text(encoding="utf-8"), "Previous content")
        self.assertEqual(main.ingest_document.call_count, 3)

    def test_replacing_pdf_keeps_path_and_reindexes(self):
        path = self.root / "uploads" / "manual.pdf"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"%PDF-1.4 old")

        response = self.client.put(
            "/documents/file",
            params={"path": "uploads/manual.pdf"},
            files={"file": ("replacement.pdf", b"%PDF-1.4 new", "application/pdf")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(path.read_bytes(), b"%PDF-1.4 new")
        main.ingest_document.assert_called_once()

    def test_path_traversal_is_rejected(self):
        response = self.client.get("/documents/content", params={"path": "../../outside.md"})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
