import unittest
from pathlib import Path

from pdf_import import is_our_team, parse_match_pdf


ROOT = Path(__file__).resolve().parents[1]


class ParseMatchPdfTests(unittest.TestCase):
    def test_team_aliases_select_only_our_squad(self):
        self.assertTrue(is_our_team("ANSHU 11"))
        self.assertTrue(is_our_team("Anshu Kamal 11"))
        self.assertFalse(is_our_team("Kamal Vrk 11"))

    def test_summary_pdf_extracts_match_and_reconstructed_highlights(self):
        match = parse_match_pdf(
            ROOT / "data/anshu kamal 11 vs dccb patiala - individual Scorecard _ CricHeroes.pdf"
        )

        self.assertEqual(match["date"].isoformat(), "2026-02-08")
        self.assertEqual(match["opponent"], "DCCB PATIALA")
        self.assertEqual(match["outcome"], "Win")
        self.assertEqual(match["team_score"]["runs"], 209)
        self.assertEqual(match["opponent_score"]["runs"], 135)
        self.assertEqual(len(match["batting_highlights"]), 3)
        self.assertEqual(match["batting_highlights"][0]["runs"], 78)
        self.assertEqual(match["batting_highlights"][0]["runs_reconstructed"], "Yes (Balls x SR)")
        self.assertTrue(all(row["team"].lower().startswith("anshu") for row in match["batting_highlights"]))
        self.assertEqual(len(match["bowling_highlights"]), 2)
        self.assertTrue(all(row["team"].lower().startswith("anshu") for row in match["bowling_highlights"]))
        self.assertEqual(match["bowling_highlights"][0]["runs_conceded"], 24)
        self.assertEqual(match["batting_highlights"][0]["pdf_page"], 1)
        self.assertEqual(match["bowling_highlights"][0]["pdf_page"], 2)

    def test_full_scorecard_extracts_both_innings(self):
        match = parse_match_pdf(ROOT / "data/Summary.pdf")

        self.assertEqual(match["outcome"], "No result / incomplete")
        self.assertEqual(match["team_score"]["runs"], 46)
        self.assertEqual(match["opponent_score"]["runs"], 181)
        self.assertEqual(len(match["full_batting"]), 2)
        self.assertEqual(len(match["full_bowling"]), 7)
        self.assertTrue(all(row["team"].lower().startswith("anshu") for row in match["full_batting"]))
        self.assertTrue(all(row["team"].lower().startswith("anshu") for row in match["full_bowling"]))
        manhar = next(row for row in match["full_batting"] if row["player"] == "Manhar Sharma")
        self.assertEqual((manhar["runs"], manhar["balls"], manhar["fours"], manhar["sixes"]), (37, 16, 5, 2))
        wali = next(row for row in match["full_bowling"] if row["player"] == "Wali")
        self.assertEqual((wali["team"], wali["wickets"]), ("Anshu Kamal 11", 3))


if __name__ == "__main__":
    unittest.main()
