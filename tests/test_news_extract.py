import json
from types import SimpleNamespace

import pytest

from typerai import db
from typerai.decision import engine
from typerai.decision.engine import Answer, Question
from typerai.news import extract

PUBLISHED = "2026-11-20T10:00+00:00"
NOW = __import__("datetime").datetime(2026, 11, 21, 12, 0, tzinfo=__import__("datetime").timezone.utc)


# ------------------------------------------------------------------ silnik decyzyjny

def test_to_answer_normalizes_and_computes_confidence():
    choice = Question("choice", "?", {"a": "A", "b": "B", "c": "C"})
    a = engine.to_answer(choice, {"a": 2, "b": 1, "c": 1, "x": 5})          # nieznana opcja pominięta
    assert a.value == "a" and a.probabilities["a"] == pytest.approx(0.5)
    assert a.confidence == pytest.approx((0.5 - 1 / 3) / (1 - 1 / 3))
    noul = engine.to_answer(Question("noul", "?"), {"yes": 0.8, "no": 0.2})
    assert noul.value == pytest.approx(0.8)
    score = engine.to_answer(Question("score", "?", ["0", "1", "2"]), {"1": 0.5, "2": 0.5})
    assert score.value == pytest.approx(1.5)
    empty = engine.to_answer(choice, None)                                  # brak odpowiedzi = rozkład równomierny
    assert empty.confidence == pytest.approx(0.0)


def test_llm_engine_parses_json_and_logs(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.init_db(conn)
    reply = json.dumps({"q1": {"yes": 0.9, "no": 0.1}})
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text=reply)))
    e = engine.LLMEngine(client=client, models=["m1"], log=conn)
    answers = e.ask("test", {"x": 1}, {"q1": Question("noul", "?")}, ref=("article", 7))
    assert answers["q1"].value == pytest.approx(0.9)
    row = conn.execute("SELECT purpose, engine, model, ref_id FROM decision_log").fetchone()
    assert tuple(row) == ("test", "llm-gemini", "m1", 7)


# ------------------------------------------------------------------ fakty z newsów

def ans(value, confidence=1.0, type_="choice"):
    return Answer(type_, value, {}, confidence)


def answers_for(team, category, players=(), about=0.9, cat_conf=0.9, certainty="reported"):
    a = {f"about_{team}": ans(about, type_="noul"), f"{team}__category": ans(category, cat_conf),
         f"{team}__impact": ans(3.0, type_="score"), f"{team}__direction": ans("weakens"),
         f"{team}__certainty": ans(certainty)}
    squad = [(11, "Mikael Ishak"), (12, "Bramkarz")]
    for pid, _ in squad:
        hit = dict(players).get(pid)
        a[f"p_{pid}"] = ans(0.9 if hit else 0.1, type_="noul")
        a[f"status_{pid}"] = ans(hit or "available", 0.8)
    return a, {team: squad}


def test_interpret_applies_thresholds():
    a, squads = answers_for("lech", "injury", players=[(11, "out")])
    facts = extract.interpret(a, {"lech": "Lech Poznań"}, squads)
    assert [(f["player_id"], f["status"], f["category"]) for f in facts] == [(11, "out", "injury")]
    a, squads = answers_for("lech", "injury", about=0.4)                        # artykuł nie dotyczy drużyny
    assert extract.interpret(a, {"lech": "Lech"}, squads) == []
    a, squads = answers_for("lech", "injury", cat_conf=0.2)                     # niepewna kategoria → other → brak faktu
    assert extract.interpret(a, {"lech": "Lech"}, squads) == []
    a, squads = answers_for("lech", "coach_change")
    facts = extract.interpret(a, {"lech": "Lech"}, squads)
    assert facts[0]["player_id"] is None and facts[0]["category"] == "coach_change"


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init_db(c)
    c.execute("INSERT INTO player (id, team_id, name, position) VALUES (11, 'lech', 'Mikael Ishak', 'F')")
    c.execute("""INSERT INTO match (season, kickoff_utc, home_id, away_id, status)
                 VALUES ('2026/27', '2026-11-23T17:30+00:00', 'lech', 'legia', 'scheduled')""")
    for i, title in enumerate(["Ishak kontuzjowany", "Ishak jednak zagra"], 1):
        c.execute("""INSERT INTO news_article (id, url, source, reliability, published_at, fetched_at, title, text)
                     VALUES (?, ?, 'a', 'medialne', ?, ?, ?, 'tekst')""", (i, f"https://a.pl/{i}", PUBLISHED, PUBLISHED, title))
    return c


