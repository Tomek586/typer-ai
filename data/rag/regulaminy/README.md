# Regulaminy bukmacherów – korpus RAG

Każdy plik `*.md` w tym folderze (poza tym README) to jeden regulamin. Czat przeszukuje je narzędziem
`szukaj_w_dokumentach` (docs/08, sekcja 8.4).

## Format pliku

```markdown
---
tytul: Regulamin zakładów wzajemnych <Bukmacher>
zrodlo: <Bukmacher>
url: <adres strony lub PDF, z którego pochodzi tekst>
stan_na: 2026-12-06
---

# Regulamin zakładów wzajemnych <Bukmacher>

## § 12. Mecz przerwany lub przełożony

1. Treść punktu…
2. Treść kolejnego punktu…
```

- **Nagłówki `##` / `###` = paragrafy.** Jeden paragraf to jeden fragment. Za długi paragraf (powyżej 1500 znaków)
  dzielimy po punktach („1.”, „2)”, „a)”), nigdy w środku punktu.
- **Tekst kopiujemy dosłownie** z oficjalnej strony lub PDF bukmachera i wpisujemy `url` oraz `stan_na`.
  Czat cytuje paragraf i podaje link, więc treść musi zgadzać się ze źródłem.
- Wystarczą działy potrzebne do pytań użytkowników: przerwany, przełożony lub odwołany mecz, dogrywka i karne,
  walkower, zwrot stawki (kurs 1,00), błędny kurs, rozliczanie zakładów na kartki i rzuty rożne, AKO z anulowanym zdarzeniem.

## Po zmianie plików

```bash
.venv/Scripts/python -m typerai.rag stats     # sprawdzenie podziału na fragmenty
.venv/Scripts/python -m typerai.rag build     # przebudowa indeksu wektorowego (data/chroma)
```

Bez przebudowy wyszukiwanie działa dalej, ale tylko w trybie BM25 (narzędzie informuje o tym w polu `tryb`).
