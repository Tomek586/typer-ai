"""Model kartek (docs/13, 13.3.2): regresja ujemna dwumianowa dla kartek każdej drużyny.

Każdy mecz daje dwa wiersze (drużyna i jej kartki). Cechy liczone wyłącznie z wcześniejszych meczów:
  - league:   średnia kartek drużyny w lidze (wykładniczo ważona po ok. 300 wierszach) – poziom bazowy,
  - own:      forma kartkowa drużyny (średnia jej kartek, półokres 10 meczów),
  - provoked: ile kartek rywale tej drużyny zwykle dostają (styl gry przeciwnika),
  - referee:  średnia kartek w meczach sędziego, ściągana do średniej ligi przy małej liczbie meczów,
  - home:     1 dla gospodarza.
Model: log μ = log(league) + b0 + β·x (offset = średnia ligi), rozkład NB z parametrem rozproszenia α.
Suma kartek meczu = splot rozkładów obu drużyn (traktowanych jako niezależne).
Kartka = żółta albo czerwona (każda liczona raz), jak w zakładach „liczba kartek”.
"""

import math
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln

FORM_HALF_LIFE = 10          # mecze drużyny
LEAGUE_HALF_LIFE = 300       # wiersze drużyna-mecz w całej lidze
REFEREE_PRIOR = 10           # „wirtualne” mecze ze średnią ligi przy ocenie sędziego
MAX_CARDS = 25
FEATURES = ["own", "provoked", "referee", "home"]


def load(conn: sqlite3.Connection):
    return conn.execute(
        """SELECT m.id, m.season, m.kickoff_utc, m.home_id, m.away_id, m.referee,
                  s.yellow_h + s.red_h, s.yellow_a + s.red_a
           FROM match m JOIN match_stats s ON s.match_id = m.id
           WHERE m.status = 'finished' ORDER BY m.kickoff_utc, m.id""").fetchall()


def build(conn: sqlite3.Connection) -> list[dict]:
    """Wiersze drużyna-mecz z cechami sprzed meczu i liczbą kartek (cel)."""
    return _process(conn)[0]


def _process(conn: sqlite3.Connection) -> tuple[list[dict], dict]:
    """Jedno przejście po meczach: wiersze z cechami sprzed meczu oraz stan po ostatnim meczu (do prognoz)."""
    matches = load(conn)
    a_form = 0.5 ** (1 / FORM_HALF_LIFE)
    a_league = 0.5 ** (1 / LEAGUE_HALF_LIFE)
    league = 2.1
    own: dict[str, float] = {}
    provoked: dict[str, float] = {}
    ref_sum: dict[str, float] = defaultdict(float)
    ref_n: dict[str, int] = defaultdict(int)
    rows = []
    for mid, season, kickoff, home, away, referee, ch, ca in matches:
        ref_rate = (ref_sum[referee] + REFEREE_PRIOR * 2 * league) / (ref_n[referee] + REFEREE_PRIOR) / 2 if referee else league
        for team, opp, cards, is_home in ((home, away, ch, 1), (away, home, ca, 0)):
            rows.append({"match_id": mid, "season": season, "team": team, "cards": cards, "league": league,
                         "own": own.get(team, league), "provoked": provoked.get(opp, league),
                         "referee": ref_rate, "home": is_home, "referee_n": ref_n[referee] if referee else 0})
        for team, opp, cards, opp_cards in ((home, away, ch, ca), (away, home, ca, ch)):
            own[team] = a_form * own.get(team, league) + (1 - a_form) * cards
            provoked[team] = a_form * provoked.get(team, league) + (1 - a_form) * opp_cards
            league = a_league * league + (1 - a_league) * cards
        if referee:
            ref_sum[referee] += ch + ca
            ref_n[referee] += 1
    return rows, {"league": league, "own": own, "provoked": provoked, "ref_sum": ref_sum, "ref_n": ref_n}


def prediction_rows(state: dict, home: str, away: str, referee: str | None) -> tuple[dict, dict]:
    """Wiersze cech dla nadchodzącego meczu ze stanu po ostatnim rozegranym meczu."""
    league = state["league"]
    if referee and state["ref_n"].get(referee):
        ref_rate = (state["ref_sum"][referee] + REFEREE_PRIOR * 2 * league) / (state["ref_n"][referee] + REFEREE_PRIOR) / 2
    else:
        ref_rate = league                     # sędzia nieznany (obsada ogłaszana ok. 2 dni przed meczem)
    rows = []
    for team, opp, is_home in ((home, away, 1), (away, home, 0)):
        rows.append({"team": team, "league": league, "own": state["own"].get(team, league),
                     "provoked": state["provoked"].get(opp, league), "referee": ref_rate, "home": is_home, "cards": 0})
    return rows[0], rows[1]


