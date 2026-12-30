FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py import_data.py import_new_matches.py pdf_import.py schema.sql 2026-performance-dashboard.html \
  players.html player.html bowler.html player_awards.csv player_bowling_by_match.csv \
  2026_player_performance_summary.xlsx 2026_player_runs_by_match.xlsx ./

EXPOSE 8000
CMD ["python", "app.py"]
