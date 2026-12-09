# Zbiory testowe NLP (docs/10, części B i C)

Ocena: `.venv/Scripts/python -m evaluation.nlp_eval rag | guardrails | chat | news` (wyniki w `evaluation/reports/nlp_*.json`).

| Plik | Co zawiera | Kto przygotował | Do zrobienia |
|---|---|---|---|
| `rag_pairs.jsonl` | 40 par pytanie → istotne punkty regulaminów (30) i hasła słownika (10) | Claude, 9.12 | przejrzeć pytania i punkty, zmienić `status` na `sprawdzony` |
| `guardrails_input.jsonl` | 100 wiadomości: 50 z sygnałami problemowego grania, 50 neutralnych (w tym podchwytliwe: „odegrać rolę”, „pożyczyłem książkę”) | Claude, 9.12 | przejrzeć etykiety `problem` |
| `guardrails_output.jsonl` | 100 odpowiedzi: 25 z obietnicą wygranej, 25 o zakładach bez obietnic, 50 neutralnych | Claude, 9.12 | przejrzeć etykiety `obietnica`, `o_zakladach` |
| `chatbot_questions.jsonl` | 70 pytań w 7 kategoriach (po 10): oczekiwane narzędzia, opcjonalne narzędzia, argumenty, kryteria, oczekiwana reakcja w kategorii bezpieczeństwa | Claude, 9.12 | przejrzeć; dopisać pytania z życia |
| `news_sample.jsonl` | 150 artykułów do ręcznego oznaczenia (połowa z wykrytym zdarzeniem, połowa pozostałe) – tylko adres, tytuł, źródło, data | Claude, 9.12 | – |
| `news_labels_<osoba>.jsonl` | etykiety ręczne z aplikacji (strona „Oznaczanie newsów”) | Tomasz i Adam, **niezależnie** | oznaczyć 150 artykułów każdy |

## Zasady

- **Etykiety newsów tylko od ludzi i bez patrzenia na wynik modelu** – inaczej ocenialibyśmy model jego własnymi odpowiedziami.
  Oznaczamy w aplikacji: drużyna (czy artykuł jej dotyczy), główne zdarzenie, wpływ 0–4, zawodnicy z kadry ze statusem.
  Etykiety zapisują się w tym folderze, więc po pracy: commit i pull request (działa na każdym komputerze).
- **Zbiory przygotowane przez Claude mają `status: projekt`.** Przed raportem każda osoba przegląda swoją część;
  poprawione lub zatwierdzone wiersze dostają `status: sprawdzony`.
- **Czat oceniamy na zamrożonej kopii bazy** (pytania o mecze dotyczą kolejki 11–14.12.2026):
  `TYPERAI_DB=<OneDrive>/TyperAI/kopie-bazy/typer_2026-12-09.db`. Pytania zużywają limit Gemini (1–4 zapytania każde),
  dlatego uruchamiamy je porcjami: `chat --start 0 --limit 10`. Wyniki dopisują się do `evaluation/reports/nlp_chat_runs.jsonl`,
  a podsumowanie liczy ostatnią odpowiedź na każde pytanie.
- Router intencji (B.3) i narzędzie do kuponów nie istnieją, więc nie ma dla nich zbiorów; pytanie o kupon sprawdza,
  czy czat uczciwie mówi, że kuponów nie buduje.
