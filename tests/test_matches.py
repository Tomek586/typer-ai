import pytest

from typerai import db, matches
from typerai.betting import settle


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init_db(c)
    return c


def statuses(conn):
    return dict(conn.execute("SELECT id, status FROM match").fetchall())


def add_pick(conn, match_id, status):
    pred = conn.execute("""INSERT INTO prediction (match_id, stage, model_version, config_hash, as_of, created_at, features,
                           probabilities) VALUES (?, '1', 'v', 'h', 'x', 'x', '{}', '{}')""", (match_id,)).lastrowid
    return conn.execute("""INSERT INTO pick (prediction_id, match_id, market, bookmaker, p_model, ev, status)
                           VALUES (?, ?, '1X2:1', 'b', 0.5, 0.1, ?)""", (pred, match_id, status)).lastrowid


def test_match_moved_by_more_than_window_closes_old_date_and_its_picks(conn):
    old = matches.upsert_scheduled(conn, "piast", "zaglebie-lubin", "2026-12-12T17:00+00:00")
    official, shadow = add_pick(conn, old, "WSTEPNY"), add_pick(conn, old, "CIEN")
    new = matches.upsert_scheduled(conn, "piast", "zaglebie-lubin", "2026-12-14T18:00+00:00")    # 49 h później
    assert statuses(conn) == {old: "postponed", new: "scheduled"}
    picks = dict(conn.execute("SELECT id, status FROM pick").fetchall())
    assert picks == {official: "ANULOWANY", shadow: "CIEN_ANULOWANY"}


def test_small_shift_keeps_one_match(conn):
    first = matches.upsert_scheduled(conn, "piast", "zaglebie-lubin", "2026-12-12T17:00+00:00")
    assert matches.upsert_scheduled(conn, "piast", "zaglebie-lubin", "2026-12-13T17:00+00:00") == first
    assert statuses(conn) == {first: "scheduled"}


def test_return_match_and_other_season_are_not_postponed(conn):
    ids = [matches.upsert_scheduled(conn, *m) for m in [
        ("piast", "zaglebie-lubin", "2026-12-12T17:00+00:00"), ("zaglebie-lubin", "piast", "2027-04-10T17:00+00:00"),
        ("piast", "zaglebie-lubin", "2027-09-12T17:00+00:00")]]
    assert statuses(conn) == {i: "scheduled" for i in ids}


def test_settlement_closes_old_date_left_after_result_import(conn):
    old = matches.upsert_scheduled(conn, "piast", "zaglebie-lubin", "2026-12-12T17:00+00:00")
    played = conn.execute("""INSERT INTO match (season, kickoff_utc, home_id, away_id, hg, ag, status) VALUES
                             ('2026/27', '2026-12-16T18:00+00:00', 'piast', 'zaglebie-lubin', 3, 1, 'finished')""").lastrowid
    settle.settle_picks(conn)
    assert statuses(conn) == {old: "postponed", played: "finished"}
