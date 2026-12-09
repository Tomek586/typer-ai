"""Wyszukiwanie hybrydowe (docs/08, sekcja 8.4): BM25 + embeddingi mmlw, połączone metodą RRF.

BM25 działa zawsze (czysty Python) i dobrze łapie nazwy własne i terminy („void”, „walkower”).
Część wektorowa wymaga zależności z grupy `[rag]` (chromadb, sentence-transformers) i zbudowanego
indeksu (`python -m typerai.rag build`). Bez nich wyszukiwanie działa w trybie „bm25”, a wynik mówi o tym wprost.
"""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from typerai import config
from typerai.rag.corpus import Chunk, fingerprint, load_corpus

COLLECTION = "typerai_rag"

# Najczęstsze słowa bez znaczenia dla wyszukiwania (po usunięciu polskich znaków)
STOPWORDS = set("""a aby ale albo bez by byc byl byla bylo czy dla do gdy gdzie i ich im jak jaki jaka jakie
jesli jest je jego jej juz lub ma mi mnie na nad nie niz o od oraz po pod przez przy sa sie tak takze
tam to tego tej ten ty tylko w we wiec z za ze zas co kto ktory ktora ktore mam moj moje""".split())
# Końcówki fleksyjne (po usunięciu polskich znaków), od najdłuższych – prosty stemmer zamiast Morfeusza
ENDINGS = ("ami", "ach", "ego", "emu", "owi", "ow", "om", "em", "ie", "ej", "ym", "im",
           "a", "u", "y", "i", "e", "o")
STEM_LEN = 6

Embedder = Callable[[list[str], bool], list[list[float]]]  # (teksty, czy_zapytanie) -> wektory


def fold(text: str) -> str:
    """Małe litery bez polskich znaków – użytkownik często pisze „zaklad” zamiast „zakład”."""
    text = text.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def stem(word: str) -> str:
    if word.isdigit():
        return word
    for end in ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 4:
            word = word[: -len(end)]
            break
    return word[:STEM_LEN]


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"\w+", fold(text)) if w not in STOPWORDS and (len(w) > 1 or w.isdigit())]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / len(docs) if docs else 0.0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, length in zip(self.tf, self.len):
            s = 0.0
            for t in query:
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(s)
        return out


def rrf(rankings: list[list[str]], k: int | None = None) -> dict[str, float]:
    """Reciprocal Rank Fusion: suma 1 / (k + pozycja) z każdej listy."""
    k = config.RAG["rrf_k"] if k is None else k
    scores: dict[str, float] = {}
    for ranking in rankings:
        for pos, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1 / (k + pos)
    return scores


# ------------------------------------------------------------------ część wektorowa

def sentence_transformer_embedder(model_name: str | None = None) -> Embedder:
    """Embeddingi mmlw (sentence-transformers, CPU). Zapytania dostają prefiks „zapytanie: ”."""
    import torch
    from sentence_transformers import SentenceTransformer

    # float32: na CPU float16 (domyślny dla tego modelu) jest wolniejszy i mniej dokładny
    model = SentenceTransformer(model_name or config.RAG["embedding_model"], device="cpu",
                                model_kwargs={"dtype": torch.float32})
    prefix = config.RAG["query_prefix"]

    def encode(texts: list[str], query: bool) -> list[list[float]]:
        texts = [prefix + t for t in texts] if query else texts
        return model.encode(texts, normalize_embeddings=True, batch_size=16).tolist()

    return encode


def _client(chroma_dir: Path):
    import chromadb

    return chromadb.PersistentClient(path=str(chroma_dir))


def build_index(chunks: list[Chunk], embedder: Embedder, chroma_dir: Path | None = None,
                model_name: str | None = None) -> str:
    """Tworzy od nowa kolekcję ChromaDB z embeddingami fragmentów. Zwraca odcisk korpusu."""
    chroma_dir = Path(chroma_dir or config.RAG["chroma_dir"])
    chroma_dir.mkdir(parents=True, exist_ok=True)
    model_name = model_name or config.RAG["embedding_model"]
    fp = fingerprint(chunks, model_name)
    client = _client(chroma_dir)
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # kolekcja jeszcze nie istnieje
        pass
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine", "fingerprint": fp, "model": model_name})
    for i in range(0, len(chunks), 64):
        batch = chunks[i:i + 64]
        col.add(ids=[c.id for c in batch], documents=[c.indexed_text for c in batch],
                embeddings=embedder([c.indexed_text for c in batch], False),
                metadatas=[{"kind": c.kind} for c in batch])
    return fp


