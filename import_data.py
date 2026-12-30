import csv
import os
import re
from datetime import datetime
from pathlib import Path

import mysql.connector
import openpyxl


ROOT = Path(__file__).resolve().parent
PLAYER_AWARDS_FILE = ROOT / "player_awards.csv"
PLAYER_BOWLING_FILE = ROOT / "player_bowling_by_match.csv"
TEAM_TABLES = {
    "batting_highlights",
    "bowling_highlights",
    "full_scorecard_batting",
    "full_scorecard_bowling",
    "player_match_runs",
}


def is_our_team(team):
    return re.sub(r"[^a-z0-9]", "", str(team or "").lower()).startswith("anshu")

SHEETS = [
    ("2026_player_performance_summary.xlsx", "Overview", "season_overview", [
        ("Metric", "metric"),
        ("Value", "value_text"),
    ]),
    ("2026_player_performance_summary.xlsx", "Matches", "matches", [
        ("Date", "match_date"),
        ("Opponent", "opponent"),
        ("Outcome", "outcome"),
        ("Winner", "winner"),
        ("Margin", "margin"),
        ("Team_Score", "team_score"),
        ("Team_Runs", "team_runs"),
        ("Team_Wickets", "team_wickets"),
        ("Team_Overs", "team_overs"),
        ("Opponent_Score", "opponent_score"),
        ("Opponent_Runs", "opponent_runs"),
        ("Opponent_Wickets", "opponent_wickets"),
        ("Opponent_Overs", "opponent_overs"),
        ("Score_Inferred", "score_inferred"),
        ("Source_File", "source_file"),
    ]),
    ("2026_player_performance_summary.xlsx", "Batting highlights", "batting_highlights", [
        ("Date", "match_date"),
        ("Player", "player"),
        ("Team", "team"),
        ("Runs", "runs"),
        ("Balls", "balls"),
        ("Fours", "fours"),
        ("Sixes", "sixes"),
        ("Strike_Rate", "strike_rate"),
        ("Source_File", "source_file"),
        ("PDF_Page", "pdf_page"),
        ("Runs_Reconstructed", "runs_reconstructed"),
        ("Our_Team", "our_team"),
    ]),
    ("2026_player_performance_summary.xlsx", "Batting leaders", "batting_leaders", [
        ("Player", "player"),
        ("Highlight_Appearances", "highlight_appearances"),
        ("Runs_in_Highlighted_Matches", "runs_in_highlighted_matches"),
        ("Highest_Highlighted_Score", "highest_highlighted_score"),
        ("Balls_in_Highlighted_Matches", "balls_in_highlighted_matches"),
        ("Fours", "fours"),
        ("Sixes", "sixes"),
        ("Weighted_SR", "weighted_sr"),
    ]),
    ("2026_player_performance_summary.xlsx", "Bowling highlights", "bowling_highlights", [
        ("Date", "match_date"),
        ("Player", "player"),
        ("Team", "team"),
        ("Overs", "overs"),
        ("Maidens", "maidens"),
        ("Wickets", "wickets"),
        ("Runs_Conceded", "runs_conceded"),
        ("Economy", "economy"),
        ("Source_File", "source_file"),
        ("PDF_Page", "pdf_page"),
        ("Runs_Reconstructed", "runs_reconstructed"),
        ("Our_Team", "our_team"),
    ]),
    ("2026_player_performance_summary.xlsx", "Bowling leaders", "bowling_leaders", [
        ("Player", "player"),
        ("Highlight_Spells", "highlight_spells"),
        ("Wickets_in_Highlighted_Spells", "wickets_in_highlighted_spells"),
        ("Runs_Conceded_in_Highlighted_Spells", "runs_conceded_in_highlighted_spells"),
        ("Overs_in_Highlighted_Spells", "overs_in_highlighted_spells"),
        ("Maidens", "maidens"),
        ("Weighted_Economy", "weighted_economy"),
    ]),
    ("2026_player_performance_summary.xlsx", "Full scorecard batting", "full_scorecard_batting", [
        ("Date", "match_date"),
        ("Innings", "innings"),
        ("Team", "team"),
        ("Player", "player"),
        ("Dismissal", "dismissal"),
        ("Runs", "runs"),
        ("Balls", "balls"),
        ("Minutes", "minutes"),
        ("Fours", "fours"),
        ("Sixes", "sixes"),
        ("Strike_Rate", "strike_rate"),
        ("Source_File", "source_file"),
    ]),
    ("2026_player_performance_summary.xlsx", "Full scorecard bowling", "full_scorecard_bowling", [
        ("Date", "match_date"),
        ("Innings", "innings"),
        ("Batting_Team", "batting_team"),
        ("Team", "team"),
        ("Player", "player"),
        ("Overs", "overs"),
        ("Maidens", "maidens"),
        ("Runs_Conceded", "runs_conceded"),
        ("Wickets", "wickets"),
        ("Economy", "economy"),
        ("Source_File", "source_file"),
    ]),
    ("2026_player_runs_by_match.xlsx", "Player Match Runs", "player_match_runs", [
        ("Match Date", "match_date"),
        ("Player", "player"),
        ("Team", "team"),
        ("Opponent", "opponent"),
        ("Runs", "runs"),
        ("Balls", "balls"),
        ("4s", "fours"),
        ("6s", "sixes"),
        ("Scorecard Entries", "scorecard_entries"),
        ("Match ID", "match_ref"),
        ("Source", "source_url"),
        ("Data Status", "data_status"),
    ]),
    ("2026_player_runs_by_match.xlsx", "Match Coverage", "match_coverage", [
        ("Match Date", "match_date"),
        ("Match ID", "match_ref"),
        ("Team", "team"),
        ("Opponent", "opponent"),
        ("Player-match rows", "player_match_rows"),
        ("Source", "source_url"),
        ("Data Status", "data_status"),
    ]),
]