_cache: dict = {}


def predict(conn: sqlite3.Connection, home: str, away: str, referee: str | None = None,
            lines: tuple[float, ...] = (3.5, 4.5, 5.5)) -> dict:
    """Rozkład kartek meczu i prawdopodobieństwa „powyżej/poniżej” linii; model uczony na wszystkich meczach."""
    n = conn.execute("SELECT COUNT(*) FROM match_stats").fetchone()[0]
    if _cache.get("n") != n:                   # przeuczenie tylko po nowych meczach
        rows, state = _process(conn)
        _cache.update(n=n, model=fit(rows, FEATURES), state=state)
    model, state = _cache["model"], _cache["state"]
    h, a = prediction_rows(state, home, away, referee)
    pmf = model.match_pmf(h, a)
    return {"oczekiwane": float((np.arange(len(pmf)) * pmf).sum()),
            "druzyny": {"gospodarz": float(model.mu([h])[0]), "gosc": float(model.mu([a])[0])},
            "linie": {line: over_probability(pmf, line) for line in lines},
            "sedzia_znany": bool(referee and state["ref_n"].get(referee))}


def design(rows: list[dict], names: list[str]) -> np.ndarray:
    """Cechy na skali logarytmicznej względem średniej ligi (stosunek kartek), home bez zmian."""
    cols = []
    for n in names:
        if n == "home":
            cols.append([r["home"] for r in rows])
        else:
            cols.append([math.log(max(r[n], 0.05) / r["league"]) for r in rows])
    return np.array(cols).T if cols else np.zeros((len(rows), 0))


def nb_logpmf(y: np.ndarray, mu: np.ndarray, alpha: float) -> np.ndarray:
    """Ujemny dwumianowy: Var = μ + α·μ²."""
    r = 1 / alpha
    return gammaln(y + r) - gammaln(r) - gammaln(y + 1) + r * np.log(r / (r + mu)) + y * np.log(mu / (r + mu))


@dataclass
class CardModel:
    names: list[str]
    b0: float
    beta: np.ndarray
    alpha: float

    def mu(self, rows: list[dict]) -> np.ndarray:
        x = design(rows, self.names)
        league = np.array([r["league"] for r in rows])
        return league * np.exp(self.b0 + (x @ self.beta if len(self.beta) else 0))

    def team_pmf(self, row: dict) -> np.ndarray:
        mu = float(self.mu([row])[0])
        k = np.arange(MAX_CARDS + 1)
        return np.exp(nb_logpmf(k, np.full(k.shape, mu), self.alpha))

    def match_pmf(self, home_row: dict, away_row: dict) -> np.ndarray:
        pmf = np.convolve(self.team_pmf(home_row), self.team_pmf(away_row))[: MAX_CARDS + 1]
        return pmf / pmf.sum()


def fit(rows: list[dict], names: list[str], l2: float = 1.0, poisson: bool = False) -> CardModel:
    """MLE z lekką karą L2 na β; poisson=True – model Poissona (α ≈ 0) jako punkt odniesienia."""
    x = design(rows, names)
    y = np.array([r["cards"] for r in rows], dtype=float)
    off = np.log([r["league"] for r in rows])
    k = x.shape[1]

    def nll(theta):
        b0, beta = theta[0], theta[1:1 + k]
        mu = np.exp(off + b0 + (x @ beta if k else 0))
        if poisson:
            ll = y * np.log(mu) - mu - gammaln(y + 1)
        else:
            ll = nb_logpmf(y, mu, math.exp(theta[-1]))
        return -ll.sum() + l2 * np.square(beta).sum()

    theta0 = np.zeros(1 + k + (0 if poisson else 1))
    if not poisson:
        theta0[-1] = math.log(0.1)
    res = minimize(nll, theta0, method="L-BFGS-B")
    return CardModel(names, float(res.x[0]), res.x[1:1 + k], 1e-6 if poisson else math.exp(res.x[-1]))


def over_probability(pmf: np.ndarray, line: float) -> float:
    return float(pmf[int(math.floor(line)) + 1:].sum())
