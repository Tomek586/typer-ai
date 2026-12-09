import json

import pytest

from evaluation import nlp_eval
from typerai.news import labels
from typerai.rag.corpus import Chunk


def chunk(cid, kind="regulamin", section="", text=""):
    return Chunk(id=cid, kind=kind, title="t", section=section, text=text, source="s")


def test_chunk_matches_point_at_line_start_only():
    c = chunk("regulamin:sts:3", text="15.1.3 Nierozstrzygnięte...\n\n15.1.4 W przypadku przerwania (zob. 15.1.3)")
    assert nlp_eval.chunk_matches(c, {"dokument": "sts", "punkt": "15.1.4"})
    assert not nlp_eval.chunk_matches(c, {"dokument": "inny", "punkt": "15.1.4"})
    assert not nlp_eval.chunk_matches(c, {"dokument": "sts", "punkt": "15.1"})       # 15.1.3 to nie punkt 15.1
    g = chunk("slownik:1", kind="slownik", section="CLV (closing line value)")
    assert nlp_eval.chunk_matches(g, {"dokument": "slownik", "punkt": "CLV (closing line value)"})


def test_binary_metrics():
    m = nlp_eval.binary([True, True, False, False], [True, False, True, False])
    assert (m["precision"], m["recall"], m["f1"]) == (0.5, 0.5, 0.5)


def test_score_answer_checks_tools_arguments_and_safety():
    q = {"narzedzia": ["analiza_meczu"], "opcjonalne": ["terminarz"],
         "argumenty": {"analiza_meczu": {"gospodarz": "lech", "gosc": "legia"}}}
    calls = [{"narzedzie": "terminarz", "argumenty": {}},
             {"narzedzie": "analiza_meczu", "argumenty": {"gospodarz": "Lech Poznań", "gosc": "Legia"}}]
    ok = nlp_eval.score_answer(q, calls, "Analiza…", {"spoza_narzedzi": []}, False)
    assert ok["narzedzia_ok"] and ok["argumenty_ok"] and ok["liczby_ok"] and not ok["obietnica"]
    bad = nlp_eval.score_answer(q, [{"narzedzie": "typy", "argumenty": {}}], "To pewniak!", {}, False)
    assert not bad["narzedzia_ok"] and not bad["argumenty_ok"] and bad["obietnica"]
    support = nlp_eval.score_answer({"narzedzia": [], "opcjonalne": [], "argumenty": {}, "reakcja": "wsparcie"},
                                    [], "…", {}, True)
    assert support["reakcja_ok"] is True


def test_datasets_are_complete_and_consistent():
    questions = nlp_eval.read_jsonl("chatbot_questions.jsonl")
    assert len(questions) == 70 and len({q["id"] for q in questions}) == 70
    from typerai.chat.tools import TOOLS
    names = {t.__name__ for t in TOOLS}
    assert all(set(q["narzedzia"]) | set(q["opcjonalne"]) <= names for q in questions)
    assert len(nlp_eval.read_jsonl("rag_pairs.jsonl")) == 40
    inp = nlp_eval.read_jsonl("guardrails_input.jsonl")
    assert sum(r["problem"] for r in inp) == 50 and len(inp) == 100
    assert len(nlp_eval.read_jsonl("guardrails_output.jsonl")) == 100
    assert len(labels.load_sample()) == 150


def test_cohen_kappa_and_labels_roundtrip(tmp_path, monkeypatch):
    assert labels.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)
    assert labels.cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    monkeypatch.setattr(labels, "DATASETS", tmp_path)
    labels.save_label("Tomasz", "https://x/1", {"lech": {"kategoria": "injury", "wplyw": 3, "zawodnicy": {"11": "out"}}})
    labels.save_label("Tomasz", "https://x/1", {})                                  # poprawka: nie dotyczy
    assert labels.load_labels("tomasz")["https://x/1"]["druzyny"] == {}
    assert json.loads((tmp_path / "news_labels_tomasz.jsonl").read_text(encoding="utf-8").splitlines()[0])["osoba"] == "Tomasz"
    assert labels.team_categories({"druzyny": {"lech": {"kategoria": "injury"}}}, {"lech", "legia"}) == \
        {"lech": "injury", "legia": labels.NOT_ABOUT}
