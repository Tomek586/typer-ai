from datetime import datetime, timedelta, timezone

import pytest

from typerai import db, report

NOW = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)      # 19:00 czasu polskiego


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init_db(c)
    return c


def run(conn, job, when, status="ok"):
    conn.execute("INSERT INTO job_run (job, started_at, status) VALUES (?, ?, ?)",
                 (job, when.isoformat(timespec="minutes"), status))


def test_downtime_and_missed_stage2(conn):
    # etap 2 co 10 min do 12:00, potem przerwa do 16:00 (komputer uśpiony), dalej znowu co 10 min
    t = NOW - timedelta(hours=10)
    while t <= NOW:
        if not (NOW - timedelta(hours=6) < t < NOW - timedelta(hours=2)):
            run(conn, "stage2", t)
        t += timedelta(minutes=10)
    for ko in (NOW - timedelta(hours=4), NOW - timedelta(hours=1)):    # pierwszy mecz w przerwie, drugi nie
        conn.execute("""INSERT INTO match (season, kickoff_utc, home_id, away_id, status)
                        VALUES ('2026/27', ?, 'lech', 'legia', 'finished')""", (ko.isoformat(timespec="minutes"),))
    gaps = report.downtime(conn, days=1, now=NOW)
    assert len(gaps) == 1 and gaps[0]["godzin"] == pytest.approx(4.0, abs=0.2)
    missed = report.missed_stage2(conn, days=1, now=NOW)
    assert [m["termin"] for m in missed] == [report.local_time((NOW - timedelta(hours=4)).isoformat())]


def test_job_status_flags_late_jobs(conn):
    run(conn, "stage2", NOW - timedelta(minutes=5))
    run(conn, "stage1", NOW - timedelta(hours=30))
    run(conn, "settle", NOW - timedelta(hours=2), status="error")
    status = {j["zadanie"]: j for j in report.job_status(conn, NOW)}
    assert status["etap 2 (potwierdzenie przed meczem)"]["stan"].startswith("✅")
    assert status["etap 1 (typy wstępne)"]["stan"].startswith("⚠️")
    assert status["rozliczenie"]["stan"].startswith("⚠️") and status["rozliczenie"]["bledy_7_dni"] == 1
    night = datetime(2026, 12, 9, 4, 0, tzinfo=timezone.utc)                 # 5:00 – newsy w nocy nie działają
    assert {j["zadanie"]: j for j in report.job_status(conn, night)}["newsy"]["stan"].startswith("✅")


def test_odds_credits_and_latest_backup(tmp_path):
    log = tmp_path / "scheduler.log"
    log.write_text("Kursy: zapisano 10, pozostało kredytów: 470\nKursy: zapisano 8, pozostało kredytów: 452\n",
                   encoding="utf-8")
    assert report.odds_credits(log) == 452
    assert report.odds_credits(tmp_path / "brak.log") is None
    for day in ("2026-12-08", "2026-12-09"):
        (tmp_path / f"typer_{day}.db").write_bytes(b"x" * 1000)
    newest = report.latest_backup(tmp_path)
    assert newest["data"] == "2026-12-09" and newest["kopii"] == 2
    assert report.latest_backup(tmp_path / "pusty") is None


def test_stage1_is_not_late_during_planned_night_gap(conn):
    run(conn, "stage1", datetime(2026, 12, 19, 17, 0, tzinfo=timezone.utc))                 # 18:00 czasu polskiego
    for hour, late in [(7, False), (9, True)]:                                             # 8:00 i 10:00 następnego dnia
        status = report.job_status(conn, datetime(2026, 12, 20, hour, 40, tzinfo=timezone.utc))
        assert status[0]["stan"].startswith("⚠️") is late
