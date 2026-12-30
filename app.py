import os
import time
from pathlib import Path

import mysql.connector
from flask import Flask, jsonify, send_file

from import_data import connection, import_player_awards, import_player_bowling, import_workbooks


app = Flask(__name__)
ROOT = Path(__file__).resolve().parent


def wait_for_database():
    attempts = 30
    for attempt in range(attempts):
        try:
            db = connection()
            db.close()
            return
        except mysql.connector.Error:
            if attempt == attempts - 1:
                raise
            time.sleep(2)


def seed_if_empty():
    db = connection()
    try:
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) FROM matches")
        if cursor.fetchone()[0] == 0:
            import_workbooks()
    finally:
        db.close()


def fetch_all(cursor, query, params=()):
    cursor.execute(query, params)
    return cursor.fetchall()


def player_batting_stats(cursor):
    return fetch_all(cursor, """
        SELECT player AS Player, COUNT(*) AS Innings,
               COUNT(DISTINCT match_ref) AS Matches,
               CAST(SUM(runs) AS UNSIGNED) AS Runs,
               MAX(runs) AS Highest_Score,
               CAST(SUM(balls) AS UNSIGNED) AS Balls,
               CAST(SUM(fours) AS UNSIGNED) AS Fours,
               CAST(SUM(sixes) AS UNSIGNED) AS Sixes,
               CAST(CASE WHEN SUM(balls) > 0
                 THEN ROUND(SUM(runs) * 100.0 / SUM(balls), 2)
                 ELSE 0
               END AS DOUBLE) AS Strike_Rate
        FROM (
          SELECT TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS player,
                 match_ref, runs, balls, fours, sixes
          FROM player_match_runs
          WHERE team LIKE 'Anshu%'
        ) AS player_innings
        GROUP BY player
        ORDER BY Runs DESC, Player
    """)


@app.get("/")
def dashboard():
    return send_file(ROOT / "2026-performance-dashboard.html")


@app.get("/players")
def players_page():
    return send_file(ROOT / "players.html")


@app.get("/players/<path:player>")
def player_page(player):
    return send_file(ROOT / "player.html")


@app.get("/bowlers/<path:player>")
def bowler_page(player):
    return send_file(ROOT / "bowler.html")


@app.get("/api/health")
def health():
    db = connection()
    try:
        cursor = db.cursor()
        cursor.execute("SELECT 1")
        return jsonify({"status": "ok"})
    finally:
        db.close()


@app.get("/api/players")
def players_data():
    db = connection()
    try:
        cursor = db.cursor(dictionary=True)
        players = player_batting_stats(cursor)
        return jsonify({"players": players})
    finally:
        db.close()


@app.get("/api/players/<path:player>")
def player_data(player):
    db = connection()
    try:
        cursor = db.cursor(dictionary=True)
        innings = fetch_all(cursor, """
            SELECT DATE_FORMAT(r.match_date, '%Y-%m-%d') AS `Date`,
                   r.opponent AS Opponent, r.runs AS Runs, r.balls AS Balls,
                   r.fours AS Fours, r.sixes AS Sixes, r.match_ref AS Match_ID,
                   r.data_status AS Data_Status, f.dismissal AS Dismissal,
                   f.minutes AS Minutes
            FROM player_match_runs r
            LEFT JOIN full_scorecard_batting f
              ON f.match_date = r.match_date
             AND TRIM(REGEXP_REPLACE(f.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) =
                 TRIM(REGEXP_REPLACE(r.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
             AND f.team LIKE 'Anshu%'
            WHERE r.team LIKE 'Anshu%'
              AND TRIM(REGEXP_REPLACE(r.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) = %s
            ORDER BY r.match_date DESC, r.id DESC
        """, (player,))
        if not innings:
            return jsonify({"error": "No batting stats found for that player."}), 404

        runs = sum(row["Runs"] or 0 for row in innings)
        balls = sum(row["Balls"] or 0 for row in innings)
        for row in innings:
            row["Strike_Rate"] = round(row["Runs"] * 100 / row["Balls"], 2) if row["Balls"] else 0
        player_name = player
        return jsonify({
            "player": player_name,
            "stats": {
                "Innings": len(innings),
                "Matches": len({row["Match_ID"] for row in innings}),
                "Runs": runs,
                "Highest_Score": max(row["Runs"] or 0 for row in innings),
                "Balls": balls,
                "Fours": sum(row["Fours"] or 0 for row in innings),
                "Sixes": sum(row["Sixes"] or 0 for row in innings),
                "Strike_Rate": round(runs * 100 / balls, 2) if balls else 0,
            },
            "innings": attach_player_awards(
                cursor, player, innings, ("Best Batter", "Man of the Match")
            ),
        })
    finally:
        db.close()


