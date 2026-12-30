import json
import unittest

from refresh_best_bowler_awards import extract_best_bowler


class RefreshBestBowlerAwardsTests(unittest.TestCase):
    def test_records_the_official_top_bowling_card_for_our_team(self):
        payload = '"best_performances":' + json.dumps({
            "bowling": [
                {"team_name": "Anshu 11", "player_name": "Bansal", "wickets": 5},
                {"team_name": "Opponent", "player_name": "Other", "wickets": 3},
            ]
        })
        match = {
            "Match_ID": "22129825",
            "Date": "2026-02-01",
            "Opponent": "KAMAL VRK 11",
            "Source_URL": "https://cricheroes.com/scorecard/22129825/example/scorecard",
        }

        award = extract_best_bowler(payload, match)

        self.assertEqual(award["Award_Type"], "Best Bowler")
        self.assertEqual(award["Player"], "Bansal")
        self.assertEqual(
            award["Source_URL"],
            "https://cricheroes.com/scorecard/22129825/example/cricheroes",
        )

    def test_does_not_count_an_opponent_best_bowler_as_an_our_team_award(self):
        payload = '"best_performances":' + json.dumps({
            "bowling": [{"team_name": "Opponent", "player_name": "Raju", "wickets": 4}]
        })
        match = {
            "Match_ID": "22489604",
            "Date": "2026-02-15",
            "Opponent": "OLD MAN CRICKET CLUB",
            "Source_URL": "https://cricheroes.com/scorecard/22489604/example/scorecard",
        }

        self.assertIsNone(extract_best_bowler(payload, match))


if __name__ == "__main__":
    unittest.main()