def fact(category="injury", status="out", certainty="reported", player=11):
    return {"team_id": "lech", "player_id": player, "category": category, "status": status, "impact": 3.0,
            "direction": "weakens", "certainty": certainty}


def test_validity_by_category(conn):
    assert extract.valid_until(conn, "lech", "injury", PUBLISHED) == "2026-12-04T10:00+00:00"        # 14 dni
    assert extract.valid_until(conn, "lech", "suspension", PUBLISHED) == "2026-11-23T20:30+00:00"    # do meczu + 3 h
    assert extract.valid_until(conn, "lech", "transfer", PUBLISHED) is None


def test_newer_fact_supersedes_older_unless_older_is_more_certain(conn):
    first = extract.save_fact(conn, fact(), 1, PUBLISHED)
    second = extract.save_fact(conn, fact(status="doubtful"), 2, "2026-11-21T10:00+00:00")
    rows = dict(conn.execute("SELECT id, superseded_by FROM news_fact").fetchall())
    assert rows == {first: second, second: None}
    official = extract.save_fact(conn, fact(status="out", certainty="official"), 1, "2026-11-21T11:00+00:00")
    rumour = extract.save_fact(conn, fact(status="available", certainty="speculation"), 2, "2026-11-21T12:00+00:00")
    rows = dict(conn.execute("SELECT id, superseded_by FROM news_fact").fetchall())
    assert rows[rumour] == official and rows[official] is None          # plotka nie zastępuje oficjalnej informacji
    active = extract.active_facts(conn, "lech", "2026-11-22T00:00+00:00")
    assert [(f["player"], f["status"]) for f in active] == [("Mikael Ishak", "out")]


class FakeEngine:
    def __init__(self):
        self.calls = []

    def ask(self, purpose, state, questions, ref=None):
        self.calls.append(ref)
        out = {k: Answer(q.type, q.options()[0] if q.type == "choice" else 0.1, {}, 1.0) for k, q in questions.items()}
        out["about_lech"] = Answer("noul", 0.95, {}, 1.0)
        out["lech__category"] = Answer("choice", "coach_change", {}, 1.0)
        out["lech__certainty"] = Answer("choice", "speculation", {}, 1.0)
        return out


def test_process_classifies_once_and_confirms_duplicates(conn):
    conn.execute("UPDATE news_article SET title = 'Lech: trener do zwolnienia?' WHERE id = 1")
    conn.execute("""INSERT INTO news_article (id, url, source, reliability, published_at, fetched_at, title, text, duplicate_of)
                    VALUES (3, 'https://b.pl/3', 'b', 'medialne', ?, ?, 'Lech: trener do zwolnienia', 'tekst', 1)""",
                 (PUBLISHED, PUBLISHED))
    conn.execute("UPDATE news_article SET title = 'Tenis: finał' WHERE id = 2")
    e = FakeEngine()
    stats = extract.process(conn, e, limit=10, now=NOW)
    counts = {k: stats[k] for k in ("artykulow", "duplikatow", "bez_druzyny", "faktow")}
    assert counts == {"artykulow": 3, "duplikatow": 1, "bez_druzyny": 1, "faktow": 1}
    assert e.calls == [("article", 1)]                                  # duplikat i artykuł bez drużyny bez zapytania
    assert conn.execute("SELECT certainty FROM news_fact").fetchone()[0] == "reported"   # podniesione przez duplikat
    assert extract.process(conn, e, limit=10, now=NOW)["artykulow"] == 0          # każdy artykuł tylko raz


class OverloadedEngine:
    log = None

    def ask(self, *args, **kwargs):
        raise RuntimeError("503 UNAVAILABLE")


def test_process_stops_quietly_when_engine_is_unavailable(conn):
    conn.execute("UPDATE news_article SET title = 'Lech: trener do zwolnienia?'")
    stats = extract.process(conn, OverloadedEngine(), limit=10, now=NOW)
    assert stats["artykulow"] == 0 and "503" in stats["przerwano"]
    assert len(extract.pending(conn, 10)) == 2                         # artykuły czekają na następny przebieg


