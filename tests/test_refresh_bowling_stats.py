import json
import unittest

from refresh_bowling_stats import extract_bowling_rows, extract_scorecards


class RefreshBowlingStatsTests(unittest.TestCase):
    def test_extracts_our_bowlers_from_opponent_batting_innings(self):
        scorecards = [
            {
                "teamName": "Anshu Kamal 11",
                "inning": {"inning": 1},
                "bowling": [{"name": "Opponent bowler", "wickets": 4}],
            },
            {
                "teamName": "DCCB PATIALA",
                "inning": {"inning": 2},
                "bowling": [
                    {
                        "name": "Manhar Sharma",
                        "overs": 3,
                        "balls": 2,
                        "maidens": 1,
                        "runs": 24,
                        "wickets": 3,
                        "economy_rate": "6.00",
                    }
                ],
            },
        ]
        match = {
            "Match_ID": "22319446",
            "Date": "2026-02-08",
            "Opponent": "DCCB PATIALA",
            "Source_URL": "https://cricheroes.com/scorecard/22319446/example",
        }

        rows = extract_bowling_rows(scorecards, match)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Player"], "Manhar Sharma")
        self.assertEqual(rows[0]["Wickets"], 3)
        self.assertEqual(rows[0]["Overs"], "3.2")
        self.assertEqual(rows[0]["Runs_Conceded"], 24)

    def test_extracts_embedded_scorecard_json(self):
        innings = [{"teamName": "Opponent", "inning": {"inning": 2}, "bowling": []}]
        html = (
            "<script>self.__next_f.push([1,"
            + json.dumps('"scoreCardData":' + json.dumps(innings))
            + "])</script>"
        )

        self.assertEqual(extract_scorecards(html), innings)


if __name__ == "__main__":
    unittest.main()