def connection():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        database=os.getenv("MYSQL_DATABASE", "cricket_stats"),
        user=os.getenv("MYSQL_USER", "cricket_app"),
        password=os.getenv("MYSQL_PASSWORD", "cricket_local"),
        charset="utf8mb4",
    )


def read_sheet(filename, sheet_name, table, columns):
    workbook = openpyxl.load_workbook(ROOT / filename, read_only=True, data_only=True)
    sheet = workbook[sheet_name]
    headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
    indexes = [headers.index(source) for source, _ in columns]
    team_index = headers.index("Team") if table in TEAM_TABLES else None
    rows = []
    for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if table == "full_scorecard_bowling":
            if is_our_team(row[headers.index("Batting_Team")]):
                continue
        elif team_index is not None and not is_our_team(row[team_index]):
            continue
        values = [row[index] for index in indexes]
        if table == "full_scorecard_bowling":
            # The workbook labels bowlers with the batting side; only the opponent-batting innings are Anshu's bowling.
            values[next(index for index, (_, target) in enumerate(columns) if target == "team")] = "Anshu Kamal 11"
        if not any(value is not None for value in values):
            continue
        if table == "season_overview" and values[0] is None:
            values[0] = f"note_{row_number}"
        values = [value.date() if isinstance(value, datetime) else value for value in values]
        rows.append(tuple(str(value) if target in {"team_overs", "opponent_overs", "overs"} and value is not None else value
                          for value, (_, target) in zip(values, columns)))
    workbook.close()
    return rows


