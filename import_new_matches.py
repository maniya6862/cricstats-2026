import argparse
import hashlib
import logging
import os
import time
from pathlib import Path

from import_data import connection
from pdf_import import _key, is_our_team, parse_match_pdf


ROOT = Path(__file__).resolve().parent
INBOX = ROOT / "newMatch"
POLL_SECONDS = 15
LOGGER = logging.getLogger("match-pdf-import")


def ensure_import_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS imported_match_pdfs (
          source_sha256 CHAR(64) PRIMARY KEY,
          source_file VARCHAR(255) NOT NULL,
          import_status VARCHAR(20) NOT NULL,
          error_message TEXT,
          imported_at TIMESTAMP NULL DEFAULT NULL
        )
    """)


def _file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_existing_match(cursor, match):
    cursor.execute(
        """
        SELECT id, team_score, opponent_score, margin
        FROM matches
        WHERE match_date = %s
          AND REGEXP_REPLACE(LOWER(TRIM(opponent)), '[^a-z0-9]', '') = %s
        ORDER BY id
        """,
        (match["date"], _key(match["opponent"])),
    )
    candidates = cursor.fetchall()
    team_score = match["team_score"]
    opponent_score = match["opponent_score"]
    for candidate in candidates:
        stored_team_score = candidate[1] or ""
        stored_opponent_score = candidate[2] or ""
        stored_margin = candidate[3] or ""
        if team_score and opponent_score:
            if (
                stored_team_score == f'{team_score["runs"]}/{team_score["wickets"]}'
                and stored_opponent_score == f'{opponent_score["runs"]}/{opponent_score["wickets"]}'
            ):
                return candidate[0]
        elif stored_margin == (match["margin"] or ""):
            return candidate[0]
    return None


def _match_ref(match):
    return hashlib.sha256(
        f'{match["date"]}|{_key(match["opponent"])}'.encode("utf-8")
    ).hexdigest()[:40]


def _insert_match(cursor, match, source_name):
    match_id = _find_existing_match(cursor, match)
    if match_id:
        return match_id, False

    team_score = match["team_score"]
    opponent_score = match["opponent_score"]
    cursor.execute(
        """
        INSERT INTO matches (
          match_date, opponent, outcome, winner, margin, team_score, team_runs,
          team_wickets, team_overs, opponent_score, opponent_runs, opponent_wickets,
          opponent_overs, score_inferred, source_file
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s)
        """,
        (
            match["date"],
            match["opponent"],
            match["outcome"],
            match["winner"],
            match["margin"],
            f'{team_score["runs"]}/{team_score["wickets"]}' if team_score else None,
            team_score["runs"] if team_score else None,
            team_score["wickets"] if team_score else None,
            team_score["overs"] if team_score else None,
            f'{opponent_score["runs"]}/{opponent_score["wickets"]}' if opponent_score else None,
            opponent_score["runs"] if opponent_score else None,
            opponent_score["wickets"] if opponent_score else None,
            opponent_score["overs"] if opponent_score else None,
            source_name,
        ),
    )
    return cursor.lastrowid, True


def _insert_highlights(cursor, match, source_name):
    for row in match["batting_highlights"]:
        if not is_our_team(row["team"]):
            continue
        cursor.execute(
            """
            INSERT INTO batting_highlights (
              match_date, player, team, runs, balls, fours, sixes, strike_rate,
              source_file, pdf_page, runs_reconstructed, our_team
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                match["date"], row["player"], row["team"], row["runs"], row["balls"],
                row["fours"], row["sixes"], row["strike_rate"], source_name,
                row["pdf_page"], row["runs_reconstructed"],
                "Yes" if _key(row["team"]) == _key(match["team"]) else "No",
            ),
        )
    for row in match["bowling_highlights"]:
        if not is_our_team(row["team"]):
            continue
        cursor.execute(
            """
            INSERT INTO bowling_highlights (
              match_date, player, team, overs, maidens, wickets, runs_conceded,
              economy, source_file, pdf_page, runs_reconstructed, our_team
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                match["date"], row["player"], row["team"], row["overs"],
                row["maidens"], row["wickets"], row["runs_conceded"],
                row["economy"], source_name, row["pdf_page"], row["runs_reconstructed"],
                "Yes",
            ),
        )
        _update_bowling_leader(cursor, row)


def _update_bowling_leader(cursor, row):
    overs = float(row["overs"])
    cursor.execute(
        """
        SELECT id, highlight_spells, wickets_in_highlighted_spells,
               runs_conceded_in_highlighted_spells, overs_in_highlighted_spells,
               maidens, weighted_economy
        FROM bowling_leaders
        WHERE LOWER(TRIM(player)) = LOWER(TRIM(%s))
        ORDER BY id
        LIMIT 1
        FOR UPDATE
        """,
        (row["player"],),
    )
    existing = cursor.fetchone()
    if existing is None:
        cursor.execute(
            """
            INSERT INTO bowling_leaders (
              player, highlight_spells, wickets_in_highlighted_spells,
              runs_conceded_in_highlighted_spells, overs_in_highlighted_spells,
              maidens, weighted_economy
            ) VALUES (%s, 1, %s, %s, %s, %s, %s)
            """,
            (
                row["player"], row["wickets"], row["runs_conceded"],
                overs, row["maidens"], row["economy"],
            ),
        )
        return

    total_overs = float(existing[4] or 0) + overs
    weighted_economy = (
        float(existing[6] or 0) * float(existing[4] or 0)
        + row["economy"] * overs
    ) / total_overs if total_overs else 0
    cursor.execute(
        """
        UPDATE bowling_leaders
        SET highlight_spells = %s,
            wickets_in_highlighted_spells = %s,
            runs_conceded_in_highlighted_spells = %s,
            overs_in_highlighted_spells = %s,
            maidens = %s,
            weighted_economy = %s
        WHERE id = %s
        """,
        (
            existing[1] + 1,
            existing[2] + row["wickets"],
            existing[3] + row["runs_conceded"],
            total_overs,
            existing[5] + row["maidens"],
            weighted_economy,
            existing[0],
        ),
    )


def _insert_full_scorecard(cursor, match, source_name):
    cursor.execute(
        "SELECT COUNT(*) FROM full_scorecard_batting WHERE match_date = %s",
        (match["date"],),
    )
    if cursor.fetchone()[0]:
        LOGGER.info("Detailed scorecard already exists for %s; keeping existing rows.", match["date"])
        return 0

    player_rows = 0
    for row in match["full_batting"]:
        if not is_our_team(row["team"]):
            continue
        cursor.execute(
            """
            INSERT INTO full_scorecard_batting (
              match_date, innings, team, player, dismissal, runs, balls,
              minutes, fours, sixes, strike_rate, source_file
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                match["date"], row["innings"], row["team"], row["player"],
                row["dismissal"], row["runs"], row["balls"], row["minutes"],
                row["fours"], row["sixes"], row["strike_rate"], source_name,
            ),
        )
        cursor.execute(
            """
            SELECT COUNT(*) FROM player_match_runs
            WHERE match_date = %s
              AND REGEXP_REPLACE(LOWER(TRIM(opponent)), '[^a-z0-9]', '') = %s
              AND REGEXP_REPLACE(LOWER(TRIM(player)), '[^a-z0-9]', '') =
                  REGEXP_REPLACE(LOWER(TRIM(%s)), '[^a-z0-9]', '')
            """,
            (match["date"], _key(match["opponent"]), row["player"]),
        )
        if cursor.fetchone()[0]:
            continue
        cursor.execute(
            """
            INSERT INTO player_match_runs (
              match_date, player, team, opponent, runs, balls, fours, sixes,
              scorecard_entries, match_ref, source_url, data_status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s, 'Full PDF scorecard')
            """,
            (
                match["date"], row["player"], row["team"], match["opponent"],
                row["runs"], row["balls"], row["fours"], row["sixes"],
                _match_ref(match), source_name,
            ),
        )
        player_rows += 1

    for row in match["full_bowling"]:
        if not is_our_team(row["team"]):
            continue
        cursor.execute(
            """
            INSERT INTO full_scorecard_bowling (
              match_date, innings, batting_team, team, player, overs, maidens,
              runs_conceded, wickets, economy, source_file
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                match["date"], row["innings"], row["batting_team"], row["team"],
                row["player"], row["overs"], row["maidens"], row["runs_conceded"],
                row["wickets"], row["economy"], source_name,
            ),
        )
    return player_rows


def process_file(path, retry_failed=False, dry_run=False):
    file_hash = _file_hash(path)
    if dry_run:
        parsed = parse_match_pdf(path)
        LOGGER.info(
            "%s: %s vs %s on %s; %d batting highlights, %d bowling highlights, "
            "%d full batting rows and %d full bowling rows.",
            path.name, parsed["team"], parsed["opponent"], parsed["date"],
            len(parsed["batting_highlights"]), len(parsed["bowling_highlights"]),
            len(parsed["full_batting"]), len(parsed["full_bowling"]),
        )
        return "dry-run"

    db = connection()
    try:
        cursor = db.cursor()
        ensure_import_table(cursor)
        cursor.execute(
            "SELECT import_status FROM imported_match_pdfs WHERE source_sha256 = %s",
            (file_hash,),
        )
        status = cursor.fetchone()
        if status and status[0] == "imported":
            return "already imported"
        if status and status[0] == "failed" and not retry_failed:
            return "previously failed; use --retry-failed after reviewing the PDF"

        parsed = parse_match_pdf(path)
        LOGGER.info(
            "%s: %s vs %s on %s; %d batting highlights, %d bowling highlights, "
            "%d full batting rows and %d full bowling rows.",
            path.name, parsed["team"], parsed["opponent"], parsed["date"],
            len(parsed["batting_highlights"]), len(parsed["bowling_highlights"]),
            len(parsed["full_batting"]), len(parsed["full_bowling"]),
        )
        match_id, new_match = _insert_match(cursor, parsed, path.name)
        if new_match:
            _insert_highlights(cursor, parsed, path.name)
        player_rows = 0
        if parsed["full_batting"] or parsed["full_bowling"]:
            player_rows = _insert_full_scorecard(cursor, parsed, path.name)
        if new_match or player_rows:
            cursor.execute(
                """
                INSERT INTO match_coverage (
                  match_date, match_ref, team, opponent, player_match_rows,
                  source_url, data_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    parsed["date"], _match_ref(parsed), parsed["team"], parsed["opponent"],
                    player_rows, path.name,
                    "Full PDF scorecard" if parsed["full_batting"] else "Summary PDF; selected highlights only",
                ),
            )
        cursor.execute(
            """
            INSERT INTO imported_match_pdfs (
              source_sha256, source_file, import_status, error_message, imported_at
            ) VALUES (%s, %s, 'imported', NULL, CURRENT_TIMESTAMP)
            ON DUPLICATE KEY UPDATE source_file = VALUES(source_file),
              import_status = 'imported', error_message = NULL,
              imported_at = CURRENT_TIMESTAMP
            """,
            (file_hash, path.name),
        )
        db.commit()
        LOGGER.info("%s imported successfully (match row %s).", path.name, match_id)
        return "imported"
    except Exception as error:
        db.rollback()
        error_text = str(error)[:4000]
        cursor = db.cursor()
        ensure_import_table(cursor)
        cursor.execute(
            """
            INSERT INTO imported_match_pdfs (
              source_sha256, source_file, import_status, error_message, imported_at
            ) VALUES (%s, %s, 'failed', %s, NULL)
            ON DUPLICATE KEY UPDATE source_file = VALUES(source_file),
              import_status = 'failed', error_message = VALUES(error_message),
              imported_at = NULL
            """,
            (file_hash, path.name, error_text),
        )
        db.commit()
        raise
    finally:
        db.close()


