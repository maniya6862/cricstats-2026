import re
import unicodedata
from datetime import datetime
from pathlib import Path

from PyPDF2 import PdfReader


OUR_TEAM_PREFIX = "anshu"


def _normalized_text(path):
    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        pages.append(
            unicodedata.normalize("NFKC", page.extract_text() or "")
            .replace("\u00a0", " ")
            .replace("\u200b", "")
        )
        pages[-1] = re.sub(r"\d{1,2}/\d{1,2}/\d{2},[^\n]*?\bof\s+\d+\s*", "", pages[-1])
    return pages


def _key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def is_our_team(value):
    return _key(value).startswith(OUR_TEAM_PREFIX)


def _date(text):
    patterns = (
        (r"\b(\d{4}-\d{2}-\d{2})\b", "%Y-%m-%d"),
        (r"\b(\d{1,2}-[A-Za-z]{3}-\d{2,4})\b", None),
        (r"\b(\d{1,2}/\d{1,2}/\d{4})\b", None),
    )
    for pattern, date_format in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        value = match.group(1)
        formats = (date_format,) if date_format else ("%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y")
        for candidate in formats:
            try:
                return datetime.strptime(value, candidate).date()
            except ValueError:
                pass
    raise ValueError("Could not find a supported match date in the PDF text.")


def _teams(first_page):
    lines = [line.strip() for line in first_page.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if re.match(r"^Match\s*.+\bvs\b", line, re.IGNORECASE):
            left, right = re.split(r"\bvs\b", re.sub(r"^Match\s*", "", line, flags=re.IGNORECASE), maxsplit=1, flags=re.IGNORECASE)
            right = right.strip()
            if not right and index + 1 < len(lines):
                right = lines[index + 1]
            result = [left.strip(), right.strip()]
            if all(result):
                return result

    found = []
    for index, line in enumerate(lines[:-1]):
        if re.fullmatch(r"\(\d+(?:\.\d+)?\s*Ov\.?\)", lines[index + 1], re.IGNORECASE):
            if line not in found:
                found.append(line)
    if len(found) >= 2:
        return found[:2]

    raise ValueError("Could not identify both teams in the PDF match header.")


def _overs(value):
    return str(value)


def _scores(text):
    found = {}
    patterns = (
        r"(?mi)^Total\s+(.+?)\s+(\d+)/(\d+)\s*\(([\d.]+)\s*Ov\.?\)",
        r"(?mi)^(?:Innings Break:|End of Day:)\s*(.+?)\s*[-–]\s*(\d+)/(\d+)\s+in\s+([\d.]+)\s+overs?",
        r"(?mi)^(.+?)\s+(\d+)/(\d+)\s*\(([\d.]+)\s*Ov\.?\)\s*\(\d+(?:st|nd|rd|th)\s+Innings\)",
        r"(?mi)^(.+?)\s+(\d+)/(\d+)\s*\(([\d.]+)\s*Ov\.?\)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            team, runs, wickets, overs = match.groups()
            team = team.strip()
            found[_key(team)] = {
                "team": team,
                "runs": int(runs),
                "wickets": int(wickets),
                "overs": _overs(overs),
            }
    return found


def _result(text, our_team):
    won = re.search(r"(?im)^\s*(.+?)\s+won by\s+(.+?)\s*$", text)
    if won:
        winner, margin = won.groups()
        return ("Win" if _key(winner) == _key(our_team) else "Loss", winner.strip(), margin.strip())

    for pattern in (
        r"(?im)^\s*Result\s+(.+?)\s*$",
        r"(?im)^\s*(?:Match\s+)?(Abandoned(?:\s*\([^)]*\))?|No result|Match tied|Tied)\s*$",
    ):
        match = re.search(pattern, text)
        if not match:
            continue
        result = match.group(1).strip()
        normalized = result.lower()
        if "abandon" in normalized or "no result" in normalized:
            return "No result / incomplete", None, result
        if "tie" in normalized:
            return "Tie", None, result

    raise ValueError("Could not determine the match result from the PDF.")


def _highlight_rows(text, section_pattern, kind, teams):
    section = re.search(section_pattern, text, re.IGNORECASE | re.DOTALL)
    if not section:
        return []
    body = section.group(1)
    lines = body.splitlines()
    rows = []
    index = 0
    while index < len(lines):
        player_line = re.fullmatch(r"\s*(.+?)\s*\(([^()]+)\)\s*([\d.\s]*)", lines[index])
        if not player_line:
            index += 1
            continue
        player, team, inline_numbers = (part.strip() for part in player_line.groups())
        if _key(team) not in {_key(candidate) for candidate in teams}:
            index += 1
            continue
        numbers = re.findall(r"\d+(?:\.\d+)?", inline_numbers)
        index += 1
        while index < len(lines) and re.fullmatch(r"[\d.\s]+", lines[index]):
            numbers.extend(re.findall(r"\d+(?:\.\d+)?", lines[index]))
            index += 1
        if kind == "batting":
            if len(numbers) == 5:
                runs, balls, fours, sixes, strike_rate = numbers
                reconstructed = None
            elif len(numbers) == 4:
                balls, fours, sixes, strike_rate = numbers
                runs = str(round(float(balls) * float(strike_rate) / 100))
                reconstructed = "Yes (Balls x SR)"
            else:
                continue
            rows.append({
                "player": player,
                "team": team,
                "runs": int(float(runs)),
                "balls": int(float(balls)),
                "fours": int(float(fours)),
                "sixes": int(float(sixes)),
                "strike_rate": float(strike_rate),
                "runs_reconstructed": reconstructed,
            })
        else:
            if len(numbers) == 5:
                overs, maidens, runs, wickets, economy = numbers
                reconstructed = None
            elif len(numbers) == 4:
                overs, maidens, wickets, economy = numbers
                legal_balls = _legal_balls(overs)
                runs = str(round(float(economy) * legal_balls / 6))
                reconstructed = "Yes (Economy x legal balls)"
            else:
                continue
            rows.append({
                "player": player,
                "team": team,
                "overs": _overs(overs),
                "maidens": int(float(maidens)),
                "runs_conceded": int(float(runs)),
                "wickets": int(float(wickets)),
                "economy": float(economy),
                "runs_reconstructed": reconstructed,
            })
    return rows


def _legal_balls(overs):
    value = str(overs)
    whole, separator, remainder = value.partition(".")
    balls = int(whole) * 6
    if separator:
        partial = int(remainder or "0")
        if partial > 5:
            raise ValueError(f"Invalid cricket overs value: {overs}")
        balls += partial
    return balls


def _full_scorecard(pages, teams):
    batting = []
    bowling = []
    innings = 0
    for page in pages:
        header = re.search(
            r"(?m)^(.+?)\s+(\d+)/(\d+)\s*\(([\d.]+)\s*Ov\.?\)\s*\(\d+(?:st|nd|rd|th)\s+Innings\)",
            page,
        )
        if not header:
            continue
        innings += 1
        team = header.group(1).strip()
        batting_text = page[header.end():]
        batting_text = re.split(r"\bExtras\s*:", batting_text, maxsplit=1, flags=re.IGNORECASE)[0]
        for line in batting_text.splitlines():
            row = re.match(
                r"^\s*\d+\s+(.+?)\s+\((?:RHB|LHB)\)\s+(.+?)\s+"
                r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d.]+)\s*$",
                line.strip(),
                re.IGNORECASE,
            )
            if not row:
                continue
            player, dismissal, runs, balls, minutes, fours, sixes, strike_rate = row.groups()
            batting.append({
                "innings": innings,
                "team": team,
                "player": player.strip(),
                "dismissal": dismissal.strip(),
                "runs": int(runs),
                "balls": int(balls),
                "minutes": int(minutes),
                "fours": int(fours),
                "sixes": int(sixes),
                "strike_rate": float(strike_rate),
            })

        bowling_text = re.split(r"\bNo\s+Bowler\s+O\s+M\s+R\s+W\b", page, maxsplit=1, flags=re.IGNORECASE)
        if len(bowling_text) != 2:
            continue
        for line in bowling_text[1].splitlines():
            row = re.match(
                r"^\s*\d+\s+(.+?)\s+((?:[\d.]+\s+){9}[\d.]+)\s*$",
                line.strip(),
            )
            if not row:
                continue
            player, values = row.groups()
            overs, maidens, runs, wickets, *_middle, economy = values.split()
            bowling.append({
                "innings": innings,
                "batting_team": team,
                "team": next((candidate for candidate in teams if _key(candidate) != _key(team)), team),
                "player": player.strip(),
                "overs": _overs(overs),
                "maidens": int(maidens),
                "runs_conceded": int(runs),
                "wickets": int(wickets),
                "economy": float(economy),
            })
    return batting, bowling