def attach_player_awards(cursor, player, performances, award_types):
    placeholders = ", ".join(["%s"] * len(award_types))
    award_rows = fetch_all(cursor, f"""
        SELECT match_id AS Match_ID, award_type AS Award_Type
        FROM player_awards
        WHERE team LIKE 'Anshu%'
          AND LOWER(TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))) =
              LOWER(TRIM(REGEXP_REPLACE(%s, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')))
          AND award_type IN ({placeholders})
    """, (player, *award_types))
    awards_by_match = {}
    for row in award_rows:
        awards_by_match.setdefault(row["Match_ID"], set()).add(row["Award_Type"])
    awarded_matches = set()
    for performance in performances:
        match_id = performance["Match_ID"]
        if match_id not in awarded_matches:
            performance["Awards"] = [
                award_type
                for award_type in award_types
                if award_type in awards_by_match.get(match_id, set())
            ]
            if performance["Awards"]:
                awarded_matches.add(match_id)
        else:
            performance["Awards"] = []
    return performances


@app.get("/api/bowlers/<path:player>")
def bowler_data(player):
    db = connection()
    try:
        cursor = db.cursor(dictionary=True)
        performances = fetch_all(cursor, """
            SELECT match_id AS Match_ID, DATE_FORMAT(match_date, '%Y-%m-%d') AS `Date`,
                   opponent AS Opponent, innings AS Innings, overs AS Overs,
                   maidens AS Maidens, runs_conceded AS Runs_Conceded,
                   wickets AS Wickets, CAST(economy AS DOUBLE) AS Economy,
                   source_url AS Source_URL, source_file AS Source_File
            FROM player_match_bowling
            WHERE TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) = %s
            ORDER BY match_date DESC, id DESC
        """, (player,))
        if not performances:
            return jsonify({"error": "No bowling stats found for that player."}), 404

        return jsonify({
            "player": player,
            "stats": {
                "Matches": len({row["Match_ID"] for row in performances}),
                "Innings": len(performances),
                "Wickets": sum(row["Wickets"] or 0 for row in performances),
                "Runs_Conceded": sum(row["Runs_Conceded"] or 0 for row in performances),
            },
            "performances": attach_player_awards(
                cursor, player, performances, ("Best Bowler", "Man of the Match")
            ),
        })
    finally:
        db.close()


def attach_batting_averages(cursor, contributions, outcome):
    scorecard_rows = fetch_all(cursor, """
        SELECT TRIM(REGEXP_REPLACE(f.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
               COUNT(*) AS Innings,
               CAST(SUM(f.runs) AS UNSIGNED) AS Runs,
               SUM(f.dismissal IS NULL OR TRIM(f.dismissal) = '') AS Missing_Dismissals,
               SUM(
                 LOWER(TRIM(f.dismissal)) NOT IN
                   ('not out', 'not-out', 'notout', 'retired hurt', 'retired not out')
               ) AS Dismissals
        FROM full_scorecard_batting f
        JOIN (
            SELECT match_date
            FROM matches
            GROUP BY match_date
            HAVING COUNT(*) = 1
        ) unique_match_dates ON unique_match_dates.match_date = f.match_date
        JOIN matches m ON m.match_date = f.match_date
        WHERE f.team LIKE 'Anshu%' AND m.outcome = %s
        GROUP BY TRIM(REGEXP_REPLACE(f.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
    """, (outcome,))
    scorecards_by_player = {
        row["Player"].casefold(): row for row in scorecard_rows
    }

    for contribution in contributions:
        scorecard = scorecards_by_player.get(contribution["Player"].casefold())
        average = None
        if (
            scorecard
            and scorecard["Innings"] == contribution["Innings"]
            and scorecard["Runs"] == contribution["Runs"]
            and not scorecard["Missing_Dismissals"]
            and scorecard["Dismissals"]
        ):
            average = round(scorecard["Runs"] / scorecard["Dismissals"], 2)
        contribution["Batting_Average"] = average
    return contributions