def scan(retry_failed=False, dry_run=False):
    INBOX.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(path for path in INBOX.iterdir() if path.is_file() and path.suffix.lower() == ".pdf")
    for path in pdfs:
        try:
            status = process_file(path, retry_failed=retry_failed, dry_run=dry_run)
            if status not in {
                "imported",
                "dry-run",
                "already imported",
                "previously failed; use --retry-failed after reviewing the PDF",
            }:
                LOGGER.warning("%s: %s", path.name, status)
        except Exception:
            LOGGER.exception("Could not import %s.", path.name)


def main():
    parser = argparse.ArgumentParser(description="Import CricHeroes PDF scorecards from newMatch/.")
    parser.add_argument("--watch", action="store_true", help="Rescan the inbox every 15 seconds.")
    parser.add_argument("--retry-failed", action="store_true", help="Retry PDFs previously marked as failed.")
    parser.add_argument("--dry-run", action="store_true", help="Parse PDFs and report rows without writing to MySQL.")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if args.watch:
        LOGGER.info("Watching %s for PDFs (poll interval: %d seconds).", INBOX, POLL_SECONDS)
        while True:
            scan(retry_failed=args.retry_failed, dry_run=args.dry_run)
            time.sleep(POLL_SECONDS)
    else:
        scan(retry_failed=args.retry_failed, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
