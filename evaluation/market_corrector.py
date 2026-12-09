"""Korektor rynku 1X2 i kalibracja (docs/13, 13.3.3 i 13.3.4) – porównanie algorytmów ML.

Czy model uczony na prawdopodobieństwach rynku (Pinnacle, Shin), Dixona-Colesa i formie poprawia rynek?
  - rynek (punkt odniesienia),
  - mieszanka v1 (log-liniowa, w = 0,15 – obecna produkcja),
  - wielomianowa regresja logistyczna,
  - gradient boosting (HistGradientBoostingClassifier).
Ocena „każdy sezon po kolei” (sezony 2016/17–2024/25, λ Dixona-Colesa spoza próby z evaluation/cache):
log-loss 1X2 na meczu, zmiana względem rynku, liczba sezonów z poprawą.

Kalibracja (13.3.4): prawdopodobieństwo wygranej gospodarza z modelu Dixona-Colesa i z rynku – ECE (10 przedziałów)
przed i po kalibracji Platta i izotonicznej, uczonej na pozostałych sezonach.

    .venv/Scripts/python -m evaluation.market_corrector     (wymaga: pip install -e ".[ml]")
"""

import json
import sqlite3
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from evaluation import validate_v1 as v1
from evaluation import validate_v2 as v2
from typerai import config
from typerai.betting import odds_math
from typerai.model import features as match_features
from typerai.model import score_matrix

REPORT = Path(__file__).parent / "reports" / "market_corrector.json"
OUTCOMES = ["1X2:1", "1X2:X", "1X2:2"]


def dataset(conn):
    lambdas = v2.dc_lambdas(conn, config.MODEL["xi"])
    feats = match_features.build(conn)
    pin = {}
    for mid, market, price in conn.execute("""SELECT match_id, market, odds FROM odds_snapshot WHERE is_closing = 1
                                              AND bookmaker = 'pinnacle' AND market LIKE '1X2:%'"""):
        pin.setdefault(mid, {})[market] = price
    rows = []
    season_len = dict(conn.execute("SELECT season, COUNT(*) FROM match WHERE status = 'finished' GROUP BY season"))
    order: dict[str, int] = {}
    for mid, season, hg, ag in conn.execute(
            "SELECT id, season, hg, ag FROM match WHERE status = 'finished' AND hg IS NOT NULL ORDER BY kickoff_utc"):
        order[season] = order.get(season, 0) + 1
        if season not in v2.SEASONS or mid not in lambdas or mid not in feats or not all(o in pin.get(mid, {}) for o in OUTCOMES):
            continue
        market = np.array(odds_math.shin([pin[mid][o] for o in OUTCOMES]))
        lh, la, rho = lambdas[mid]
        m = score_matrix.matrix(lh, la, rho)
        dc = np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()])
        f = feats[mid]
        x = [*np.log(market), *np.log(dc), f["home"]["form_gf"] - f["away"]["form_gf"],
             f["home"]["form_ga"] - f["away"]["form_ga"], order[season] / season_len[season]]
        rows.append({"season": season, "x": x, "market": market, "dc": dc, "y": 0 if hg > ag else 1 if hg == ag else 2})
    return rows


def logloss(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1))


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    return float(sum(abs(p[idx == b].mean() - y[idx == b].mean()) * (idx == b).mean() for b in range(bins) if (idx == b).any()))


def main() -> None:
    conn = sqlite3.connect(f"file:{Path(config.DB_PATH).as_posix()}?mode=ro", uri=True)
    rows = dataset(conn)
    X = np.array([r["x"] for r in rows])
    Y = np.array([r["y"] for r in rows])
    S = np.array([r["season"] for r in rows])
    M = np.array([r["market"] for r in rows])
    D = np.array([r["dc"] for r in rows])
    print(f"Mecze: {len(rows)}, sezony {v2.SEASONS[0]}–{v2.SEASONS[-1]}")

    models = {
        "regresja logistyczna": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)),
        "gradient boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.03, max_iter=150,
                                                                    l2_regularization=1.0, min_samples_leaf=40,
                                                                    random_state=0),
    }
    preds = {"rynek (Pinnacle)": M, "mieszanka v1 (w = 0,15)": np.array([v1.blend(d, m, config.MODEL["blend_w"]) for d, m in zip(D, M)]),
             "Dixon-Coles (sam model)": D}
    for name, make in models.items():
        P = np.zeros_like(M)
        for s in v2.SEASONS:
            test = S == s
            model = make().fit(X[~test], Y[~test])
            P[test] = model.predict_proba(X[test])
        preds[name] = P

    base = logloss(M, Y)
    report = {"mecze": len(rows), "warianty": {}}
    print(f"\n{'wariant':26} {'log-loss':>9} {'Δ×1000':>8} {'t':>6} {'lepiej w':>9}")
    for name, P in preds.items():
        ll = logloss(P, Y)
        d = 1000 * (base - ll)
        per = {s: float(ll[S == s].mean()) for s in v2.SEASONS}
        better = sum(per[s] < base[S == s].mean() for s in v2.SEASONS)
        t = float(d.mean() / (d.std() / np.sqrt(len(d)))) if d.std() > 0 else 0.0
        report["warianty"][name] = {"log_loss": float(ll.mean()), "delta_vs_rynek": float(d.mean()), "t": t,
                                    "sezony_lepiej": int(better), "per_season": per}
        print(f"{name:26} {ll.mean():>9.4f} {d.mean():>+8.2f} {t:>+6.1f} {better:>6}/{len(v2.SEASONS)}")

    # kalibracja P(wygrana gospodarza)
    print("\nKalibracja P(wygrana gospodarza): ECE (mniej = lepiej), Brier; kalibratory uczone „każdy sezon po kolei”")
    yh = (Y == 0).astype(float)
    report["kalibracja"] = {}
    for src_name, src in [("Dixon-Coles", D[:, 0]), ("rynek", M[:, 0])]:
        out = {"surowe": src.copy(), "Platt": np.zeros_like(src), "izotoniczna": np.zeros_like(src)}
        logit = np.log(np.clip(src, 1e-6, 1 - 1e-6) / np.clip(1 - src, 1e-6, 1)).reshape(-1, 1)
        for s in v2.SEASONS:
            test = S == s
            platt = LogisticRegression(C=1e6, max_iter=1000).fit(logit[~test], yh[~test])
            out["Platt"][test] = platt.predict_proba(logit[test])[:, 1]
            iso = IsotonicRegression(out_of_bounds="clip").fit(src[~test], yh[~test])
            out["izotoniczna"][test] = iso.predict(src[test])
        report["kalibracja"][src_name] = {}
        for k, p in out.items():
            res = {"ece": ece(p, yh), "brier": float(np.mean((p - yh) ** 2))}
            edges = np.linspace(0, 1, 11)
            idx = np.clip(np.digitize(p, edges) - 1, 0, 9)
            res["krzywa"] = [{"przedzial": f"{edges[b]:.1f}–{edges[b + 1]:.1f}", "mecze": int((idx == b).sum()),
                              "model": float(p[idx == b].mean()), "faktycznie": float(yh[idx == b].mean())}
                             for b in range(10) if (idx == b).sum() >= 20]
            report["kalibracja"][src_name][k] = res
            print(f"  {src_name:12} {k:12} ECE {res['ece']:.4f}  Brier {res['brier']:.4f}")
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRaport: {REPORT}")


if __name__ == "__main__":
    main()
