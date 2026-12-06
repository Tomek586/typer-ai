"""Obsługa indeksu RAG z wiersza poleceń.

    .venv/Scripts/python -m typerai.rag stats                  # ile fragmentów w korpusie, stan indeksu
    .venv/Scripts/python -m typerai.rag build                  # embeddingi mmlw -> ChromaDB (data/chroma)
    .venv/Scripts/python -m typerai.rag search "mecz przerwany" [--typ regulamin|slownik]

Budowa indeksu pobiera przy pierwszym uruchomieniu model sdadas/mmlw-retrieval-roberta-base (ok. 0,5 GB)
z Hugging Face. Zależności: pip install -e ".[rag]".
"""

import argparse
from collections import Counter

from typerai import config
from typerai.rag import corpus, search


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m typerai.rag")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    sub.add_parser("build")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--typ", choices=corpus.KINDS)
    s.add_argument("-k", type=int, default=config.RAG["top_k"])
    args = parser.parse_args()

    chunks = corpus.load_corpus()
    if args.cmd == "stats":
        kinds = Counter(c.kind for c in chunks)
        docs = Counter(c.title for c in chunks if c.kind == "regulamin")
        print(f"Fragmentów: {len(chunks)} ({dict(kinds)})")
        for title, n in docs.items():
            print(f"  {title}: {n}")
        no_model = lambda texts, query: []  # noqa: E731 – sam stan indeksu, bez wczytywania modelu
        _, status = search.open_store(chunks, embedder=no_model) if chunks else (None, "pusty korpus")
        print(f"Indeks wektorowy: {status}")
    elif args.cmd == "build":
        print(f"Embeddingi dla {len(chunks)} fragmentów ({config.RAG['embedding_model']})…")
        fp = search.build_index(chunks, search.sentence_transformer_embedder())
        print(f"Gotowe: {config.RAG['chroma_dir']} (odcisk korpusu {fp})")
    else:
        r = search.get_retriever()
        print(f"Tryb: {r.mode}" + ("" if r.store else f" – indeks wektorowy: {r.store_status}"))
        for i, hit in enumerate(r.search(args.query, [args.typ] if args.typ else None, args.k), start=1):
            c = hit.chunk
            print(f"\n[{i}] {c.title} – {c.section}  (RRF {hit.score:.4f}, pozycje {hit.ranks})")
            print("    " + c.text[:300].replace("\n", "\n    ") + ("…" if len(c.text) > 300 else ""))


if __name__ == "__main__":
    main()
