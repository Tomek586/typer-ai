import math

import numpy as np
import pytest

from typerai import db
from typerai.model import cards


def test_nb_pmf_sums_to_one_and_has_mean_mu():
    k = np.arange(80)
    p = np.exp(cards.nb_logpmf(k, np.full(k.shape, 2.2), 0.2))
    assert p.sum() == pytest.approx(1.0, abs=1e-6)
    assert (k * p).sum() == pytest.approx(2.2, abs=1e-4)
    assert (k ** 2 * p).sum() - 2.2 ** 2 == pytest.approx(2.2 + 0.2 * 2.2 ** 2, abs=1e-3)   # Var = μ + αμ²


def test_fit_recovers_effect_of_card_form():
    rng = np.random.default_rng(2)
    rows = []
    for _ in range(8000):
        own = rng.uniform(0.8, 4.0)
        mu = 2.1 * math.exp(0.5 * math.log(own / 2.1))
        rows.append({"league": 2.1, "own": own, "provoked": 2.1, "referee": 2.1, "home": 0,
                     "cards": int(rng.poisson(mu))})
    model = cards.fit(rows, ["own"], l2=0.0)
    assert model.beta[0] == pytest.approx(0.5, abs=0.06)
    pmf = model.match_pmf(rows[0], rows[1])
    assert pmf.sum() == pytest.approx(1.0) and 0 < cards.over_probability(pmf, 4.5) < 1


def test_features_use_only_earlier_matches_and_predict(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.init_db(conn)
    for day, (h, a, yh, ya, ref) in enumerate([("lech", "legia", 5, 1, "Sędzia A"), ("legia", "lech", 0, 0, "Sędzia A"),
                                                ("lech", "legia", 9, 9, "Sędzia B")]):
        mid = conn.execute("""INSERT INTO match (season, kickoff_utc, home_id, away_id, hg, ag, status, referee)
                              VALUES ('2025/26', ?, ?, ?, 1, 0, 'finished', ?)""",
                           (f"2025-08-{day + 1:02d}T18:00+00:00", h, a, ref)).lastrowid
        conn.execute("INSERT INTO match_stats (match_id, yellow_h, yellow_a, red_h, red_a) VALUES (?, ?, ?, 0, 0)",
                     (mid, yh, ya))
    conn.commit()
    rows = cards.build(conn)
    third = [r for r in rows if r["match_id"] == mid]
    before = {r["team"]: r["own"] for r in third}
    conn.execute("UPDATE match_stats SET yellow_h = 0, yellow_a = 0 WHERE match_id = ?", (mid,))
    after = {r["team"]: r["own"] for r in cards.build(conn) if r["match_id"] == mid}
    assert before == after                                    # wynik meczu nie wpływa na jego własne cechy
    assert third[0]["referee"] == pytest.approx(2 * 2.1 / 2 * 1, rel=0.5)   # nowy sędzia = średnia ligi
    pred = cards.predict(conn, "lech", "legia", "Sędzia A")
    assert pred["oczekiwane"] > 0 and set(pred["linie"]) == {3.5, 4.5, 5.5}
    assert pred["linie"][3.5] > pred["linie"][4.5] > pred["linie"][5.5]
