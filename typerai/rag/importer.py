"""Import regulaminu z PDF do korpusu RAG (Markdown w formacie z data/rag/regulaminy/README.md).

Tekst przenosimy mechanicznie, bez redakcji: rozdziały pisane wielkimi literami („11. ROZLICZANIE ZAKŁADÓW”,
„ROZDZIAŁ III”) stają się nagłówkami `##`, punkty („11.3.”, „a)”, „●”) osobnymi akapitami, a linie złamane
przez PDF są sklejane. Spis treści (nagłówki z numerem strony na końcu) i numery stron są pomijane.
"""

import re
from pathlib import Path

CHAPTER = re.compile(r"^(\d{1,2}\.\s+|ROZDZIA[ŁL]\s+[IVXL]+\.?\s*[-–:]?\s*)(.*)$")
POINT_START = re.compile(r"^(\d{1,2}(\.\d{1,2}){1,3}\.?\s|\d{1,2}\)\s|[a-z]\)\s|[●•▪\-–]\s)")
PAGE_NO = re.compile(r"^(strona\s+)?\d{1,3}(\s*(/|z)\s*\d{1,3})?$", re.IGNORECASE)
TOC_LINE = re.compile(r"(\.{3,}|\s)\d{1,3}$")


def _is_caps(text: str) -> bool:
    """Wielkie litery; dopuszczamy pojedyncze małe (np. „ZAKŁADANIE iKONTA”)."""
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.85 * len(letters)


def _chapter(line: str, next_line: str = "") -> str | None:
    """Nazwa rozdziału albo None. „ROZDZIAŁ II” bez tytułu bierze tytuł z następnej linii, jeśli jest wielkimi literami."""
    m = CHAPTER.match(line)
    if not m or len(line) > 120:
        return None
    head, title = m.group(1).strip(), m.group(2).strip()
    if head.upper().startswith("ROZDZIA"):
        if not _is_caps(head):
            return None
        if not title and _is_caps(next_line) and len(next_line) < 120:
            title = next_line
    elif not _is_caps(title):
        return None
    title = title.rstrip(" .")
    if head.upper().startswith("ROZDZIA"):
        head = "Rozdział " + head.split(maxsplit=1)[1].rstrip(" .-–:").upper()
    return f"{head} {title.capitalize()}".strip()


def _subsection(line: str, next_line: str) -> str | None:
    """Podrozdział pisany zwykłymi literami („9. Warunki i zasady”), po którym idzie punkt „9.1.”."""
    m = re.match(r"^(\d{1,2})\.\s+([A-ZŁŚŻŹĆÓ].{2,90})$", line)  # kropka w środku dozwolona („dot.”)
    if m and not line.endswith((".", ",", ";", ":")) and next_line.startswith(f"{m.group(1)}.1"):
        return line
    return None


def pdf_lines(path: Path) -> list[str]:
    from pypdf import PdfReader

    lines = []
    for page in PdfReader(str(path)).pages:
        for line in (page.extract_text() or "").splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if line and not PAGE_NO.match(line):
                lines.append(line)
    return lines


def to_markdown(lines: list[str], meta: dict, chapters: set[int] | None = None) -> str:
    """chapters: numery rozdziałów do zachowania (np. tylko piłka nożna z zasad dla wielu sportów); None = wszystkie."""
    out = ["---", *(f"{k}: {v}" for k, v in meta.items() if v), "---", "", f"# {meta['tytul']}", ""]
    paragraph: list[str] = []
    started = False
    keep = True
    skip_next = False

    def flush():
        if paragraph and started and keep:
            text = " ".join(paragraph)
            out.extend([re.sub(r"(\w)- (\w)", r"\1\2", text), ""])  # przeniesienia wyrazów
        paragraph.clear()

    headings = [line for i, line in enumerate(lines) if _chapter(line, lines[i + 1] if i + 1 < len(lines) else "")]
    for i, line in enumerate(lines):
        if skip_next:
            skip_next = False
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        chapter = _chapter(line, nxt)
        if chapter and TOC_LINE.search(line) and TOC_LINE.sub("", line).strip() in headings:
            continue  # pozycja spisu treści: ten sam nagłówek bez numeru strony występuje w treści
        if chapter:
            flush()
            started = True
            number = re.match(r"\d+", chapter)
            keep = chapters is None or (number is not None and int(number.group()) in chapters)
            if keep:
                out.extend([f"## {chapter}", ""])
            skip_next = CHAPTER.match(line).group(2).strip() == "" and nxt and nxt.capitalize() in chapter
            continue
        sub = started and _subsection(line, nxt)
        after = lines[i + 2] if i + 2 < len(lines) else ""
        if started and not sub and nxt[:1].islower() and len(nxt) < 60:  # tytuł złamany na dwie linie
            sub = _subsection(f"{line} {nxt}", after)
            skip_next = bool(sub)
        if sub:
            flush()
            if keep:
                out.extend([f"### {sub}", ""])
            continue
        if POINT_START.match(line):
            flush()
        paragraph.append(line)
    flush()
    return "\n".join(out).rstrip() + "\n"


def import_pdf(pdf: Path, out: Path, tytul: str, zrodlo: str, url: str, stan_na: str,
               chapters: set[int] | None = None) -> Path:
    meta = {"tytul": tytul, "zrodlo": zrodlo, "url": url, "stan_na": stan_na}
    out.write_text(to_markdown(pdf_lines(pdf), meta, chapters), encoding="utf-8")
    return out
