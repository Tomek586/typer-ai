"""Narzędzia chatbota (docs/08, sekcja 8.3) – wersja PoC.

Każde narzędzie czyta prawdziwe dane z bazy i zwraca słownik. LLM nie liczy sam prawdopodobieństw
ani EV – wszystkie liczby w odpowiedzi muszą pochodzić z wyników tych funkcji.
Docstringi i typy argumentów trafiają do modelu jako opis narzędzia, dlatego są po polsku i precyzyjne.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from typerai import config, db, teams
from typerai.analysis import trends
from typerai.betting import odds_math, value
from typerai.model import predict as model_predict
from typerai.model.score_matrix import market_probs, matrix

TZ = ZoneInfo("Europe/Warsaw")
_model_cache: dict[str, object] = {}

MARKETS = [
    ("1X2:1", "wygrana gospodarza"), ("1X2:X", "remis"), ("1X2:2", "wygrana gościa"),
    ("DC:1X", "gospodarz lub remis"), ("DC:X2", "remis lub gość"), ("DC:12", "bez remisu"),
    ("OU:1.5:over", "powyżej 1,5 gola"), ("OU:2.5:over", "powyżej 2,5 gola"), ("OU:2.5:under", "poniżej 2,5 gola"),
    ("OU:3.5:under", "poniżej 3,5 gola"), ("BTTS:yes", "obie drużyny strzelą"), ("BTTS:no", "nie obie strzelą"),
]


def _conn():
    return db.connect()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(second=0, microsecond=0)


def _local(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(TZ).strftime("%d.%m %H:%M")


def _team_name(conn, team_id: str) -> str:
    return conn.execute("SELECT name FROM team WHERE id = ?", (team_id,)).fetchone()[0]


def _model(conn, as_of: str):
    key = as_of[:13]  # jedno dopasowanie na godzinę
    if key not in _model_cache:
        _model_cache[key] = model_predict.fit_model(conn, as_of)
    return _model_cache[key]


def terminarz(dni: int = 7) -> dict:
    """Zwraca nadchodzące mecze Ekstraklasy z najbliższych dni.

    Args:
        dni: ile dni do przodu (domyślnie 7)
    """
    conn = _conn()
    now = _now()
    rows = conn.execute(
        """SELECT kickoff_utc, home_id, away_id FROM match WHERE status = 'scheduled'
           AND kickoff_utc BETWEEN ? AND ? ORDER BY kickoff_utc""",
        (now.isoformat(timespec="minutes"), (now + timedelta(days=dni)).isoformat(timespec="minutes"))).fetchall()
    return {"mecze": [{"termin": _local(r["kickoff_utc"]), "gospodarz": _team_name(conn, r["home_id"]),
                       "gosc": _team_name(conn, r["away_id"])} for r in rows]}


def forma_druzyny(druzyna: str, ostatnie: int = 5) -> dict:
    """Zwraca ostatnie wyniki ligowe drużyny, bilans bramek i najlepszych strzelców w bieżącym sezonie.

    Args:
        druzyna: nazwa drużyny, np. "Lech Poznań", "Legia", "Kolejorz"
        ostatnie: liczba ostatnich meczów (domyślnie 5)
    """
    conn = _conn()
    try:
        team_id = teams.resolve(druzyna)
    except KeyError:
        return {"blad": f"Nie znam drużyny '{druzyna}'", "podobne": teams.suggest(druzyna)}
    rows = conn.execute(
        """SELECT kickoff_utc, home_id, away_id, hg, ag FROM match WHERE status = 'finished'
           AND (home_id = ? OR away_id = ?) ORDER BY kickoff_utc DESC LIMIT ?""", (team_id, team_id, ostatnie)).fetchall()
    mecze, punkty, strzelone, stracone = [], 0, 0, 0
    for r in rows:
        home = r["home_id"] == team_id
        gf, ga = (r["hg"], r["ag"]) if home else (r["ag"], r["hg"])
        rywal = _team_name(conn, r["away_id"] if home else r["home_id"])
        wynik = "W" if gf > ga else "R" if gf == ga else "P"
        punkty += {"W": 3, "R": 1, "P": 0}[wynik]
        strzelone, stracone = strzelone + gf, stracone + ga
        mecze.append({"data": _local(r["kickoff_utc"]), "rywal": rywal, "dom": home, "wynik": f"{gf}:{ga}", "rezultat": wynik})
    season = conn.execute("SELECT MAX(season) FROM match").fetchone()[0]
    strzelcy = conn.execute(
        """SELECT p.name, SUM(l.goals) g, SUM(l.minutes) m FROM lineup l JOIN player p ON p.id = l.player_id
           JOIN match m ON m.id = l.match_id WHERE l.team_id = ? AND m.season = ? AND l.source = 'official'
           GROUP BY p.id HAVING g > 0 ORDER BY g DESC LIMIT 3""", (team_id, season)).fetchall()
    return {"druzyna": _team_name(conn, team_id), "mecze": mecze, "punkty": punkty,
            "bramki": f"{strzelone}:{stracone}",
            "najlepsi_strzelcy_sezonu": [{"zawodnik": s["name"], "gole": s["g"], "minuty": s["m"]} for s in strzelcy]}


def analiza_meczu(gospodarz: str, gosc: str) -> dict:
    """Analiza nadchodzącego meczu: prawdopodobieństwa, najlepsze kursy, EV, kurs minimalny,
    trendy (H2H z 4 ostatnich meczów, forma z 3 ostatnich, co się powtarza) i czy jest oficjalny typ.

    Args:
        gospodarz: drużyna grająca u siebie, np. "Legia Warszawa"
        gosc: drużyna na wyjeździe, np. "Raków"
    """
    conn = _conn()
    try:
        home_id, away_id = teams.resolve(gospodarz), teams.resolve(gosc)
    except KeyError as e:
        return {"blad": str(e)}
    match = conn.execute(
        """SELECT * FROM match WHERE home_id = ? AND away_id = ? AND status = 'scheduled'
           ORDER BY kickoff_utc LIMIT 1""", (home_id, away_id)).fetchone()
    if match is None:
        return {"blad": "Nie znalazłem nadchodzącego meczu tych drużyn (sprawdź, kto jest gospodarzem – użyj terminarz)."}
    as_of = _now().isoformat(timespec="minutes")
    model = _model(conn, as_of)
    lh, la = model.lambdas(home_id, away_id)
    mat = matrix(lh, la, model.rho)
    quotes = value.latest_quotes(conn, match["id"], as_of, 24 * 60)

    rynki = []
    for code, label in MARKETS:
        p_model = market_probs(mat, code).win
        probs = value._final_probability(code, mat, quotes, config.MODEL["blend_w"]) if quotes else None
        p, zrodlo = (probs[0], "model + rynek (Pinnacle)") if probs else (p_model, "tylko model – brak kursów rynku")
        kurs_min = value.minimum_odds(p)
        best = value.best_price(quotes.get(code, []))
        if best is None:
            ocena = f"brak naszego kursu – warto tylko przy kursie co najmniej {kurs_min} u Twojego bukmachera"
        elif best.odds >= kurs_min:
            ocena = f"kurs {best.odds} ({best.bookmaker}) jest powyżej minimalnego {kurs_min} – jest wartość"
        else:
            ocena = f"najlepszy kurs {best.odds} ({best.bookmaker}) jest poniżej minimalnego {kurs_min} – brak wartości"
        rynki.append({
            "zdarzenie": label, "p": round(p, 3), "p_model": round(p_model, 3), "zrodlo_p": zrodlo,
            "kurs_minimalny": kurs_min, "najlepszy_kurs": best.odds if best else None,
            "ev": round(odds_math.expected_value(p, best.odds), 3) if best else None, "ocena": ocena,
        })
    best_pick = value.choose(value.candidates(mat, quotes))
    return {
        "mecz": f"{_team_name(conn, home_id)} – {_team_name(conn, away_id)}",
        "termin": _local(match["kickoff_utc"]),
        "oczekiwane_gole_modelu": {"gospodarz": round(lh, 2), "gosc": round(la, 2)},
        "rynki": rynki,
        "trendy": trends.match_trends(conn, home_id, away_id, match["kickoff_utc"]),
        "newsy": {"gospodarz": _facts(conn, home_id, as_of, 3), "gosc": _facts(conn, away_id, as_of, 3)},
        "typ": None if best_pick is None else {
            "zdarzenie": best_pick.market, "kurs": best_pick.odds, "bukmacher": best_pick.bookmaker,
            "p": round(best_pick.p, 3), "ev": round(best_pick.ev, 3)},
        "reguly_typu": f"oficjalny typ tylko gdy p ≥ {config.RULES['p_min']}, EV ≥ {config.RULES['ev_min']:.0%}, "
                       f"kurs {config.RULES['odds_min']}–{config.RULES['odds_max']}",
    }


def kartki(gospodarz: str, gosc: str, sedzia: str = "") -> dict:
    """Prognoza liczby kartek w meczu (żółte i czerwone łącznie) i kurs minimalny na rynki „powyżej/poniżej X,5 kartki”.
    Nie mamy kursów bukmacherów na kartki – użytkownik porównuje kurs minimalny z ofertą swojego bukmachera.

    Args:
        gospodarz: drużyna grająca u siebie, np. "Lech Poznań"
        gosc: drużyna na wyjeździe, np. "Legia"
        sedzia: imię i nazwisko sędziego, jeśli znane (obsada jest ogłaszana ok. 2 dni przed meczem); puste = nieznany
    """
    from typerai.model import cards

    conn = _conn()
    try:
        home_id, away_id = teams.resolve(gospodarz), teams.resolve(gosc)
    except KeyError as e:
        return {"blad": str(e)}
    referee = sedzia.strip() or None
    if referee is None:
        row = conn.execute("""SELECT referee FROM match WHERE home_id = ? AND away_id = ? AND status = 'scheduled'
                              ORDER BY kickoff_utc LIMIT 1""", (home_id, away_id)).fetchone()
        referee = row[0] if row and row[0] else None
    pred = cards.predict(conn, home_id, away_id, referee)
    rynki = []
    for line, p_over in pred["linie"].items():
        rynki.append({"linia": f"{line:g}".replace(".", ","), "p_powyzej": round(p_over, 3),
                      "kurs_minimalny_powyzej": value.minimum_odds(p_over), "p_ponizej": round(1 - p_over, 3),
                      "kurs_minimalny_ponizej": value.minimum_odds(1 - p_over)})
    return {"mecz": f"{_team_name(conn, home_id)} – {_team_name(conn, away_id)}",
            "oczekiwane_kartki": round(pred["oczekiwane"], 2),
            "oczekiwane_kartki_druzyn": {"gospodarz": round(pred["druzyny"]["gospodarz"], 2),
                                         "gosc": round(pred["druzyny"]["gosc"], 2)},
            "sedzia": referee if pred["sedzia_znany"] else "nieznany – prognoza bez efektu sędziego",
            "rynki": rynki,
            "uwaga": "Brak kursów bukmacherów na kartki: warto tylko, jeśli Twój bukmacher daje co najmniej kurs minimalny. "
                     "Model: regresja ujemna dwumianowa (forma kartkowa drużyn, styl rywala, sędzia), walidacja na 9 sezonach."}


CATEGORY_PL = {"injury": "kontuzja", "suspension": "zawieszenie", "return": "powrót do składu",
               "coach_change": "zmiana trenera", "club_crisis": "kryzys w klubie", "fatigue_schedule": "zmęczenie, terminarz",
               "motivation_context": "stawka meczu", "match_conditions": "warunki meczu"}
STATUS_PL = {"out": "nie zagra", "doubtful": "niepewny występ", "available": "dostępny"}
CERTAINTY_PL = {"official": "oficjalne", "reported": "doniesienia mediów", "speculation": "spekulacja"}


def _facts(conn, team_id: str, as_of: str, limit: int = 5) -> list[dict]:
    """Aktywne fakty z newsów o drużynie (docs/05, 5.6), od największego wpływu."""
    from typerai.news import extract

    return [{"kategoria": CATEGORY_PL.get(f["category"], f["category"]), "zawodnik": f["player"],
             "status": STATUS_PL.get(f["status"]), "wplyw_0_4": f["impact"],
             "pewnosc": CERTAINTY_PL.get(f["certainty"], f["certainty"]), "od": _local(f["valid_from"]),
             "zrodlo": f["title"], "url": f["url"],
             "typ_zrodla": "ręczne potwierdzenie" if f["source"] == "manual" else "artykuł"}
            for f in extract.active_facts(conn, team_id, as_of)[:limit]]


def newsy(druzyna: str, dni: int = 7) -> dict:
    """Aktualne informacje z newsów o drużynie: kontuzje, zawieszenia, powroty, zmiana trenera, kryzys w klubie
    (fakty wyciągnięte z artykułów, z oceną pewności i źródłem) oraz tytuły ostatnich artykułów o drużynie.

    Args:
        druzyna: nazwa drużyny, np. "Lech Poznań", "Legia", "Kolejorz"
        dni: z ilu ostatnich dni pokazać artykuły (domyślnie 7)
    """
    from typerai.collectors.news import TEAM_PATTERNS

    conn = _conn()
    try:
        team_id = teams.resolve(druzyna)
    except KeyError:
        return {"blad": f"Nie znam drużyny '{druzyna}'", "podobne": teams.suggest(druzyna)}
    now = _now()
    since = (now - timedelta(days=dni)).isoformat(timespec="minutes")
    pattern = TEAM_PATTERNS.get(team_id)
    artykuly = [{"tytul": r["title"], "zrodlo": r["source"], "data": _local(r["published_at"]), "url": r["url"]}
                for r in conn.execute(
                    """SELECT title, source, published_at, url FROM news_article
                       WHERE published_at >= ? AND duplicate_of IS NULL ORDER BY published_at DESC""", (since,))
                if pattern and pattern.search(r["title"])][:8]
    return {"druzyna": _team_name(conn, team_id), "fakty": _facts(conn, team_id, now.isoformat(timespec="minutes")),
            "artykuly": artykuly,
            "uwaga": "Fakty z newsów to kontekst: nie zmieniają prawdopodobieństw modelu ani typów."}


def przelicz_kurs(kursy: list[float]) -> dict:
    """Przelicza kursy jednego rynku (np. 1, X, 2) na prawdopodobieństwa i marżę bukmachera.

    Args:
        kursy: kursy wszystkich wyników rynku, np. [2.10, 3.40, 3.60]; dla jednego kursu tylko prawdopodobieństwo implikowane
    """
    if len(kursy) == 1:
        return {"prawdopodobienstwo_implikowane": round(1 / kursy[0], 4)}
    return {
        "marza": round(odds_math.margin(kursy), 4),
        "bez_marzy_proporcjonalnie": [round(p, 4) for p in odds_math.proportional(kursy)],
        "bez_marzy_shin": [round(p, 4) for p in odds_math.shin(kursy)],
    }


def typy() -> dict:
    """Zwraca typy wydane przez typera (wstępne, potwierdzone, anulowane) i wynik oficjalny."""
    conn = _conn()
    rows = conn.execute(
        """SELECT p.*, m.kickoff_utc, m.home_id, m.away_id FROM pick p JOIN match m ON m.id = p.match_id
           ORDER BY m.kickoff_utc DESC LIMIT 20""").fetchall()
    lista = [{"mecz": f"{_team_name(conn, r['home_id'])} – {_team_name(conn, r['away_id'])}",
              "termin": _local(r["kickoff_utc"]), "zdarzenie": r["market"], "status": r["status"],
              "kurs": r["odds_stage2"] or r["odds_stage1"], "wynik": r["outcome"]} for r in rows]
    return {"typy": lista, "liczba": len(lista)}


DOC_TYPES = {"regulamin": ["regulamin"], "slownik": ["slownik"], "wszystko": ["regulamin", "slownik"]}
# Numeracja fragmentów jest ciągła w ramach jednej odpowiedzi czatu (cli.answer_question ją zeruje):
# przy dwóch wyszukiwaniach drugie zaczyna od kolejnego numeru, więc [n] zawsze wskazuje jeden fragment.
_doc_numbers = {"last": 0}


def reset_doc_numbers() -> None:
    _doc_numbers["last"] = 0


def szukaj_w_dokumentach(zapytanie: str, typ: str = "wszystko") -> dict:
    """Wyszukuje fragmenty regulaminów bukmacherów i słownika pojęć. Używaj przy pytaniach o zasady zakładów
    (np. co z zakładem, gdy mecz przerwano lub przełożono, walkower, zwrot stawki, dogrywka, AKO z anulowanym
    zdarzeniem) i o znaczenie pojęć (np. EV, CLV, marża, handicap). Odpowiadaj wyłącznie na podstawie
    zwróconych fragmentów i powołuj się na nie numerami [n].

    Args:
        zapytanie: pytanie lub słowa kluczowe po polsku, np. "mecz przerwany po rozpoczęciu"
        typ: "regulamin" (zasady bukmacherów), "slownik" (pojęcia) albo "wszystko" (domyślnie)
    """
    from typerai.rag.search import get_retriever

    kinds = DOC_TYPES.get(typ, DOC_TYPES["wszystko"])
    retriever = get_retriever()
    hits = retriever.search(zapytanie, kinds)
    first = _doc_numbers["last"] + 1
    _doc_numbers["last"] += len(hits)
    out = {"zapytanie": zapytanie, "tryb_wyszukiwania": retriever.mode,
           "fragmenty": [{"nr": i, "dokument": h.chunk.title, "sekcja": h.chunk.section, "tekst": h.chunk.text,
                          "zrodlo": h.chunk.source, "url": h.chunk.url, "stan_na": h.chunk.as_of}
                         for i, h in enumerate(hits, start=first)],
           "zasada": "Odpowiedz tylko na podstawie fragmentów, z numerem [n] przy każdej informacji. "
                     "Jeśli fragmenty nie odpowiadają na pytanie, powiedz wprost, że nie znalazłeś informacji."}
    if "regulamin" in kinds and not any(c.kind == "regulamin" for c in retriever.chunks):
        out["uwaga"] = "W korpusie nie ma jeszcze żadnego regulaminu bukmachera – nie odpowiadaj o zasadach zakładów z pamięci."
    return out


TOOLS = [terminarz, forma_druzyny, analiza_meczu, kartki, newsy, przelicz_kurs, typy, szukaj_w_dokumentach]
