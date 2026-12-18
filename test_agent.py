"""Offline regression tests. No external services or real workbook."""

import os, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
import tools, graph
from streamlit.testing.v1 import AppTest


def fixture(schema, *args):
    if schema == graph.WebsiteIssues:
        return schema(
            overall_score=7, top_recommendation="Clarify opening times"
        ).model_dump()
    if schema == graph.Concept:
        return dict(website_concept="Catalogue", key_features=["Contact"])
    return dict(
        subject="Opening times",
        body="Review appointment hours.",
        pitch_type="website_improvement",
    )


class TestAgent(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.path = (
            Path(stack.enter_context(tempfile.TemporaryDirectory())) / "sample.xlsx"
        )
        self.lead = dict(
            name="Clinic",
            website="https://www.clinic.example/",
            has_website=True,
            email="",
        )
        self.duplicate = dict(
            self.lead, website="http://clinic.example/contact-us/", name="Contact"
        )
        stack.enter_context(
            patch.dict(
                os.environ,
                dict(
                    GROQ_API_KEY="dummy",
                    DEMO_TEST_EMAIL="test@example.org",
                    SENDER_EMAIL="sender@example.org",
                    SENDER_APP_PASSWORD="fake",
                    ALLOW_LIVE_SEND="NO",
                    GROQ_MODEL="llama-3.3-70b-versatile",
                ),
            )
        )
        self.smtp = stack.enter_context(patch("tools.smtplib.SMTP_SSL"))
        self.search = stack.enter_context(
            patch("graph.scrape_leads", return_value=[self.lead, self.duplicate])
        )
        stack.enter_context(
            patch("graph.fetch_website_text", return_value={"page_load_ok": True})
        )
        stack.enter_context(
            patch("graph.find_email_on_website", return_value="business@example.org")
        )
        self.ai = stack.enter_context(patch("graph.generate", side_effect=fixture))
        self.save = stack.enter_context(
            patch(
                "graph.save_to_excel",
                side_effect=lambda rows: tools.save_to_excel(rows, self.path),
            )
        )

    def test_existing(self):
        self.path.write_bytes(tools.excel_bytes([self.lead] * 3))
        res = graph.execute("Dental", "Islamabad")
        self.assertEqual(len(res["rows"]), 1)
        self.assertIn("0 new", res["logs"][-1])
        row = tools.load_from_excel(self.path)[0]
        self.assertEqual(row["email"], "business@example.org")
        self.assertEqual(
            row["email_draft"],
            "Review appointment hours.\n\nBest regards,\nHaris Attique",
        )
        self.assertEqual(
            len(tools.load_from_excel(self.path.with_suffix(".original.xlsx"))), 3
        )
        self.smtp.assert_not_called()

    def test_demo(self):
        r = graph.execute("a", "b", delivery="demo")
        self.assertEqual(r["rows"][0]["status"], "Test sent")
        call = self.smtp.return_value.__enter__.return_value.sendmail
        self.assertEqual(call.call_count, 1)
        self.assertEqual(call.call_args.args[1], "test@example.org")

    def test_failure(self):
        self.ai.side_effect = Exception("model not found")
        r = graph.execute("a", "b", delivery="demo")
        self.assertEqual(r["rows"][0]["status"], "Analysis failed")
        self.smtp.assert_not_called()

    def test_draft_error(self):
        self.ai.side_effect = [fixture(graph.WebsiteIssues), Exception("err")]
        self.assertEqual(
            graph.execute("a", "b", delivery="demo")["rows"][0]["status"],
            "Draft failed",
        )
        self.smtp.assert_not_called()

    def test_empty(self):
        self.search.return_value = []
        self.assertFalse(graph.execute("a", "b")["rows"])
        self.assertFalse(self.path.exists())

    def test_large(self):
        self.search.return_value = [
            dict(name=str(i), website="", has_website=False) for i in range(10)
        ]
        self.assertEqual(len(graph.execute("a", "b", 10)["rows"]), 10)
        self.smtp.assert_not_called()

    def test_model(self):
        self.assertEqual(graph.model_name(), "openai/gpt-oss-120b")
        self.assertIsNotNone(
            graph.ChatGroq(model=graph.model_name()).with_structured_output(
                graph.EmailDraft, method="function_calling"
            )
        )

    def test_live_locked(self):
        with self.assertRaises(ValueError):
            graph.execute("a", "b", delivery="live")
        self.smtp.assert_not_called()

    def test_probe(self):
        t = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run(timeout=15)
        next(b for b in t.button if b.label == "Test Groq").click().run()
        self.assertFalse(t.exception)
        self.assertEqual(self.ai.call_count, 2)
        self.search.assert_not_called()
        self.smtp.assert_not_called()
        self.save.assert_not_called()

    def test_ui(self):
        with patch(
            "tools.load_from_excel",
            return_value=[dict(self.lead, email_draft=float("nan"))],
        ):
            t = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run(
                timeout=15
            )
            self.assertFalse(t.exception)
            t.button[0].click().run()
            self.assertFalse(t.exception)
            self.assertIn(
                "Review appointment hours.\n\nBest regards,\nHaris Attique",
                [f.value for f in t.text],
            )
            t.radio[1].set_value("Saved history").run()
            self.assertFalse(t.exception)
            self.assertNotIn("nan", [f.value for f in t.text])
        self.smtp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
