import argparse
import csv
import json
import re
import time
from pathlib import Path

from refresh_bowling_stats import (
    ROOT,
    extract_page_payload,
    fetch_scorecard_html,
    is_our_team,
    read_match_sources,
)


PLAYER_AWARDS_FILE = ROOT / "player_awards.csv"
AWARD_FIELDS = [
    "Match_ID",
    "Date",
    "Opponent",
    "Award_Type",
    "Player",
    "Team",
    "Source_URL",
]


def extract_best_bowler(payload, match):
    key = '"best_performances":'
    offset = payload.find(key)
    if offset < 0:
        raise ValueError(f"No best-performances data in match {match['Match_ID']}")
    best_performances, _ = json.JSONDecoder().raw_decode(payload[offset + len(key):])
    bowling = best_performances.get("bowling") or []
    if not bowling:
        return None

    winner = bowling[0]
    team = str(winner.get("team_name") or "")
    player = str(winner.get("player_name") or "").strip()
    if not player or not is_our_team(team):
        return None
    return {
        "Match_ID": match["Match_ID"],
        "Date": match["Date"],
        "Opponent": match["Opponent"],
        "Award_Type": "Best Bowler",
        "Player": player,
        "Team": team,
        "Source_URL": match["Source_URL"].rsplit("/", 1)[0] + "/cricheroes",
    }


def read_existing_awards():
    with PLAYER_AWARDS_FILE.open(newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def write_awards(rows):
    temporary = PLAYER_AWARDS_FILE.with_suffix(".csv.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=AWARD_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(PLAYER_AWARDS_FILE)


def refresh(match_ids=None):
    matches = read_match_sources()
    selected_ids = set(match_ids) if match_ids else set(matches)
    unknown_ids = selected_ids - matches.keys()
    if unknown_ids:
        raise ValueError(f"Unknown public match IDs: {', '.join(sorted(unknown_ids))}")

    awards = [
        row for row in read_existing_awards()
        if row["Award_Type"] != "Best Bowler" or row["Match_ID"] not in selected_ids
    ]
    for index, match_id in enumerate(sorted(selected_ids), start=1):
        match = matches[match_id]
        heroes_url = match["Source_URL"].rsplit("/", 1)[0] + "/cricheroes"
        payload = extract_page_payload(fetch_scorecard_html(heroes_url))
        winner = extract_best_bowler(payload, match)
        if winner:
            awards.append(winner)
        print(f"{index}/{len(selected_ids)} {match_id}: {'Anshu award' if winner else 'no Anshu award'}")
        time.sleep(0.25)

    write_awards(awards)
    print(f"Refreshed Best Bowler awards for {len(selected_ids)} CricHeroes matches")


def main():
    parser = argparse.ArgumentParser(
        description="Refresh official Best Bowler Heroes-card awards from CricHeroes."
    )
    parser.add_argument(
        "--match-id",
        action="append",
        dest="match_ids",
        help="Refresh one match ID; may be supplied more than once. Default: all public match IDs.",
    )
    args = parser.parse_args()
    refresh(args.match_ids)


if __name__ == "__main__":
    main()
