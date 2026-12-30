# Cricket Performance Dashboard

The dashboard reads its season data from MySQL. Docker Compose starts a MySQL 8.4 database and the Flask app; on the first startup, the app imports the workbook data if the `matches` table is empty.

## Start the app

From this directory, run:

```sh
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). MySQL is published on an available host port and listens on `3306` inside Docker; use `docker compose port db 3306` to find the host port. The database is persisted in the `mysql_data` Docker volume.

The Compose file includes local-development database passwords. Override them with `MYSQL_PASSWORD` and `MYSQL_ROOT_PASSWORD` in your shell or a local `.env` file before using this setup beyond local development.

## Import or refresh workbook data

The initial import loads all data tabs from `2026_player_performance_summary.xlsx` and the player runs and match coverage tabs from `2026_player_runs_by_match.xlsx`. The app also imports `player_awards.csv` and `player_bowling_by_match.csv`. The bowling CSV contains player-by-player figures for Anshu 11 from linked CricHeroes scorecards, plus the local `Summary.pdf` scorecard, with source URLs where available. The workbooks and CSVs are mounted into the app container, so after updating any of them, run:

```sh
docker compose exec app python import_data.py
```

The workbook importer replaces the imported tables in a transaction; award and bowling rows are synchronized from their CSVs. It does not drop the database or its schema. Award rows are keyed by match and award type, allowing a match to have both a Man of the Match and a Best Batter award. Man of the Match counts use the first player shown in each CricHeroes Heroes tab as requested; CricHeroes does not explicitly label that entry “Man of the Match.”

To refresh bowling data directly from the CricHeroes match IDs in `2026_player_runs_by_match.csv`, run this on the host. It refreshes every public match by default, or accepts one or more `--match-id` values:

```sh
python3 refresh_bowling_stats.py
python3 refresh_bowling_stats.py --match-id 22319446
python3 refresh_best_bowler_awards.py
docker compose exec app python -c "from import_data import import_player_bowling; import_player_bowling()"
docker compose exec app python -c "from import_data import import_player_awards; import_player_awards()"
```

The “Best Bowler” ranking sums each bowler’s scorecard wickets across all available matches. The awards refresh reads the third CricHeroes Heroes card’s bowling winner, retaining only Anshu 11 recipients. The ranking tables show each player’s official Man of the Match, Best Batter, and Best Bowler award counts. Select a bowler to see their match-by-match figures; the separate “Wickets in wins” panel is limited to wins.

## Import future match PDFs

Drop a CricHeroes match PDF into the `newMatch/` folder. The `pdf-importer` service checks the folder every 15 seconds, imports each new PDF once, and leaves the original files in place. Start or rebuild the services after pulling this change with `docker compose up --build -d`. Check importer progress with:

```sh
docker compose logs -f pdf-importer
```

To check a PDF before inserting it, run:

```sh
docker compose exec app python import_new_matches.py --dry-run
```

If a PDF is reported as failed, review the error and file, then retry with:

```sh
docker compose exec app python import_new_matches.py --retry-failed
```

The importer reads match date, teams, result, score, and Anshu 11's batting/bowling highlights in CricHeroes summary PDFs. When the PDF includes a full scorecard, it imports only Anshu 11's detailed batting and bowling rows. Summary-only reports do not contain every player's innings, so their reconstructed highlight figures are not added to the full player-runs leaderboard. Imported file hashes prevent duplicate imports.

## Data notes

The Best Batter ranking orders Anshu 11 players by total runs and shows innings, matches, highest score, and strike rate. The Best Bowler ranking orders players by wickets; selecting a bowler opens their match-by-match figures. Both rankings include official Man of the Match, Best Batter, and Best Bowler award counts. The separate “Wickets in wins” panel shows only figures from recorded wins. Imported PDFs add future match results and highlights; full scorecard PDFs also add detailed batting and bowling rows. Summary-only PDF highlights are not complete player totals. Fielding figures are not available in the source files.