def _section_page(pages, pattern):
    for page_number, page in enumerate(pages, start=1):
        if re.search(pattern, page, re.IGNORECASE):
            return page_number
    return 1


def parse_match_pdf(path):
    path = Path(path)
    pages = _normalized_text(path)
    if not pages:
        raise ValueError("The PDF contains no pages.")
    text = "\n".join(pages)
    first_page = pages[0]
    match_date = _date(text)
    teams = _teams(first_page)
    our_team = next((team for team in teams if is_our_team(team)), None)
    if not our_team:
        raise ValueError(f"None of the PDF teams is the expected team (Anshu Kamal 11): {teams}")
    opponent = next(team for team in teams if team != our_team)
    outcome, winner, margin = _result(text, our_team)
    score_map = _scores(text)
    team_score = score_map.get(_key(our_team))
    opponent_score = score_map.get(_key(opponent))
    full_batting, full_bowling = _full_scorecard(pages, teams)

    batting_highlights = _highlight_rows(
        text,
        r"Batters\s+R\s+B\s+4s\s+6s\s+SR(.*?)(?=Bowlers\s+O\s+M\s+R\s+W\s+Eco)",
        "batting",
        teams,
    )
    bowling_highlights = _highlight_rows(
        text,
        r"Bowlers\s+O\s+M\s+R\s+W\s+Eco(.*?)(?=Match\s+notes|Match\s+details|$)",
        "bowling",
        teams,
    )
    batting_page = _section_page(pages, r"Batters\s+R\s+B\s+4s\s+6s\s+SR")
    bowling_page = _section_page(pages, r"Bowlers\s+O\s+M\s+R\s+W\s+Eco")
    for row in batting_highlights:
        row["pdf_page"] = batting_page
    for row in bowling_highlights:
        row["pdf_page"] = bowling_page
    batting_highlights = [row for row in batting_highlights if is_our_team(row["team"])]
    bowling_highlights = [row for row in bowling_highlights if is_our_team(row["team"])]
    full_batting = [row for row in full_batting if is_our_team(row["team"])]
    full_bowling = [row for row in full_bowling if is_our_team(row["team"])]
    return {
        "date": match_date,
        "team": our_team,
        "opponent": opponent,
        "outcome": outcome,
        "winner": winner,
        "margin": margin,
        "team_score": team_score,
        "opponent_score": opponent_score,
        "batting_highlights": batting_highlights,
        "bowling_highlights": bowling_highlights,
        "full_batting": full_batting,
        "full_bowling": full_bowling,
    }
