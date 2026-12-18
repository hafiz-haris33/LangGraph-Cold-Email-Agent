import graph, unittest


class Signoff(unittest.TestCase):
    def test_examples(self):
        for end in [
            "Best regards,\n[Your Name]\n[Your Company]\n[Phone]\n[Website]",
            "Best regards,\n[Your Name]\n[Your Company]\n[Phone] | [Email]",
            "[Your Name]",
            "",
        ]:
            self.assertEqual(
                graph.finish_draft(
                    dict(subject="Idea", body="Hi,\n\nInterested?\n\n" + end)
                )["body"],
                "Hi,\n\nInterested?\n\nBest regards,\nHaris Attique",
            )

    def test_unresolved(self):
        with self.assertRaises(ValueError):
            graph.finish_draft(dict(subject="Idea", body="Hi [Name],\n\nInterested?"))