@app.get("/api/dashboard")
def dashboard_data():
    db = connection()
    try:
        cursor = db.cursor(dictionary=True)
        matches = fetch_all(cursor, """
            SELECT DATE_FORMAT(match_date, '%Y-%m-%d') AS `Date`, opponent AS Opponent, outcome AS Outcome,
                   winner AS Winner, margin AS Margin, team_score AS Team_Score,
                   team_runs AS Team_Runs, team_wickets AS Team_Wickets,
                   team_overs AS Team_Overs, opponent_score AS Opponent_Score,
                   opponent_runs AS Opponent_Runs, opponent_wickets AS Opponent_Wickets,
                   opponent_overs AS Opponent_Overs, score_inferred AS Score_Inferred,
                   source_file AS Source_File
            FROM matches ORDER BY match_date, id
        """)
        best_batsmen = player_batting_stats(cursor)[:8]
        best_bowlers = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(wickets) AS UNSIGNED) AS Wickets,
                   COUNT(DISTINCT match_id) AS Matches
            FROM player_match_bowling
            GROUP BY TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Wickets DESC, Player
            LIMIT 8
        """)
        award_counts = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(award_type = 'Man of the Match') AS UNSIGNED) AS MOM_Awards,
                   CAST(SUM(award_type = 'Best Batter') AS UNSIGNED) AS Best_Batter_Awards,
                   CAST(SUM(award_type = 'Best Bowler') AS UNSIGNED) AS Best_Bowler_Awards
            FROM player_awards
            WHERE team LIKE 'Anshu%'
            GROUP BY TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
        """)
        best_batter_award_counts = sorted(
            (
                {"Player": row["Player"], "Awards": row["Best_Batter_Awards"]}
                for row in award_counts
                if row["Best_Batter_Awards"] > 0
            ),
            key=lambda row: (-row["Awards"], row["Player"].casefold()),
        )
        best_bowler_award_counts = sorted(
            (
                {"Player": row["Player"], "Awards": row["Best_Bowler_Awards"]}
                for row in award_counts
                if row["Best_Bowler_Awards"] > 0
            ),
            key=lambda row: (-row["Awards"], row["Player"].casefold()),
        )
        mom_discipline_counts = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(mom.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(
                     batter_award.match_id IS NOT NULL
                     AND bowler_award.match_id IS NULL
                   ) AS UNSIGNED) AS Batting_MOM_Awards,
                   CAST(SUM(
                     bowler_award.match_id IS NOT NULL
                     AND batter_award.match_id IS NULL
                   ) AS UNSIGNED) AS Bowling_MOM_Awards
            FROM player_awards mom
            LEFT JOIN player_awards batter_award
              ON batter_award.match_id = mom.match_id
             AND batter_award.award_type = 'Best Batter'
             AND LOWER(TRIM(REGEXP_REPLACE(batter_award.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))) =
                 LOWER(TRIM(REGEXP_REPLACE(mom.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')))
            LEFT JOIN player_awards bowler_award
              ON bowler_award.match_id = mom.match_id
             AND bowler_award.award_type = 'Best Bowler'
             AND LOWER(TRIM(REGEXP_REPLACE(bowler_award.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))) =
                 LOWER(TRIM(REGEXP_REPLACE(mom.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')))
            WHERE mom.team LIKE 'Anshu%' AND mom.award_type = 'Man of the Match'
            GROUP BY TRIM(REGEXP_REPLACE(mom.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
        """)
        award_counts_by_player = {
            row["Player"].casefold(): {
                "MOM_Awards": row["MOM_Awards"],
                "Best_Batter_Awards": row["Best_Batter_Awards"],
                "Best_Bowler_Awards": row["Best_Bowler_Awards"],
            }
            for row in award_counts
        }
        mom_discipline_counts_by_player = {
            row["Player"].casefold(): {
                "Batting_MOM_Awards": row["Batting_MOM_Awards"],
                "Bowling_MOM_Awards": row["Bowling_MOM_Awards"],
            }
            for row in mom_discipline_counts
        }
        no_awards = {
            "MOM_Awards": 0,
            "Best_Batter_Awards": 0,
            "Best_Bowler_Awards": 0,
        }
        no_mom_discipline_awards = {
            "Batting_MOM_Awards": 0,
            "Bowling_MOM_Awards": 0,
        }
        for player_row in (*best_batsmen, *best_bowlers):
            player_row.update(award_counts_by_player.get(player_row["Player"].casefold(), no_awards))
            player_row.update(
                mom_discipline_counts_by_player.get(
                    player_row["Player"].casefold(), no_mom_discipline_awards
                )
            )
        player_awards = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   COUNT(*) AS Awards
            FROM player_awards
            WHERE team LIKE 'Anshu%' AND award_type = 'Man of the Match'
            GROUP BY TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Awards DESC, Player
        """)
        best_batter_awards = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   DATE_FORMAT(match_date, '%Y-%m-%d') AS `Date`,
                   opponent AS Opponent,
                   source_url AS Source_URL
            FROM player_awards
            WHERE team LIKE 'Anshu%' AND award_type = 'Best Batter'
            ORDER BY match_date DESC, Player
        """)
        winning_batting = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(p.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(p.runs) AS UNSIGNED) AS Runs,
                   COUNT(DISTINCT p.match_ref) AS Matches,
                   COUNT(*) AS Innings
            FROM player_match_runs p
            JOIN matches m
              ON m.match_date = p.match_date
             AND LOWER(TRIM(m.opponent)) = LOWER(TRIM(p.opponent))
            WHERE p.team LIKE 'Anshu%' AND m.outcome = 'Win'
            GROUP BY TRIM(REGEXP_REPLACE(p.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Runs DESC, Player
        """)
        losing_batting = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(p.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(p.runs) AS UNSIGNED) AS Runs,
                   COUNT(DISTINCT p.match_ref) AS Matches,
                   COUNT(*) AS Innings
            FROM player_match_runs p
            JOIN matches m
              ON m.match_date = p.match_date
             AND LOWER(TRIM(m.opponent)) = LOWER(TRIM(p.opponent))
            WHERE p.team LIKE 'Anshu%' AND m.outcome = 'Loss'
            GROUP BY TRIM(REGEXP_REPLACE(p.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Runs DESC, Player
        """)
        winning_batting = attach_batting_averages(cursor, winning_batting, "Win")
        losing_batting = attach_batting_averages(cursor, losing_batting, "Loss")
        winning_bowling = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(b.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(b.wickets) AS UNSIGNED) AS Wickets,
                   COUNT(DISTINCT b.match_id) AS Matches
            FROM player_match_bowling b
            JOIN matches m
              ON m.match_date = b.match_date
             AND LOWER(TRIM(m.opponent)) = LOWER(TRIM(b.opponent))
            WHERE m.outcome = 'Win'
            GROUP BY TRIM(REGEXP_REPLACE(b.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Wickets DESC, Player
        """)
        losing_bowling = fetch_all(cursor, """
            SELECT TRIM(REGEXP_REPLACE(b.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', '')) AS Player,
                   CAST(SUM(b.wickets) AS UNSIGNED) AS Wickets,
                   COUNT(DISTINCT b.match_id) AS Matches
            FROM player_match_bowling b
            JOIN matches m
              ON m.match_date = b.match_date
             AND LOWER(TRIM(m.opponent)) = LOWER(TRIM(b.opponent))
            WHERE m.outcome = 'Loss'
            GROUP BY TRIM(REGEXP_REPLACE(b.player, '[[:space:]]*[(][^)]*[)][[:space:]]*$', ''))
            ORDER BY Wickets DESC, Player
        """)
        match = fetch_all(cursor, """
            SELECT DATE_FORMAT(m.match_date, '%Y-%m-%d') AS `Date`, m.opponent AS Opponent,
                   m.opponent_score AS Opponent_Score, m.team_score AS Team_Score,
                   CASE
                     WHEN m.margin LIKE 'Abandoned%' THEN CONCAT('Abandoned after ', m.team_overs, ' overs (rain)')
                     ELSE m.outcome
                   END AS Result
            FROM matches m
            WHERE EXISTS (
              SELECT 1 FROM full_scorecard_batting b
              WHERE b.match_date = m.match_date AND b.team LIKE 'Anshu%'
            )
            ORDER BY m.match_date DESC, m.id DESC
            LIMIT 1
        """)
        scorecard_date = match[0]["Date"] if match else None
        batting_rows = fetch_all(cursor, """
            SELECT team AS Team, player AS Player, dismissal AS Dismissal,
                   runs AS Runs, balls AS Balls, fours AS Fours, sixes AS Sixes,
                   CAST(strike_rate AS DOUBLE) AS Strike_Rate
            FROM full_scorecard_batting
            WHERE match_date = %s AND team LIKE 'Anshu%'
            ORDER BY innings, id
        """, (scorecard_date,)) if scorecard_date else []
        bowling_rows = fetch_all(cursor, """
            SELECT team AS Team, player AS Player, overs AS Overs,
                   maidens AS Maidens, runs_conceded AS Runs_Conceded,
                   wickets AS Wickets, CAST(economy AS DOUBLE) AS Economy
            FROM full_scorecard_bowling
            WHERE match_date = %s AND team LIKE 'Anshu%'
            ORDER BY innings, id
        """, (scorecard_date,)) if scorecard_date else []
        scorecard = None
        if match:
            scorecard = {**match[0], "batting": batting_rows, "bowling": bowling_rows}
        return jsonify({
            "matches": matches,
            "bestBatsmen": best_batsmen,
            "bestBowlers": best_bowlers,
            "playerAwards": player_awards,
            "bestBatterAwardCounts": best_batter_award_counts,
            "bestBowlerAwardCounts": best_bowler_award_counts,
            "bestBatterAwards": best_batter_awards,
            "winningContributions": {
                "batting": winning_batting,
                "bowling": winning_bowling,
            },
            "losingContributions": {
                "batting": losing_batting,
                "bowling": losing_bowling,
            },
            "fullScorecard": scorecard,
        })
    finally:
        db.close()


if __name__ == "__main__":
    wait_for_database()
    seed_if_empty()
    import_player_awards()
    import_player_bowling()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
