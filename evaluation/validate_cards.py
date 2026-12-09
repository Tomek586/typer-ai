"""Walidacja modelu kartek (docs/13, 13.3.2) – „każdy sezon po kolei”, sezony 2016/17–2024/25.

Model uczony na 8 sezonach, oceniany na dziewiątym. Miary na meczu (suma kartek obu drużyn):
  - log-wiarygodność liczby kartek (więcej = lepiej), zmiana względem NB ze średnią ligi,
  - log-loss rynku „powyżej 4,5 kartki” i kalibracja (przedziały prawdopodobieństwa).
Sezon 2015/16 tylko rozgrzewa cechy (forma, sędziowie); 2025/26 to sezon testowy (docs/10, A.1).

    .venv/Scripts/python -m evaluation.validate_cards
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np

from typerai import config
from typerai.model import cards

SEASONS = ["2016/17", "2017/18", "2018/19", "2019/20", "2020/21", "2021/22", "2022/23", "2023/24", "2024/25"]
VARIANTS = {
    "Poisson, średnia ligi": ([], True),
    "NB, średnia ligi (punkt odniesienia)": ([], False),
    "+ gospodarz": (["home"], False),
    "+ forma kartkowa drużyn": (["own", "provoked"], False),
    "+ sędzia": (["referee"], False),
    "wszystkie cechy": (cards.FEATURES, False),
}
LINE = 4.5
REPORT = Path(__file__).parent / "reports" / "validate_cards.json"


def match_scores(model, rows):
    """{mecz: (log P(suma kartek), P(powyżej 4,5), suma)} – wiersze gospodarza i gościa łączone splotem."""
    by_match = defaultdict(dict)
    for r in rows:
        by_match[r["match_id"]]["home" if r["home"] else "away"] = r
    out = {}
    for mid, pair in by_match.items():
        if len(pair) < 2:
            continue
        pmf = model.match_pmf(pair["home"], pair["away"])
        total = pair["home"]["cards"] + pair["away"]["cards"]
        out[mid] = (float(np.log(max(pmf[min(total, cards.MAX_CARDS)], 1e-12))), cards.over_probability(pmf, LINE), total)
    return out


def main() -> None:
    conn = sqlite3.connect(f"file:{Path(config.DB_PATH).as_posix()}?mode=ro", uri=True)
    rows = [r for r in cards.build(conn) if r["season"] in SEASONS]
    print(f"Wiersze drużyna-mecz: {len(rows)}, mecze: {len(rows) // 2}, sezony {SEASONS[0]}–{SEASONS[-1]}")
    results, preds = {}, defaultdict(dict)
    for label, (names, poisson) in VARIANTS.items():
        per_season, ll_all, ou_all = {}, [], []
        for season in SEASONS:
            train = [r for r in rows if r["season"] != season]
            test = [r for r in rows if r["season"] == season]
            model = cards.fit(train, names, poisson=poisson)
            sc = match_scores(model, test)
            ll = [v[0] for v in sc.values()]
            ou = [-np.log(p if t > LINE else 1 - p) for p, t in ((v[1], v[2]) for v in sc.values())]
            per_season[season] = float(np.mean(ll))
            ll_all += ll
            ou_all += ou
            for mid, v in sc.items():
                preds[label][mid] = v
        full = cards.fit(rows, names, poisson=poisson)
        results[label] = {"loglik": float(np.mean(ll_all)), "logloss_over_4_5": float(np.mean(ou_all)),
                          "per_season": per_season, "alpha": full.alpha, "b0": full.b0,
                          "beta": dict(zip(full.names, map(float, full.beta)))}
    base_label = "NB, średnia ligi (punkt odniesienia)"
    base = preds[base_label]
    print(f"\n{'wariant':38} {'log-wiar.':>10} {'Δ×1000':>8} {'t':>5} {'lepiej w':>9} {'log-loss >4,5':>14}")
    for label, res in results.items():
        d = np.array([1000 * (preds[label][m][0] - base[m][0]) for m in base])
        res["delta"] = float(d.mean())
        res["t"] = float(d.mean() / (d.std() / np.sqrt(len(d)))) if d.std() > 0 else 0.0
        res["seasons_better"] = int(sum(res["per_season"][s] > results[base_label]["per_season"][s] for s in SEASONS))
        print(f"{label:38} {res['loglik']:>10.4f} {res['delta']:>+8.1f} {res['t']:>+5.1f} {res['seasons_better']:>6}/{len(SEASONS)}"
              f" {res['logloss_over_4_5']:>14.4f}")
    best = results["wszystkie cechy"]
    print(f"\nWspółczynniki (wszystkie cechy, cały okres): {', '.join(f'{k}={v:+.3f}' for k, v in best['beta'].items())}, "
          f"α={best['alpha']:.3f}")
    # kalibracja rynku powyżej 4,5 dla wszystkich cech
    p = np.array([v[1] for v in preds["wszystkie cechy"].values()])
    y = np.array([v[2] > LINE for v in preds["wszystkie cechy"].values()])
    calib = []
    print("\nKalibracja „powyżej 4,5 kartki” (wszystkie cechy):")
    for lo, hi in [(0, .3), (.3, .4), (.4, .5), (.5, .6), (.6, 1)]:
        m = (p >= lo) & (p < hi)
        if m.sum():
            calib.append({"od": lo, "do": hi, "mecze": int(m.sum()), "model": float(p[m].mean()), "faktycznie": float(y[m].mean())})
            print(f"  {lo:.1f}–{hi:.1f}: {m.sum():4} meczów, model {p[m].mean():.1%}, faktycznie {y[m].mean():.1%}")
    REPORT.write_text(json.dumps({"warianty": results, "kalibracja_over_4_5": calib}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"Raport: {REPORT}")


if __name__ == "__main__":
    main()
