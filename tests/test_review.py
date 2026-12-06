import json
import unittest
from unittest.mock import Mock, patch

from azure.core.exceptions import ResourceExistsError
from fastapi.testclient import TestClient

from function_app import app, web
from review import MAX_BYTES, SAMPLE, clean_csv, review_csv
from storage import save_summary


class ReviewTests(unittest.TestCase):
    def test_sample_review_and_export(self):
        report = review_csv(SAMPLE)
        self.assertEqual(report["counts"], {"ready": 7, "review": 3, "duplicate": 2})
        cleaned = clean_csv(report)
        self.assertNotIn("OPS-105", cleaned)
        self.assertNotIn("OPS-106", cleaned)
        self.assertEqual(review_csv(cleaned.encode())["counts"], {"ready": 7, "review": 0, "duplicate": 0})

    def test_reordered_header_bom_and_formula_like_values(self):
        report = review_csv(
            "\ufeffteam,record_id,duration_minutes,occurred_on\n"
            "=SUM(A1),OPS-01,2,2026-12-01\n"
            "\"Research, West\",OPS-02,0,2026-12-02\n".encode(),
        )
        self.assertEqual(report["counts"], {"ready": 1, "review": 1, "duplicate": 0})
        self.assertNotIn("SUM", clean_csv(report))
        self.assertIn('"Research, West"', clean_csv(report))

    def test_bad_header_empty_content_and_unclosed_quotes(self):
        for data in [
            b"wrong,columns\n",
            SAMPLE.splitlines()[0] + b"\n",
            SAMPLE.splitlines()[0] + b'\n"unterminated',
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                review_csv(data)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web)

    def test_azure_function_routes_the_preview(self):
        self.assertEqual(len(app.get_functions()), 1)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/static/review.js").status_code, 200)
        sample = self.client.get("/api/sample").json()
        self.assertIn("OPS-101", sample["clean_csv"])
        self.assertEqual(self.client.get("/api/sample.csv").content, SAMPLE)

    def test_review_is_downloadable_when_cloud_summary_fails(self):
        with patch("function_app.save_summary", return_value="unavailable"):
            response = self.client.post("/api/review", content=SAMPLE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["storage"], "unavailable")
        self.assertIn("OPS-101", response.json()["clean_csv"])

    def test_invalid_and_oversize_requests_do_not_save_a_summary(self):
        with patch("function_app.save_summary") as store:
            self.assertEqual(self.client.post("/api/review", content=b"bad header").status_code, 422)
            large = self.client.post("/api/review", content=b"x" * (MAX_BYTES + 1))
            self.assertEqual(large.status_code, 413)
            store.assert_not_called()


class StorageTests(unittest.TestCase):
    def test_only_aggregate_summary_is_saved_and_retry_is_safe(self):
        container = Mock()
        with patch("storage.report_container", return_value=container):
            self.assertEqual(save_summary(SAMPLE, review_csv(SAMPLE)), "saved")
            container.upload_blob.side_effect = ResourceExistsError("already exists")
            self.assertEqual(save_summary(SAMPLE, review_csv(SAMPLE)), "saved")

        first, second = container.upload_blob.call_args_list
        self.assertEqual(first.args[0], second.args[0])
        self.assertFalse(first.kwargs["overwrite"])
        self.assertEqual(set(json.loads(first.args[1])), {"reviewed_at", "total", "counts"})
        self.assertNotIn("OPS-101", first.args[1])


if __name__ == "__main__":
    unittest.main()
