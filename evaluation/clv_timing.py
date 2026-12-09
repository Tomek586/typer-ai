"""Czy wcześniejsze kursy są „miększe”? CLV najlepszego kursu w zależności od czasu do meczu (DZIENNIK 22.11, pomysł 1).

`POL.csv` z football-data ma dla Ekstraklasy tylko kursy zamknięcia, więc historycznie tego nie sprawdzimy.
Używamy własnych snapshotów The Odds API (od 1.11.2026) i zamknięcia Betfair Exchange z football-data
(Pinnacle w football-data kończy się 27.10.2025):

    CLV = najlepszy kurs w chwili t · p_zamknięcia − 1,   p_zamknięcia = 1 / kurs_Betfair, znormalizowane do sumy 1

Najlepszy kurs liczymy jak w etapie 1 (bez giełd i bez ofert odstających o > 8% od mediany).
Wynik tylko kierunkowy: kilkadziesiąt meczów, a giełda przy niskich obrotach w Ekstraklasie bywa niedokładna.

    .venv/Scripts/python -m evaluation.clv_timing
"""

import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from typerai import config
from typerai.betting import value

OUTCOMES = ["1X2:1", "1X2:X", "1X2:2"]
BUCKETS = [(48, 1e9, "≥ 48 h"), (24, 48, "24–48 h"), (6, 24, "6–24 h"), (0, 6, "< 6 h")]
REPORT = Path(__file__).parent / "reports" / "clv_timing.json"


def closing_fair(conn, match_id: int, book: str = "betfair_ex") -> list[float] | None:
    odds = dict(conn.execute("""SELECT market, odds FROM odds_snapshot WHERE match_id = ? AND bookmaker = ?
                                AND is_closing = 1 AND market LIKE '1X2:%'""", (match_id, book)).fetchall())
    if not all(o in odds for o in OUTCOMES):
        return None
    inv = [1 / odds[o] for o in OUTCOMES]
    return [x / sum(inv) for x in inv]


def snapshots(conn, match_id: int) -> dict[str, dict[str, list[value.Quote]]]:
    """{chwila pobrania: {rynek 1X2: [kursy bukmacherów]}} – kursy przedmeczowe z The Odds API."""
    out: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for market, book, odds, taken in conn.execute(
            """SELECT market, bookmaker, odds, taken_at FROM odds_snapshot WHERE match_id = ? AND is_closing = 0
               AND market LIKE '1X2:%'""", (match_id,)):
        out[taken][market].append(value.Quote(book, odds, taken))
    return out


def main() -> None:
    conn = sqlite3.connect(f"file:{Path(config.DB_PATH).as_posix()}?mode=ro", uri=True)
    matches = conn.execute(
        """SELECT DISTINCT m.id, m.kickoff_utc FROM match m JOIN odds_snapshot s ON s.match_id = m.id
           WHERE m.status = 'finished' AND s.is_closing = 0""").fetchall()
    rows = []
    for match_id, kickoff in matches:
        fair = closing_fair(conn, match_id)
        if fair is None:
            continue
        for taken, quotes in snapshots(conn, match_id).items():
            hours = (datetime.fromisoformat(kickoff) - datetime.fromisoformat(taken)).total_seconds() / 3600
            if hours <= 0:
                continue
            for k, market in enumerate(OUTCOMES):
                best = value.best_price(quotes.get(market, []))
                pin = next((q.odds for q in quotes.get(market, []) if q.bookmaker == "pinnacle"), None)
                if best:
                    rows.append({"match": match_id, "hours": hours, "market": market, "odds": best.odds,
                                 "clv": best.odds * fair[k] - 1, "pinnacle_clv": pin * fair[k] - 1 if pin else None})
    n_matches = len({r["match"] for r in rows})
    print(f"Mecze z kursami przed meczem i zamknięciem Betfair: {n_matches}; obserwacji (mecz × chwila × wynik): {len(rows)}")
    report = {"matches": n_matches, "buckets": {}}
    print(f"{'czas do meczu':14} {'obs.':>5} {'meczów':>7} {'śr. CLV najlepszego':>20} {'CLV > 0':>8} {'śr. CLV Pinnacle':>17}")
    for lo, hi, label in BUCKETS:
        b = [r for r in rows if lo <= r["hours"] < hi]
        if not b:
            continue
        # jedna wartość na mecz i wynik (najpóźniejsza chwila w przedziale), żeby gęsto pobierane mecze nie dominowały
        last = {}
        for r in sorted(b, key=lambda r: -r["hours"]):
            last[(r["match"], r["market"])] = r
        clv = np.array([r["clv"] for r in last.values()])
        pin = np.array([r["pinnacle_clv"] for r in last.values() if r["pinnacle_clv"] is not None])
        stats = {"obs": len(clv), "matches": len({m for m, _ in last}), "mean_clv": float(clv.mean()),
                 "share_positive": float((clv > 0).mean()), "se": float(clv.std() / np.sqrt(len(clv))),
                 "mean_pinnacle_clv": float(pin.mean()) if len(pin) else None}
        report["buckets"][label] = stats
        print(f"{label:14} {stats['obs']:>5} {stats['matches']:>7} {stats['mean_clv']:>+14.2%} ± {stats['se']:.2%} "
              f"{stats['share_positive']:>8.0%} {stats['mean_pinnacle_clv'] if stats['mean_pinnacle_clv'] is None else format(stats['mean_pinnacle_clv'], '+.2%'):>17}")
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Raport: {REPORT}")


if __name__ == "__main__":
    main()
