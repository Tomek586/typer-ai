import shutil
from pathlib import Path

import pytest

from typerai import config
from typerai.chat import cli, tools
from typerai.rag import corpus, search

FIXTURE = Path(__file__).parent / "fixtures" / "rag" / "regulamin_testowy.md"


@pytest.fixture
def rag_dir(tmp_path, monkeypatch):
    """Korpus z jednym fikcyjnym regulaminem, bez indeksu wektorowego."""
    (tmp_path / "regulaminy").mkdir()
    shutil.copy(FIXTURE, tmp_path / "regulaminy" / FIXTURE.name)
    monkeypatch.setitem(config.RAG, "corpus_dir", tmp_path)
    monkeypatch.setitem(config.RAG, "vectors", False)
    search._cache.clear()
    yield tmp_path
    search._cache.clear()


def test_chunking_one_paragraph_per_chunk():
    chunks = corpus.chunk_markdown(FIXTURE.read_text(encoding="utf-8"), "test")
    assert [c.section for c in chunks] == ["", "§ 1. Definicje", "§ 7. Mecz przerwany", "§ 8. Walkower"]
    c = chunks[2]
    assert c.title == "Regulamin testowy (fikcyjny bukmacher)" and c.source == "Bukmacher Testowy"
    assert c.url == "https://example.org/regulamin.pdf" and c.as_of == "2026-12-06"
    assert c.text.startswith("1. Jeżeli mecz") and "2. Zakłady rozstrzygnięte" in c.text
    assert "§ 7. Mecz przerwany" in c.indexed_text


def test_long_paragraph_split_at_points_not_inside():
    points = "\n".join(f"{i}. " + "słowo " * 30 for i in range(1, 6))
    chunks = corpus.chunk_markdown(f"# Doc\n\n## § 2. Długi\n{points}\n", "d", max_chars=400)
    assert len(chunks) > 1 and all(c.section == "§ 2. Długi" for c in chunks)
    assert all(c.text.lstrip()[0].isdigit() for c in chunks)          # każdy fragment zaczyna się od punktu
    assert "".join(c.text for c in chunks).count("słowo") == 150      # nic nie zginęło


def test_glossary_one_term_per_chunk():
    chunks = corpus.load_glossary()
    terms = {c.section for c in chunks}
    assert "CLV (closing line value)" in terms and len(chunks) >= 30
    ev = next(c for c in chunks if c.section.startswith("EV"))
    assert "p · kurs − 1" in ev.text and "`" not in ev.text


def test_polish_tokenizer_merges_inflections_and_missing_diacritics():
    assert len({search.tokenize(w)[0] for w in ("przerwany", "przerwania", "przerwano")}) == 1
    assert search.tokenize("zakład") == search.tokenize("zaklad") == search.tokenize("zakładu")
    assert search.tokenize("meczu") == search.tokenize("meczów") == ["mecz"]
    assert search.tokenize("czy to jest w") == []


def test_rrf_rewards_agreement():
    scores = search.rrf([["a", "b", "c"], ["b", "a"]], k=60)
    assert scores["a"] == scores["b"] > scores["c"]


def test_bm25_finds_interrupted_match_rule():
    chunks = corpus.chunk_markdown(FIXTURE.read_text(encoding="utf-8"), "test")
    r = search.Retriever(chunks)
    assert r.mode == "bm25"
    assert r.search("Co się dzieje z zakładem, gdy mecz przerwano?")[0].chunk.section == "§ 7. Mecz przerwany"
    assert r.search("walkower zaklad")[0].chunk.section == "§ 8. Walkower"
    assert r.search("Legia Lech prognoza") == []


