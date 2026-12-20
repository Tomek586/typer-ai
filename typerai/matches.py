"""Wspólne dopasowywanie meczów z różnych źródeł do jednego rekordu w tabeli `match`.

Źródła podają godzinę meczu z różną dokładnością, a mecze bywają przekładane,
dlatego mecz szukamy po parze drużyn i godzinie rozpoczęcia z tolerancją.
"""

import sqlite3
from datetime import datetime, timedelta

from typerai import config

WINDOW = timedelta(hours=48)


def season_of(kickoff_utc: str) -> str:
    """Sezon Ekstraklasy dla daty meczu (sezon zaczyna się w lipcu): '2026-11-08…' -> '2026/27'."""
    dt = datetime.fromisoformat(kickoff_utc)
    start = dt.year if dt.month >= 7 else dt.year - 1
    return f"{start}/{(start + 1) % 100:02d}"


def find_match(conn: sqlite3.Connection, home_id: str, away_id: str, kickoff_utc: str) -> int | None:
    """ID meczu tej samej pary drużyn rozgrywanego w oknie ±48 h, najbliższego podanej godzinie."""
    kickoff = datetime.fromisoformat(kickoff_utc)
    rows = conn.execute(
        """SELECT id, kickoff_utc FROM match
           WHERE competition = ? AND home_id = ? AND away_id = ? AND kickoff_utc BETWEEN ? AND ?""",
        (config.LEAGUE, home_id, away_id, (kickoff - WINDOW).isoformat(timespec="minutes"),
         (kickoff + WINDOW).isoformat(timespec="minutes")),
    ).fetchall()
    if not rows:
        return None
    return min(rows, key=lambda r: abs(datetime.fromisoformat(r["kickoff_utc"]) - kickoff))["id"]


def mark_postponed(conn: sqlite3.Connection) -> int:
    """Zamyka stare terminy przełożonych meczów. Zwraca liczbę oznaczonych meczów.

    Przesunięcie o więcej niż WINDOW tworzy nowy rekord, a stary zostawałby na zawsze jako zaplanowany. Para gra
    u danego gospodarza raz w sezonie (od 2021/22), więc zaplanowany mecz, który ma w tym samym sezonie rekord
    rozegrany albo dodany później, to stary termin. Jego otwarte typy anulujemy – dotyczyły innego terminu.
    """
    ids = [r[0] for r in conn.execute(
        """SELECT m.id FROM match m WHERE m.status = 'scheduled' AND EXISTS (
               SELECT 1 FROM match n WHERE n.id != m.id AND n.competition = m.competition AND n.season = m.season
               AND n.home_id = m.home_id AND n.away_id = m.away_id
               AND (n.status = 'finished' OR (n.status = 'scheduled' AND n.id > m.id)))""")]
    for match_id in ids:
        conn.execute("UPDATE match SET status = 'postponed' WHERE id = ?", (match_id,))
        conn.execute(
            """UPDATE pick SET status = CASE status WHEN 'CIEN' THEN 'CIEN_ANULOWANY' ELSE 'ANULOWANY' END
               WHERE match_id = ? AND status IN ('WSTEPNY', 'WSTRZYMANY', 'CIEN')""", (match_id,))
    return len(ids)


def upsert_scheduled(conn: sqlite3.Connection, home_id: str, away_id: str, kickoff_utc: str) -> int:
    """Zwraca ID meczu; nowy mecz zapisuje jako zaplanowany, istniejącemu niezakończonemu aktualizuje godzinę."""
    match_id = find_match(conn, home_id, away_id, kickoff_utc)
    if match_id is None:
        cur = conn.execute(
            """INSERT INTO match (season, competition, kickoff_utc, home_id, away_id, status)
               VALUES (?, ?, ?, ?, ?, 'scheduled')""",
            (season_of(kickoff_utc), config.LEAGUE, kickoff_utc, home_id, away_id),
        )
        mark_postponed(conn)
        return cur.lastrowid
    conn.execute(
        "UPDATE match SET kickoff_utc = ? WHERE id = ? AND status = 'scheduled'",
        (kickoff_utc, match_id),
    )
    return match_id