class VectorStore:
    def __init__(self, collection, embedder: Embedder):
        self.collection, self.embedder = collection, embedder

    def query(self, text: str, kinds: list[str], n: int) -> list[str]:
        res = self.collection.query(query_embeddings=self.embedder([text], True), n_results=n,
                                    where={"kind": {"$in": kinds}})
        return res["ids"][0]


def open_store(chunks: list[Chunk], chroma_dir: Path | None = None, embedder: Embedder | None = None,
               model_name: str | None = None) -> tuple[VectorStore | None, str]:
    """Indeks wektorowy, jeśli jest zbudowany dla bieżącego korpusu; inaczej (None, powód)."""
    if not config.RAG["vectors"]:
        return None, "wyłączone (TYPERAI_RAG_VECTORS=0)"
    chroma_dir = Path(chroma_dir or config.RAG["chroma_dir"])
    model_name = model_name or config.RAG["embedding_model"]
    if not chroma_dir.exists():
        return None, "brak indeksu – uruchom: python -m typerai.rag build"
    try:
        col = _client(chroma_dir).get_collection(COLLECTION)
    except ImportError:
        return None, "brak pakietów z grupy [rag] (pip install -e \".[rag]\")"
    except Exception:
        return None, "brak indeksu – uruchom: python -m typerai.rag build"
    if (col.metadata or {}).get("fingerprint") != fingerprint(chunks, model_name):
        return None, "indeks nieaktualny (zmienił się korpus) – uruchom: python -m typerai.rag build"
    try:
        embedder = embedder or sentence_transformer_embedder(model_name)
    except ImportError:
        return None, "brak pakietu sentence-transformers (pip install -e \".[rag]\")"
    return VectorStore(col, embedder), "ok"


# ------------------------------------------------------------------ wyszukiwarka

@dataclass
class Hit:
    chunk: Chunk
    score: float
    ranks: dict = field(default_factory=dict)  # pozycja w każdej metodzie, np. {"bm25": 1, "wektor": 3}


class Retriever:
    def __init__(self, chunks: list[Chunk], store: VectorStore | None = None, store_status: str = ""):
        self.chunks = chunks
        self.by_id = {c.id: c for c in chunks}
        self.bm25 = BM25([tokenize(c.indexed_text) for c in chunks])
        self.store, self.store_status = store, store_status

    @property
    def mode(self) -> str:
        return "hybryda (BM25 + embeddingi mmlw)" if self.store else "bm25"

    def search(self, query: str, kinds: list[str] | None = None, k: int | None = None) -> list[Hit]:
        kinds = list(kinds or {c.kind for c in self.chunks})
        k = k or config.RAG["top_k"]
        n = config.RAG["candidates"]
        scores = self.bm25.scores(tokenize(query))
        lexical = sorted((i for i, c in enumerate(self.chunks) if c.kind in kinds and scores[i] > 0),
                         key=lambda i: -scores[i])[:n]
        rankings = {"bm25": [self.chunks[i].id for i in lexical]}
        if self.store and kinds:
            rankings["wektor"] = [i for i in self.store.query(query, kinds, n) if i in self.by_id]
        fused = rrf(list(rankings.values()))
        hits = []
        for doc_id, score in sorted(fused.items(), key=lambda x: -x[1])[:k]:
            ranks = {m: r.index(doc_id) + 1 for m, r in rankings.items() if doc_id in r}
            hits.append(Hit(self.by_id[doc_id], score, ranks))
        return hits


_cache: dict = {}


def get_retriever() -> Retriever:
    """Wyszukiwarka dla bieżącego korpusu; przebudowywana, gdy zmienią się pliki."""
    chunks = load_corpus()
    fp = fingerprint(chunks, config.RAG["embedding_model"])
    # bez indeksu sprawdzamy ponownie przy każdym wywołaniu – indeks mógł zostać zbudowany w trakcie działania aplikacji
    if _cache.get("fp") != fp or _cache["retriever"].store is None:
        store, status = open_store(chunks) if chunks else (None, "pusty korpus")
        _cache.update(fp=fp, retriever=Retriever(chunks, store, status))
    return _cache["retriever"]