def test_news_tool_and_report_show_active_facts(conn, monkeypatch, tmp_path):
    from typerai import report
    from typerai.chat import tools

    extract.save_fact(conn, fact(category="coach_change", status=None, player=None, certainty="official"), 1, PUBLISHED)
    conn.execute("UPDATE news_article SET title = 'Lech: nowy trener', published_at = '2026-11-20T09:00+00:00' WHERE id = 1")
    conn.commit()
    monkeypatch.setattr(tools, "_conn", lambda: conn)
    monkeypatch.setattr(tools, "_now", lambda: extract.datetime(2026, 11, 21, 12, 0, tzinfo=extract.timezone.utc))
    out = tools.newsy("Lech Poznań")
    assert out["fakty"][0]["kategoria"] == "zmiana trenera" and out["fakty"][0]["pewnosc"] == "oficjalne"
    assert [a["tytul"] for a in out["artykuly"]] == ["Lech: nowy trener"]
    now = extract.datetime(2026, 11, 21, 12, 0, tzinfo=extract.timezone.utc)
    facts = report.news_facts(conn, now)
    assert facts[0]["kategoria"] == "zmiana trenera" and facts[0]["pewność"] == "oficjalne"
    statuses = {a["tytuł"]: a["status"] for a in report.news_articles(conn, now=now)}
    assert statuses["Lech: nowy trener"] == "czeka na klasyfikację"


def test_manual_fact_is_visible_and_can_be_withdrawn(conn):
    from typerai.chat import tools
    from typerai.news import manual

    now = extract.datetime(2026, 11, 21, 12, 0, tzinfo=extract.timezone.utc)
    fid = manual.add(conn, "lech", "injury", "@dziennikarz: Ishak nie zagra z Legią", player_id=11,
                     certainty="reported", source_url="https://x.com/d/1", now=now)
    row = conn.execute("SELECT source, status, article_id, note, valid_until FROM news_fact WHERE id = ?", (fid,)).fetchone()
    assert tuple(row) == ("manual", "out", None, "@dziennikarz: Ishak nie zagra z Legią", "2026-12-05T12:00+00:00")
    active = extract.active_facts(conn, "lech", "2026-11-22T00:00+00:00")
    assert active[0]["title"].startswith("@dziennikarz") and active[0]["url"] == "https://x.com/d/1"
    assert active[0]["source"] == "manual"
    manual.withdraw(conn, fid, now=extract.datetime(2026, 11, 21, 13, 0, tzinfo=extract.timezone.utc))
    assert extract.active_facts(conn, "lech", "2026-11-22T00:00+00:00") == []
    with pytest.raises(ValueError):
        manual.add(conn, "lech", "injury", "   ")
    with pytest.raises(ValueError):
        manual.add(conn, "lech", "transfer", "nowy napastnik")


def test_facts_readable_on_database_without_manual_columns(conn):
    from typerai import report

    extract.save_fact(conn, fact(category="coach_change", status=None, player=None), 1, PUBLISHED)
    for col in ("note", "source_url", "created_at"):          # stara kopia bazy (np. laptop) bez nowych kolumn
        conn.execute(f"ALTER TABLE news_fact DROP COLUMN {col}")
    assert extract.active_facts(conn, "lech", "2026-11-21T00:00+00:00")[0]["title"] == "Ishak kontuzjowany"
    now = extract.datetime(2026, 11, 21, 12, 0, tzinfo=extract.timezone.utc)
    assert report.news_facts(conn, now)[0]["kategoria"] == "zmiana trenera"



def test_old_articles_are_skipped_without_llm(conn):
    e = FakeEngine()
    later = extract.datetime(2026, 12, 9, 12, 0, tzinfo=extract.timezone.utc)
    stats = extract.process(conn, e, limit=10, now=later)
    assert stats["pominietych_starych"] == 2 and e.calls == []
    assert extract.pending(conn, 10) == []


def test_daily_llm_budget_stops_classification(conn, monkeypatch):
    monkeypatch.setitem(extract.config.NEWS, "daily_llm_budget", 1)
    conn.execute("""INSERT INTO decision_log (purpose, engine, model, ref_type, ref_id, state, questions, answers, created_at)
                    VALUES ('news_classify', 'llm-gemini', 'm', 'article', 99, '{}', '{}', '{}', '2026-11-21T11:00:00+00:00')""")
    conn.execute("UPDATE news_article SET title = 'Lech: trener do zwolnienia?'")
    e = FakeEngine()
    stats = extract.process(conn, e, limit=10, now=NOW)
    assert stats["budzet_pozostaly"] == 0 and "budżet" in stats["przerwano"] and e.calls == []
    # następnego dnia budżet znów jest dostępny
    next_day = extract.datetime(2026, 11, 21, 23, 30, tzinfo=extract.timezone.utc)   # 0:30 czasu polskiego 22.11
    assert extract.llm_used_today(conn, next_day) == 0
