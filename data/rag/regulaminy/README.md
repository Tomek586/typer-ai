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

## Import z PDF

```bash
.venv/Scripts/python -m typerai.rag import PLIK.pdf nazwa_pliku --tytul "Bukmacher – Regulamin …" \
         --zrodlo Bukmacher --url "<oficjalny adres PDF>" --stan-na RRRR-MM-DD [--rozdzialy 1,2,15]
```

Import przenosi tekst mechanicznie: rozdziały WIELKIMI LITERAMI → `##`, podrozdziały „9. Tytuł” (gdy po nich jest „9.1”)
→ `###`, punkty → akapity, złamane linie są sklejane, spis treści i numery stron pomijane. `--rozdzialy` zostawia
tylko wybrane rozdziały (z zasad dla wielu sportów bierzemy ogólne, definicje i piłkę nożną). Po imporcie przejrzyj
nagłówki (`grep "^#" plik.md`).

## Stan korpusu (6.12.2026)

| Plik | Bukmacher | Źródło |
|---|---|---|
| `sts_regulamin.md` | STS | Regulamin Internetowych Zakładów Bukmacherskich (sts.pl/regulaminy) |
| `sts_zasady_pilka_nozna.md` | STS | Zasady dot. zakładów na poszczególne sporty – rozdz. 1, 2 i 15 (piłka nożna) |
| `fortuna_regulamin.md` | Fortuna | Regulamin zakładów wzajemnych przez sieć Internet (efortuna.pl/cms/regulaminy) |
| `betclic_regulamin.md` | Betclic | Regulamin zakładów wzajemnych z 08.06.2026 (betclic.pl/termsandconditions) |

Betclic ma szczegółowe zasady dla dyscyplin tylko jako tekst na stronie (bez PDF), więc ich jeszcze nie ma.
Regulaminy się zmieniają: przy aktualizacji pobierz nowy PDF i zaimportuj go pod tą samą nazwą.

## Po zmianie plików

```bash
.venv/Scripts/python -m typerai.rag stats     # sprawdzenie podziału na fragmenty
.venv/Scripts/python -m typerai.rag build     # przebudowa indeksu wektorowego (data/chroma)
```

Bez przebudowy wyszukiwanie działa dalej, ale tylko w trybie BM25 (narzędzie informuje o tym w polu `tryb_wyszukiwania`).