def import_workbooks():
    db = connection()
    try:
        cursor = db.cursor()
        cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
        for _, _, table, _ in SHEETS:
            cursor.execute(f"DELETE FROM `{table}`")
        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
        for filename, sheet_name, table, columns in SHEETS:
            names = ", ".join(f"`{target}`" for _, target in columns)
            placeholders = ", ".join(["%s"] * len(columns))
            rows = read_sheet(filename, sheet_name, table, columns)
            cursor.executemany(
                f"INSERT INTO `{table}` ({names}) VALUES ({placeholders})",
                rows,
            )
            print(f"Imported {len(rows)} rows from {filename} / {sheet_name}")
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def import_player_awards():
    with PLAYER_AWARDS_FILE.open(newline="", encoding="utf-8-sig") as source:
        rows = [
            (
                row["Match_ID"],
                row["Award_Type"],
                datetime.strptime(row["Date"], "%Y-%m-%d").date(),
                row["Opponent"],
                row["Player"],
                row["Team"],
                row["Source_URL"],
            )
            for row in csv.DictReader(source)
        ]

    db = connection()
    try:
        cursor = db.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS player_awards (
              id INT AUTO_INCREMENT PRIMARY KEY,
              match_id VARCHAR(40) NOT NULL,
              award_type VARCHAR(80) NOT NULL,
              match_date DATE NOT NULL,
              opponent VARCHAR(180) NOT NULL,
              player VARCHAR(180) NOT NULL,
              team VARCHAR(180) NOT NULL,
              source_url TEXT NOT NULL,
              UNIQUE KEY player_award_type_match_idx (match_id, award_type),
              INDEX player_award_player_idx (player)
            )
        """)
        cursor.execute("SHOW COLUMNS FROM player_awards LIKE 'award_type'")
        if not cursor.fetchall():
            cursor.execute("""
                ALTER TABLE player_awards
                ADD COLUMN award_type VARCHAR(80) NOT NULL DEFAULT 'Man of the Match' AFTER match_id
            """)
        cursor.execute("SHOW INDEX FROM player_awards WHERE Key_name = 'player_award_match_idx'")
        if cursor.fetchall():
            cursor.execute("ALTER TABLE player_awards DROP INDEX player_award_match_idx")
        cursor.execute("SHOW INDEX FROM player_awards WHERE Key_name = 'player_award_type_match_idx'")
        if not cursor.fetchall():
            cursor.execute("""
                ALTER TABLE player_awards
                ADD UNIQUE KEY player_award_type_match_idx (match_id, award_type)
            """)
        cursor.execute("DELETE FROM player_awards")
        cursor.executemany("""
            INSERT INTO player_awards (
              match_id, award_type, match_date, opponent, player, team, source_url
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, rows)
        db.commit()
        print(f"Imported {len(rows)} player awards from {PLAYER_AWARDS_FILE.name}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def import_player_bowling():
    with PLAYER_BOWLING_FILE.open(newline="", encoding="utf-8-sig") as source:
        rows = [
            (
                row["Match_ID"],
                datetime.strptime(row["Date"], "%Y-%m-%d").date(),
                row["Opponent"],
                int(row["Innings"]),
                row["Player"],
                "Anshu Kamal 11",
                row["Overs"],
                int(row["Maidens"]),
                int(row["Runs_Conceded"]),
                int(row["Wickets"]),
                float(row["Economy"]) if row["Economy"] else None,
                row["Source_URL"] or None,
                row["Source_File"] or None,
            )
            for row in csv.DictReader(source)
        ]

    db = connection()
    try:
        cursor = db.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS player_match_bowling (
              id INT AUTO_INCREMENT PRIMARY KEY,
              match_id VARCHAR(40) NOT NULL,
              match_date DATE NOT NULL,
              opponent VARCHAR(180) NOT NULL,
              innings INT NOT NULL,
              player VARCHAR(180) NOT NULL,
              team VARCHAR(180) NOT NULL,
              overs VARCHAR(12) NOT NULL,
              maidens INT NOT NULL,
              runs_conceded INT NOT NULL,
              wickets INT NOT NULL,
              economy DECIMAL(8, 2),
              source_url TEXT NULL,
              source_file VARCHAR(255) NULL,
              UNIQUE KEY player_match_bowling_match_player_idx (match_id, innings, player),
              INDEX player_match_bowling_date_idx (match_date),
              INDEX player_match_bowling_player_idx (player)
            )
        """)
        cursor.execute("DELETE FROM player_match_bowling")
        cursor.executemany("""
            INSERT INTO player_match_bowling (
              match_id, match_date, opponent, innings, player, team, overs,
              maidens, runs_conceded, wickets, economy, source_url, source_file
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, rows)
        db.commit()
        print(f"Imported {len(rows)} player bowling rows from {PLAYER_BOWLING_FILE.name}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    import_workbooks()
    import_player_awards()
    import_player_bowling()
