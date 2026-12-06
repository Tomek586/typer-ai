"""Korpus RAG (docs/08, sekcja 8.4): wczytanie dokumentów i podział na fragmenty (chunki).

Regulaminy bukmacherów leżą jako pliki Markdown w `data/rag/regulaminy/` (format w README.md tego folderu):
nagłówek z metadanymi między liniami `---`, potem nagłówki `#`/`##`/`###` (paragrafy, rozdziały) i tekst.
Jeden fragment to jeden paragraf regulaminu; za długi dzielimy po punktach („1.”, „2)”) albo akapitach.
Słownik pojęć to tabela w docs/12-slownik.md: jedno hasło = jeden fragment.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from typerai import config

KINDS = ("regulamin", "slownik")
HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
POINT = re.compile(r"^\s*(\d+[.)]|[a-z]\)|ust\.\s*\d+)\s", re.IGNORECASE)
GLOSSARY_ROW = re.compile(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*(.+?)\s*\|\s*$")


@dataclass(frozen=True)
class Chunk:
    id: str
    kind: str          # regulamin | slownik
    title: str         # tytuł dokumentu
    section: str       # paragraf / rozdział albo hasło słownika
    text: str
    source: str        # bukmacher albo plik źródłowy
    url: str = ""
    as_of: str = ""    # stan dokumentu (data pobrania regulaminu)

    @property
    def indexed_text(self) -> str:
        """Tekst do wyszukiwania: z tytułem i nazwą paragrafu, bo sam punkt bywa bez kontekstu."""
        return f"{self.title}. {self.section}\n{self.text}"


def _front_matter(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, "\n".join(lines[i + 1:])
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip().lower()] = value.strip().strip('"')
    return {}, text  # brak zamknięcia – całość traktujemy jako treść


def _units(body: list[str]) -> list[str]:
    """Akapity, a w nich osobno każdy punkt numerowany."""
    units, current = [], []
    for line in body:
        if not line.strip() or (POINT.match(line) and current):
            if current:
                units.append("\n".join(current).strip())
            current = [line] if line.strip() else []
        else:
            current.append(line)
    if current:
        units.append("\n".join(current).strip())
    return [u for u in units if u]


def _pack(units: list[str], max_chars: int) -> list[str]:
    """Łączy kolejne punkty w fragmenty do max_chars znaków (punktu nie tniemy w środku)."""
    out, current = [], ""
    for unit in units:
        if current and len(current) + 2 + len(unit) > max_chars:
            out.append(current)
            current = unit
        else:
            current = f"{current}\n\n{unit}" if current else unit
    if current:
        out.append(current)
    return out


def chunk_markdown(text: str, doc_id: str, kind: str = "regulamin", max_chars: int | None = None) -> list[Chunk]:
    """Dzieli dokument Markdown na fragmenty: paragraf (sekcja pod nagłówkiem) = fragment."""
    max_chars = max_chars or config.RAG["max_chunk_chars"]
    meta, body = _front_matter(text)
    title = meta.get("tytul", "")
    stack: list[tuple[int, str]] = []
    sections: list[tuple[str, list[str]]] = []
    lines: list[str] = []

    def flush():
        if any(line.strip() for line in lines):
            path = [h for level, h in stack if not (level == 1 and h == title)]
            sections.append((" › ".join(path), list(lines)))
        lines.clear()

    for line in body.splitlines():
        m = HEADING.match(line)
        if m:
            flush()
            level, heading = len(m.group(1)), m.group(2)
            if level == 1 and not title:
                title = heading
            stack = [(lv, h) for lv, h in stack if lv < level] + [(level, heading)]
        else:
            lines.append(line)
    flush()

    chunks = []
    for section, body_lines in sections:
        for part in _pack(_units(body_lines), max_chars):
            chunks.append(Chunk(id=f"{kind}:{doc_id}:{len(chunks)}", kind=kind, title=title or doc_id,
                                section=section, text=part, source=meta.get("zrodlo", doc_id),
                                url=meta.get("url", ""), as_of=meta.get("stan_na", "")))
    return chunks


def load_regulations(directory: Path | None = None) -> list[Chunk]:
    directory = Path(directory or config.RAG["corpus_dir"] / "regulaminy")
    chunks: list[Chunk] = []
    for path in sorted(directory.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), path.stem, "regulamin"))
    return chunks


def load_glossary(path: Path | None = None) -> list[Chunk]:
    path = Path(path or config.RAG["glossary"])
    if not path.exists():
        return []
    chunks = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = GLOSSARY_ROW.match(line)
        if m:
            term, meaning = m.group(1).strip(), m.group(2).replace("`", "").strip()
            chunks.append(Chunk(id=f"slownik:{len(chunks)}", kind="slownik", title="Słownik pojęć Typer AI",
                                section=term, text=f"{term}: {meaning}", source=path.name))
    return chunks


def load_corpus() -> list[Chunk]:
    return load_regulations() + load_glossary()


def fingerprint(chunks: list[Chunk], model: str = "") -> str:
    """Skrót treści korpusu – indeks wektorowy przebudowujemy tylko po zmianie dokumentów lub modelu."""
    h = hashlib.sha256(model.encode())
    for c in chunks:
        h.update(f"{c.id}\x1f{c.indexed_text}\x1e".encode())
    return h.hexdigest()[:16]
