"""Regression for the explicitly approved LaTeX \\eta mapping."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from latex_lite import latex_to_runs, latex_to_text  # noqa: E402


class EtaRegression(unittest.TestCase):
    def test_eta_is_unicode(self):
        self.assertEqual(latex_to_text(r"\eta"), "η")
        self.assertEqual(latex_to_runs(r"\eta"), [("η", None, False)])

    def test_display_efficiency_formula(self):
        runs = latex_to_runs(r"\eta_{display}=\frac{N_{frame}B_{frame}r}{f_{bus}}")
        self.assertEqual(runs[0], ("η", None, False))
        self.assertIn(("display", "sub", False), runs)
        self.assertNotIn("\\eta", "".join(text for text, _, _ in runs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
