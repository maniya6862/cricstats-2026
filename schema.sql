CREATE DATABASE IF NOT EXISTS cricket_stats
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
USE cricket_stats;

CREATE TABLE IF NOT EXISTS season_overview (
  metric VARCHAR(512) PRIMARY KEY,
  value_text TEXT
);

CREATE TABLE IF NOT EXISTS matches (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE NOT NULL,
  opponent VARCHAR(180) NOT NULL,
  outcome VARCHAR(40) NOT NULL,
  winner VARCHAR(180),
  margin VARCHAR(100),
  team_score VARCHAR(30),
  team_runs INT,
  team_wickets INT,
  team_overs VARCHAR(12),
  opponent_score VARCHAR(30),
  opponent_runs INT,
  opponent_wickets INT,
  opponent_overs VARCHAR(12),
  score_inferred TEXT,
  source_file VARCHAR(255),
  INDEX matches_date_idx (match_date)
);

CREATE TABLE IF NOT EXISTS batting_highlights (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  player VARCHAR(180),
  team VARCHAR(180),
  runs INT,
  balls INT,
  fours INT,
  sixes INT,
  strike_rate DECIMAL(8, 2),
  source_file VARCHAR(255),
  pdf_page INT,
  runs_reconstructed VARCHAR(100),
  our_team VARCHAR(10),
  INDEX batting_highlights_player_idx (player)
);

CREATE TABLE IF NOT EXISTS batting_leaders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  player VARCHAR(180),
  highlight_appearances INT,
  runs_in_highlighted_matches INT,
  highest_highlighted_score INT,
  balls_in_highlighted_matches INT,
  fours INT,
  sixes INT,
  weighted_sr DECIMAL(8, 2)
);

CREATE TABLE IF NOT EXISTS bowling_highlights (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  player VARCHAR(180),
  team VARCHAR(180),
  overs VARCHAR(12),
  maidens INT,
  wickets INT,
  runs_conceded INT,
  economy DECIMAL(8, 2),
  source_file VARCHAR(255),
  pdf_page INT,
  runs_reconstructed VARCHAR(100),
  our_team VARCHAR(10),
  INDEX bowling_highlights_player_idx (player)
);

CREATE TABLE IF NOT EXISTS bowling_leaders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  player VARCHAR(180),
  highlight_spells INT,
  wickets_in_highlighted_spells INT,
  runs_conceded_in_highlighted_spells INT,
  overs_in_highlighted_spells DECIMAL(8, 1),
  maidens INT,
  weighted_economy DECIMAL(8, 2)
);

CREATE TABLE IF NOT EXISTS full_scorecard_batting (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  innings INT,
  team VARCHAR(180),
  player VARCHAR(180),
  dismissal TEXT,
  runs INT,
  balls INT,
  minutes INT,
  fours INT,
  sixes INT,
  strike_rate DECIMAL(8, 2),
  source_file VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS full_scorecard_bowling (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  innings INT,
  batting_team VARCHAR(180),
  team VARCHAR(180),
  player VARCHAR(180),
  overs VARCHAR(12),
  maidens INT,
  runs_conceded INT,
  wickets INT,
  economy DECIMAL(8, 2),
  source_file VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS player_match_runs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  player VARCHAR(180),
  team VARCHAR(180),
  opponent VARCHAR(180),
  runs INT,
  balls INT,
  fours INT,
  sixes INT,
  scorecard_entries INT,
  match_ref VARCHAR(40),
  source_url TEXT,
  data_status VARCHAR(100),
  INDEX player_runs_player_idx (player),
  INDEX player_runs_match_idx (match_ref)
);

CREATE TABLE IF NOT EXISTS match_coverage (
  id INT AUTO_INCREMENT PRIMARY KEY,
  match_date DATE,
  match_ref VARCHAR(40),
  team VARCHAR(180),
  opponent VARCHAR(180),
  player_match_rows INT,
  source_url TEXT,
  data_status VARCHAR(100)
);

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
);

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
);

CREATE TABLE IF NOT EXISTS imported_match_pdfs (
  source_sha256 CHAR(64) PRIMARY KEY,
  source_file VARCHAR(255) NOT NULL,
  import_status VARCHAR(20) NOT NULL,
  error_message TEXT,
  imported_at TIMESTAMP NULL DEFAULT NULL
);
