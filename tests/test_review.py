import csv
import io
import json
import unittest
from unittest.mock import Mock, patch

from azure.core.exceptions import ResourceExistsError
from fastapi.testclient import TestClient

from function_app import app, web
from review import MAX_BYTES, SAMPLE, review_csv
from storage import save_summary


class ReviewTests(unittest.TestCase):
    def test_sample_review_and_export(self):
        report = review_csv(SAMPLE)
        self.assertEqual(report["counts"], {"ready": 7, "review": 3, "duplicate": 2})
        cleaned = report["clean_csv"]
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
        self.assertNotIn("SUM", report["clean_csv"])
        self.assertIn('"Research, West"', report["clean_csv"])

    def test_bad_header_empty_content_and_unclosed_quotes(self):
        for data in [
            b"wrong,columns\n",
            SAMPLE.splitlines()[0] + b"\n",
            SAMPLE.splitlines()[0] + b'\n"unterminated',
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                review_csv(data)

    def test_requires_each_operations_column_once(self):
        with self.assertRaisesRegex(ValueError, "required operations columns"):
            review_csv(b"record_id,team,occurred_on,equipment\nA,Production,2026-12-03,Truck\n")
        with self.assertRaisesRegex(ValueError, "only once"):
            review_csv(b"record_id,team,occurred_on,duration_minutes, RECORD_ID \nA,Production,2026-12-03,5,B\n")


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

    def test_exports_match_each_status_and_preserve_extra_columns(self):
        header = ["reference", "Team", "priority", "record_id", "owner", "duration_minutes",
                  "occurred_on", "notes", "source", "location", "cost", "tag", "ticket", "shift"]
        ready = ["0009", "Logistics", "High", "A-001", "Sam", "035", "2026-12-03",
                 'Line 1, "quoted"\nLine 2', "manual", "N1", "17.20", "=1+1", "AB-11", "Day"]
        invalid = ready.copy()
        invalid[3] = "A-002"
        invalid[5] = "unknown"
        malformed = [*ready[:3], "A-003", *ready[4:-1]]
        duplicate = [*ready[:3], "A-004", *ready[4:]]
        source = io.StringIO(newline="")
        csv.writer(source).writerows([header, ready, invalid, malformed, duplicate, duplicate])

        response = self.client.post("/api/review", content=source.getvalue().encode())
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["counts"], {"ready": 1, "review": 2, "duplicate": 2})
        self.assertNotIn("reference", report["rows"][0])
        for cells in (ready, invalid, malformed, duplicate):
            cells[11] = "'=1+1"
        details = {row["record_id"]: [str(row["row"]), " ".join(row["issues"])] for row in report["rows"]}
        expected = {
            "all": [ready, invalid, malformed, duplicate, duplicate],
            "ready": [ready],
            "review": [[*invalid, *details["A-002"]], [*malformed, "", *details["A-003"]]],
            "duplicate": [duplicate, duplicate],
        }
        exports = {**report["exports"], "ready": report["clean_csv"]}
        for status, expected_rows in expected.items():
            with self.subTest(status=status):
                exported = list(csv.reader(io.StringIO(exports[status])))
                fields = [*header, "ops_review_row", "ops_review_issues"] if status == "review" else header
                self.assertEqual(exported, [fields, *expected_rows])

    def test_invalid_and_oversize_requests_do_not_save_a_summary(self):
        with patch("function_app.save_summary") as store:
            self.assertEqual(self.client.post("/api/review", content=b"bad header").status_code, 422)
            large = self.client.post("/api/review", content=b"x" * (MAX_BYTES + 1))
            self.assertEqual(large.status_code, 413)
            store.assert_not_called()

    def test_map_custom_and_repeated_headers_by_position(self):
        data = b"Ticket ID,Date,Group,Minutes,Group,Notes\nA-1,2026-12-01,ignore,14,Support,keep\n"
        columns = self.client.post("/api/columns", content=data)
        self.assertEqual(columns.json(), {
            "columns": ["Ticket ID", "Date", "Group", "Minutes", "Group", "Notes"],
            "suggested": {},
        })
        self.assertEqual(columns.headers["cache-control"], "no-store")
        with patch("function_app.save_summary", return_value="local") as store:
            self.assertEqual(self.client.post("/api/review", content=data).status_code, 422)
            for mapping in ("0,1,4,4", "0,1,-1,3", "0,1,99,3", "0,1,4"):
                invalid = self.client.post("/api/review", content=data, headers={"X-Column-Mapping": mapping})
                self.assertEqual(invalid.status_code, 422)
            store.assert_not_called()
            response = self.client.post("/api/review", content=data, headers={"X-Column-Mapping": "0,1,4,3"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"][0]["team"], "Support")
        self.assertEqual(list(csv.reader(io.StringIO(response.json()["clean_csv"]))), [
            ["Ticket ID", "Date", "Group", "Minutes", "Group", "Notes"],
            ["A-1", "2026-12-01", "ignore", "14", "Support", "keep"],
        ])

    def test_review_annotations_handle_blank_rows_and_surplus_cells(self):
        data = (b"record_id,occurred_on,team,duration_minutes,ops_review_row\n\n"
                b"A-1,wrong date,Platform,5,previous value,surplus cell\n")
        result = review_csv(data)
        header, row = list(csv.reader(io.StringIO(result["exports"]["review"])))
        self.assertEqual(header[-4:], [
            "ops_review_row", "ops_review_extra_1", "ops_review_row_2", "ops_review_issues",
        ])
        self.assertEqual(row[-4:-1], ["previous value", "surplus cell", "3"])
        self.assertIn("wrong number", row[-1])
        self.assertIn("YYYY-MM-DD", row[-1])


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
