"""Ręczne etykiety newsów do ewaluacji klasyfikacji (docs/10, B.1).

Etykiety trzymamy w repozytorium (evaluation/datasets/news_labels_<osoba>.jsonl), a nie w bazie: dwie osoby
oznaczają artykuły na różnych komputerach, a kopie bazy są nadpisywane. Artykuł identyfikuje adres URL.
Próbka (evaluation/datasets/news_sample.jsonl) zawiera tylko adres, tytuł, źródło i datę – tekst bierzemy z bazy.
"""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from typerai import config

DATASETS = Path(config.ROOT) / "evaluation" / "datasets"
SAMPLE = DATASETS / "news_sample.jsonl"
CATEGORIES = ["injury", "suspension", "return", "coach_change", "club_crisis", "fatigue_schedule",
              "motivation_context", "match_conditions", "transfer", "other"]
NOT_ABOUT = "nie_dotyczy"


def _key(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()


def llm_labels(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Kategoria z klasyfikacji LLM dla każdej drużyny artykułu: {url: {drużyna: kategoria | nie_dotyczy}}."""
    out: dict[str, dict[str, str]] = {}
    for url, answers in conn.execute(
            """SELECT a.url, d.answers FROM decision_log d JOIN news_article a ON a.id = d.ref_id
               WHERE d.purpose = 'news_classify' AND d.engine != 'none'"""):
        ans = json.loads(answers)
        teams = {k[len("about_"):] for k in ans if k.startswith("about_")}
        out[url] = {t: (ans[f"{t}__category"]["value"] if ans[f"about_{t}"]["value"] >= 0.6 else NOT_ABOUT)
                    for t in teams if f"{t}__category" in ans}
    return out


def build_sample(conn: sqlite3.Connection, n: int = 150) -> list[dict]:
    """Połowa próbki z artykułów, w których LLM znalazł zdarzenie (kontuzja, trener…), połowa z pozostałych –
    losowo, ale powtarzalnie (kolejność według skrótu adresu)."""
    llm = llm_labels(conn)
    rows = {url: (title, source, published) for url, title, source, published in conn.execute(
        "SELECT url, title, source, published_at FROM news_article WHERE duplicate_of IS NULL")}
    candidates = sorted((u for u in llm if u in rows), key=_key)
    events = [u for u in candidates if any(c not in ("other", NOT_ABOUT) for c in llm[u].values())]
    rest = [u for u in candidates if u not in set(events)]
    chosen = events[: n // 2] + rest[: n - min(len(events), n // 2)]
    return [{"url": u, "tytul": rows[u][0], "zrodlo": rows[u][1], "data": rows[u][2]} for u in sorted(chosen, key=_key)]


def write_sample(sample: list[dict]) -> None:
    DATASETS.mkdir(parents=True, exist_ok=True)
    SAMPLE.write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in sample), encoding="utf-8")


def load_sample() -> list[dict]:
    if not SAMPLE.exists():
        return []
    return [json.loads(line) for line in SAMPLE.read_text(encoding="utf-8").splitlines() if line.strip()]


def labels_path(person: str) -> Path:
    return DATASETS / f"news_labels_{person.lower()}.jsonl"


def load_labels(person: str) -> dict[str, dict]:
    """Ostatnia etykieta każdego artykułu (poprawka = nowy wiersz z tym samym adresem)."""
    path = labels_path(person)
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                out[row["url"]] = row
    return out


def save_label(person: str, url: str, teams: dict[str, dict]) -> None:
    """teams: {drużyna: {"kategoria": …, "wplyw": 0–4, "zawodnicy": {player_id: status}}}; brak drużyny = nie dotyczy."""
    row = {"url": url, "osoba": person, "druzyny": teams,
           "czas": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with labels_path(person).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def team_categories(label: dict, teams: set[str]) -> dict[str, str]:
    """Kategoria dla każdej drużyny z `teams`; drużyna nieoznaczona = nie dotyczy."""
    return {t: label["druzyny"][t]["kategoria"] if t in label["druzyny"] else NOT_ABOUT for t in teams}


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    if not a:
        return None
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    labels = set(a) | set(b)
    expected = sum((a.count(c) / n) * (b.count(c) / n) for c in labels)
    return (observed - expected) / (1 - expected) if expected < 1 else 1.0