def test_hybrid_fuses_vector_ranking():
    chunks = corpus.chunk_markdown(FIXTURE.read_text(encoding="utf-8"), "test") + corpus.load_glossary()

    class Store:  # wektorowo „najbliższy” jest słownik, którego BM25 nie znajdzie
        def query(self, text, kinds, n):
            return [c.id for c in chunks if c.kind in kinds and c.section.startswith("Value")]

    r = search.Retriever(chunks, Store())
    hits = r.search("mecz przerwany", ["regulamin", "slownik"], k=5)
    assert "hybryda" in r.mode
    assert hits[0].chunk.section in ("§ 7. Mecz przerwany", "Value")
    assert any(h.chunk.section.startswith("Value") and h.ranks == {"wektor": 1} for h in hits)
    assert all(h.chunk.kind == "regulamin" for h in r.search("mecz przerwany", ["regulamin"]))


def test_chroma_index_roundtrip(tmp_path):
    pytest.importorskip("chromadb")
    chunks = corpus.chunk_markdown(FIXTURE.read_text(encoding="utf-8"), "test")

    def fake_embedder(texts, query):  # 3 wymiary: czy tekst mówi o przerwaniu, walkowerze, definicjach
        return [[float("przerw" in t.lower()), float("walkower" in t.lower()), float("definic" in t.lower()) + 0.01]
                for t in texts]

    search.build_index(chunks, fake_embedder, tmp_path, model_name="fake")
    store, status = search.open_store(chunks, tmp_path, fake_embedder, model_name="fake")
    assert status == "ok"
    assert store.query("walkower", ["regulamin"], 1) == [chunks[3].id]
    changed = chunks[:-1]
    assert search.open_store(changed, tmp_path, fake_embedder, model_name="fake")[0] is None


def test_tool_returns_numbered_fragments_with_source(rag_dir):
    r = tools.szukaj_w_dokumentach("mecz przerwany", "regulamin")
    assert r["tryb_wyszukiwania"] == "bm25" and "uwaga" not in r
    first = r["fragmenty"][0]
    assert first["nr"] == 1 and first["sekcja"] == "§ 7. Mecz przerwany"
    assert first["zrodlo"] == "Bukmacher Testowy" and first["url"].startswith("https://")


def test_tool_warns_when_no_regulations(rag_dir):
    (rag_dir / "regulaminy" / FIXTURE.name).unlink()
    search._cache.clear()
    r = tools.szukaj_w_dokumentach("mecz przerwany", "regulamin")
    assert r["fragmenty"] == [] and "nie ma jeszcze" in r["uwaga"]
    assert tools.szukaj_w_dokumentach("closing line value", "slownik")["fragmenty"][0]["sekcja"].startswith("CLV")


class _Session:
    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def send(self, q):
        self.sent.append(q)
        return self.replies.pop(0)


def _search_turn(rag_dir, session, question="Co z zakładem, gdy mecz przerwano?"):
    original = session.send

    def send(q):  # pierwsza odpowiedź modelu poprzedzona wywołaniem narzędzia, jak w Gemini
        if not session.sent:
            cli._traced(tools.szukaj_w_dokumentach)(zapytanie="mecz przerwany", typ="regulamin")
        return original(q)

    session.send = send
    return cli.answer_question(session, question)


def test_g6_requests_citations_and_appends_sources(rag_dir, monkeypatch):
    monkeypatch.setattr(cli, "ECHO", False)
    session = _Session(["Zakłady są anulowane.", "Według Bukmachera Testowego zakłady są anulowane [1]."])
    answer = _search_turn(rag_dir, session)
    assert session.sent[1] == cli.SOURCES_CORRECTION and cli.LAST_CHECK["zrodla_poprawka"]
    assert "Źródła:\n[1] Regulamin testowy (fikcyjny bukmacher) – § 7. Mecz przerwany (stan na 2026-12-06): " \
           "https://example.org/regulamin.pdf" in answer


def test_g6_no_correction_when_cited(rag_dir, monkeypatch):
    monkeypatch.setattr(cli, "ECHO", False)
    session = _Session(["Zakłady są anulowane po 48 godzinach [1]."])
    answer = _search_turn(rag_dir, session)
    assert len(session.sent) == 1 and answer.count("[1]") == 2


def test_sources_list_ignores_unknown_numbers():
    assert cli.sources_list("Bez źródeł [7].", {1: {}}) == ""
