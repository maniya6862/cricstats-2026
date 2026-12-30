import argparse
import csv
import json
import re
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MATCH_RUNS_FILE = ROOT / "2026_player_runs_by_match.csv"
PLAYER_BOWLING_FILE = ROOT / "player_bowling_by_match.csv"
BOWLING_FIELDS = [
    "Match_ID",
    "Date",
    "Opponent",
    "Innings",
    "Player",
    "Overs",
    "Maidens",
    "Runs_Conceded",
    "Wickets",
    "Economy",
    "Source_URL",
    "Source_File",
]
NEXT_CHUNK_PATTERN = re.compile(
    r'self\.__next_f\.push\(\[1,("(?:\\.|[^"\\])*")\]\)'
)


def is_our_team(team):
    normalized = re.sub(r"[^a-z0-9]", "", str(team or "").lower())
    return normalized.startswith("anshu")


def read_match_sources():
    matches = {}
    with MATCH_RUNS_FILE.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            match_id = row["Match ID"].strip()
            source_url = row["Source"].strip()
            if not source_url.startswith("https://cricheroes.com/scorecard/"):
                continue
            found = re.search(r"/scorecard/(\d+)(?:/|$)", source_url)
            if not found or found.group(1) != match_id:
                raise ValueError(f"Match ID and CricHeroes URL disagree for {match_id}")
            match = {
                "Match_ID": match_id,
                "Date": row["Match Date"],
                "Opponent": row["Opponent"],
                "Source_URL": source_url,
            }
            if match_id in matches and matches[match_id] != match:
                raise ValueError(f"Conflicting source rows for match {match_id}")
            matches[match_id] = match
    return matches


def fetch_scorecard_html(source_url):
    result = subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--retry",
            "4",
            "--retry-all-errors",
            "--retry-delay",
            "2",
            "--max-time",
            "60",
            "--user-agent",
            "Mozilla/5.0 (compatible; CricketStatsRefresh/1.0)",
            source_url,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def extract_page_payload(html):
    return "".join(
        json.loads(match.group(1))
        for match in NEXT_CHUNK_PATTERN.finditer(html)
    )


def extract_scorecards(html):
    payload = extract_page_payload(html)
    key = '"scoreCardData":'
    offset = payload.find(key)
    if offset < 0:
        raise ValueError("CricHeroes response does not contain scoreCardData")
    scorecards, _ = json.JSONDecoder().raw_decode(payload[offset + len(key):])
    if not isinstance(scorecards, list):
        raise ValueError("CricHeroes scoreCardData is not an innings list")
    return scorecards


def extract_bowling_rows(scorecards, match):
    rows = []
    for scorecard in scorecards:
        batting_team = scorecard.get("teamName")
        if is_our_team(batting_team):
            continue
        innings = scorecard.get("inning") or {}
        inning_number = innings.get("inning")
        if inning_number is None:
            raise ValueError(f"Missing innings number in match {match['Match_ID']}")
        for bowler in scorecard.get("bowling") or []:
            player = str(bowler.get("name") or "").strip()
            if not player:
                raise ValueError(f"Missing bowler name in match {match['Match_ID']}")
            overs = int(bowler.get("overs") or 0)
            balls = int(bowler.get("balls") or 0)
            economy = bowler.get("economy_rate")
            rows.append({
                **match,
                "Innings": inning_number,
                "Player": player,
                "Overs": f"{overs}.{balls}",
                "Maidens": int(bowler.get("maidens") or 0),
                "Runs_Conceded": int(bowler.get("runs") or 0),
                "Wickets": int(bowler.get("wickets") or 0),
                "Economy": f"{float(economy):.2f}" if economy not in (None, "") else "",
                "Source_File": "",
            })
    return rows


def read_existing_rows():
    if not PLAYER_BOWLING_FILE.exists():
        return []
    with PLAYER_BOWLING_FILE.open(newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def write_rows(rows):
    temporary = PLAYER_BOWLING_FILE.with_suffix(".csv.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=BOWLING_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(PLAYER_BOWLING_FILE)


def refresh(match_ids=None):
    matches = read_match_sources()
    selected_ids = set(match_ids) if match_ids else set(matches)
    unknown_ids = selected_ids - matches.keys()
    if unknown_ids:
        raise ValueError(f"Unknown public match IDs: {', '.join(sorted(unknown_ids))}")

    existing_rows = read_existing_rows()
    refreshed_rows = [
        row for row in existing_rows if row["Match_ID"] not in selected_ids
    ]
    for index, match_id in enumerate(sorted(selected_ids), start=1):
        match = matches[match_id]
        scorecards = extract_scorecards(fetch_scorecard_html(match["Source_URL"]))
        rows = extract_bowling_rows(scorecards, match)
        refreshed_rows.extend(rows)
        print(f"{index}/{len(selected_ids)} {match_id}: {len(rows)} bowling rows")
        time.sleep(0.25)

    write_rows(refreshed_rows)
    print(
        f"Refreshed {len(selected_ids)} CricHeroes matches; "
        f"{len(refreshed_rows)} total rows saved to {PLAYER_BOWLING_FILE.name}"
    )


def main():
    parser = argparse.ArgumentParser(
        description="Refresh Anshu Kamal 11 bowling rows from CricHeroes match IDs."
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
