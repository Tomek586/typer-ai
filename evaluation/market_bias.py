"""Czy rynek Ekstraklasy systematycznie się myli? (DZIENNIK 22.11, pomysł 2)

Dane: kursy zamknięcia Pinnacle 1X2 z football-data, sezony 2012/13–2024/25 (2025/26 to sezon testowy, docs/10 A.1).
Uczciwe prawdopodobieństwa rynku: metoda Shina (jak w całym projekcie).

1. Kalibracja: przedziały prawdopodobieństwa – przewidywana vs faktyczna częstość (faworyt, remis, outsider).
2. Rekalibracja rynku:  p'_k ∝ exp(β·log p_k + δ_k), δ_gosp, δ_remis (δ_gość = 0).
     β > 1 – rynek zaniża faworytów (efekt faworyt–outsider), δ_remis > 0 – rynek zaniża remisy,
     δ_gosp > 0 – rynek zaniża gospodarzy. Ocena „każdy sezon po kolei”: parametry z 12 sezonów,
     zmiana log-loss na 13. (×1000 na mecz, dodatnia = rekalibracja lepsza od rynku).
3. Proste strategie na najlepszym kursie zamknięcia (MaxC): faworyci, outsiderzy, remisy, gospodarze – ROI per sezon.

    .venv/Scripts/python -m evaluation.market_bias
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from typerai import config
from typerai.betting import odds_math

OUTCOMES = ["1X2:1", "1X2:X", "1X2:2"]
LAST_SEASON = "2024/25"
REPORT = Path(__file__).parent / "reports" / "market_bias.json"


def load(conn):
    odds = defaultdict(dict)
    for mid, book, market, price in conn.execute(
            """SELECT match_id, bookmaker, market, odds FROM odds_snapshot WHERE is_closing = 1
               AND bookmaker IN ('pinnacle', 'market_max') AND market LIKE '1X2:%'"""):
        odds[(mid, book)][market] = price
    rows = []
    for mid, season, hg, ag in conn.execute(
            "SELECT id, season, hg, ag FROM match WHERE status = 'finished' AND hg IS NOT NULL AND season <= ?",
            (LAST_SEASON,)):
        pin, best = odds.get((mid, "pinnacle")), odds.get((mid, "market_max"))
        if not pin or not all(o in pin for o in OUTCOMES):
            continue
        p = np.array(odds_math.shin([pin[o] for o in OUTCOMES]))
        y = 0 if hg > ag else 1 if hg == ag else 2
        mx = np.array([best[o] for o in OUTCOMES]) if best and all(o in best for o in OUTCOMES) else None
        rows.append({"season": season, "p": p, "y": y, "max": mx})
    return rows


def recalibrate(p: np.ndarray, beta: float, d_home: float, d_draw: float) -> np.ndarray:
    z = beta * np.log(np.clip(p, 1e-9, 1)) + np.array([d_home, d_draw, 0.0])
    q = np.exp(z - z.max(axis=-1, keepdims=True))
    return q / q.sum(axis=-1, keepdims=True)


VARIANTS = {"faworyt–outsider (β)": ("beta",), "remisy (δ_remis)": ("draw",), "gospodarze (δ_gosp)": ("home",),
            "wszystko razem": ("beta", "draw", "home")}


def fit(P: np.ndarray, Y: np.ndarray, free: tuple[str, ...]) -> dict:
    def unpack(x):
        v = dict(zip(free, x))
        return v.get("beta", 1.0), v.get("home", 0.0), v.get("draw", 0.0)

    def nll(x):
        q = recalibrate(P, *unpack(x))
        return -np.log(q[np.arange(len(Y)), Y]).mean()

    x0 = [1.0 if f == "beta" else 0.0 for f in free]
    res = minimize(nll, x0, method="Nelder-Mead", options={"xatol": 1e-5, "fatol": 1e-8})
    beta, home, draw = unpack(res.x)
    return {"beta": beta, "home": home, "draw": draw}


def main() -> None:
    conn = sqlite3.connect(f"file:{Path(config.DB_PATH).as_posix()}?mode=ro", uri=True)
    rows = load(conn)
    seasons = sorted({r["season"] for r in rows})
    P = np.array([r["p"] for r in rows])
    Y = np.array([r["y"] for r in rows])
    S = np.array([r["season"] for r in rows])
    report = {"matches": len(rows), "seasons": seasons}
    print(f"Mecze z zamknięciem Pinnacle: {len(rows)}, sezony {seasons[0]}–{seasons[-1]}")

    # 1. kalibracja
    print("\n1. Kalibracja (uczciwe p rynku vs faktyczna częstość)")
    print(f"   {'zdarzenie':10} {'przedział p':>12} {'mecze':>6} {'rynek':>7} {'faktycznie':>10}")
    calib = []
    for k, name in enumerate(["gospodarz", "remis", "gość"]):
        edges = [0, .15, .25, .35, .5, .65, 1] if k != 1 else [0, .22, .25, .28, .31, 1]
        for lo, hi in zip(edges, edges[1:]):
            m = (P[:, k] >= lo) & (P[:, k] < hi)
            if m.sum() < 30:
                continue
            row = {"zdarzenie": name, "od": lo, "do": hi, "mecze": int(m.sum()), "rynek": float(P[m, k].mean()),
                   "faktycznie": float((Y[m] == k).mean())}
            calib.append(row)
            print(f"   {name:10} {lo:>5.2f}–{hi:<5.2f} {row['mecze']:>6} {row['rynek']:>7.1%} {row['faktycznie']:>10.1%}")
    report["kalibracja"] = calib
    print(f"   cały okres: gospodarz rynek {P[:, 0].mean():.1%} / faktycznie {(Y == 0).mean():.1%}, "
          f"remis {P[:, 1].mean():.1%} / {(Y == 1).mean():.1%}, gość {P[:, 2].mean():.1%} / {(Y == 2).mean():.1%}")

    # 2. rekalibracja – każdy sezon po kolei
    print("\n2. Rekalibracja rynku, każdy sezon po kolei (Δ log-loss ×1000 na mecz, + = lepiej niż rynek)")
    base_ll = -np.log(P[np.arange(len(Y)), Y])
    report["rekalibracja"] = {}
    for label, free in VARIANTS.items():
        deltas, per_season = [], {}
        for s in seasons:
            train, test = S != s, S == s
            params = fit(P[train], Y[train], free)
            q = recalibrate(P[test], params["beta"], params["home"], params["draw"])
            d = 1000 * (base_ll[test] - (-np.log(q[np.arange(test.sum()), Y[test]])))
            deltas.append(d)
            per_season[s] = float(d.mean())
        d = np.concatenate(deltas)
        full = fit(P, Y, free)
        res = {"mean": float(d.mean()), "t": float(d.mean() / (d.std() / np.sqrt(len(d)))),
               "seasons_better": int(sum(v > 0 for v in per_season.values())), "per_season": per_season,
               "params_all": full}
        report["rekalibracja"][label] = res
        params = ", ".join(f"{k}={v:+.3f}" if k != "beta" else f"β={v:.3f}" for k, v in full.items() if k in free)
        print(f"   {label:22} {res['mean']:+6.2f}  t={res['t']:+4.1f}  lepiej w {res['seasons_better']:>2}/{len(seasons)}"
              f"  (cały okres: {params})")

    # 3. proste strategie na najlepszym kursie zamknięcia
    print("\n3. Proste strategie na najlepszym kursie zamknięcia (MaxC), stawka 1 j.")
    strategies = {
        "faworyt p ≥ 60%": lambda p: [k for k in range(3) if p[k] >= .60],
        "faworyt 50–60%": lambda p: [k for k in range(3) if .50 <= p[k] < .60],
        "outsider p < 20%": lambda p: [k for k in range(3) if p[k] < .20],
        "remis, p_remis ≥ 29%": lambda p: [1] if p[1] >= .29 else [],
        "każdy gospodarz": lambda p: [0],
        "każdy remis": lambda p: [1],
    }
    report["strategie"] = {}
    print(f"   {'strategia':24} {'zakłady':>8} {'trafność':>9} {'ROI':>7} {'ROI>0 w sez.':>13}")
    for name, pick in strategies.items():
        per, allp = defaultdict(list), []
        for r in rows:
            if r["max"] is None:
                continue
            for k in pick(r["p"]):
                profit = r["max"][k] - 1 if r["y"] == k else -1.0
                per[r["season"]].append(profit)
                allp.append(profit)
        allp = np.array(allp)
        wins = float((allp > 0).mean())
        good = sum(np.mean(v) > 0 for v in per.values())
        res = {"bets": len(allp), "hit": wins, "roi": float(allp.mean()), "se": float(allp.std() / np.sqrt(len(allp))),
               "seasons_positive": int(good), "per_season": {s: float(np.mean(v)) for s, v in sorted(per.items())}}
        report["strategie"][name] = res
        print(f"   {name:24} {len(allp):>8} {wins:>9.1%} {res['roi']:>+7.1%} {good:>8}/{len(per)}   (± {res['se']:.1%})")

    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRaport: {REPORT}")


if __name__ == "__main__":
    main()
