# Dziennik decyzji

Wspólna pamięć projektu dla wszystkich osób i sesji Claude. Najnowsze wpisy na górze. Każdy wpis: data, decyzja lub ustalenie, krótkie uzasadnienie. Szczegóły są w dokumentacji (`docs/`) i w historii commitów.

## Otwarte sprawy

- [ ] **Priorytety projektu (analiza 22.11, wpis niżej) – przejrzeć i zatwierdzić w domu.** Kolejność: (1) od razu – kopia bazy, budżet Gemini, konto Jev; (2) do przerwy zimowej – RAG, zbiory testowe NLP (z Adamem), monitoring; (3) w przerwie – ewaluacja NLP, ML, analizy ROI, raport.
- [ ] **Poprawki przepływu danych (przegląd 22.11, wpis niżej) – zacząć na komputerze domowym.** Najpierw punkty 1 i 2 (ok. 1 h), potem 3 i 4. Przy punkcie 2 ustalić folder kopii (np. OneDrive).
- [ ] **Mechanizmy mogące podnieść ROI (lista 22.11, wpis niżej).** Pomysł 1 (moment zakładu) sprawdzony 9.12 – bez przewagi (wpis z 9.12). Następny: analiza 2 (odchylenia rynku Ekstraklasy na ok. 3900 meczach z zamknięciem Pinnacle).
- [ ] Uczenie maszynowe (drugi przedmiot): plan w [rozdz. 13](13-uczenie-maszynowe.md) – klasyfikator newsów, model kartek, gradient boosting jako korektor rynku, kalibracja. Na razie tylko w dokumentacji; forma i termin zaliczenia ML do ustalenia.
- [ ] Klucz Jev (TypeSafe AI): konto nie jest jeszcze założone; bez niego część decyzyjna działa na planie B (LLM).
- [ ] Model kartek: sędzia, drużyny, derby jako cecha do sprawdzenia; wynik z kursem minimalnym.
- [ ] Model v2: krok 1 i diagnoza składu zrobione 21.11 (wpisy niżej). Ratingi Elo/pi i motywacja sprawdzone 21.11 (bez zysku); stabilny zysk daje tylko forma. Do decyzji: czy wdrożyć v1 + forma w trakcie testu na żywo. Niesprawdzone: derby (brak listy par w repozytorium), puchary (brak terminarza pucharów); każda cecha oceniana „każdy sezon po kolei” (9 sezonów) i zostaje tylko, jeśli poprawia wynik.
- [ ] Regulaminy serwisów newsowych (Sportowe Fakty/WP, Interia, TVP Sport, Sport.pl/Agora, Weszło): sprawdzić zastrzeżenia eksploracji tekstu i danych (TDM); serwis z zakazem usuwamy z `config.NEWS_SOURCES`.
- [ ] Newsy: pobieranie, fakty i ręczne potwierdzenia działają od 21.11; zostaje przewidywany skład z faktów, kontekst dla bramki, RAG, zbiór 150 artykułów do oceny.
- [ ] RAG: newsy w indeksie, reranking, filtry drużyna/data; ocena NLP; aplikacja: strony „Mecz”, „Decyzje Jev” (Czat, Typy, Wyniki, Newsy gotowe 21.11, System 9.12).
- [ ] Jakość odpowiedzi modeli „lite” vs `3.5-flash` (od 21.11 domyślnie „lite”): porównać na zbiorze pytań testowych przy ewaluacji NLP.

---

## 2026-12-09

- **Moment zakładu (pomysł 1 z 22.11): wcześniejsze kursy nie są „miększe”.**
  - **Historycznie się nie da:** `POL.csv` z football-data ma dla Ekstraklasy **tylko kursy zamknięcia** (PSC, MaxC, AvgC, BFEC, B365C), bez kursów wcześniejszych – założenie z 22.11 było błędne. Zamknięcia Pinnacle w football-data kończą się 27.10.2025.
  - **Na własnych danych** (`evaluation/clv_timing.py`, raport `evaluation/reports/clv_timing.json`): snapshoty The Odds API od 1.11 i zamknięcie Betfair Exchange z football-data, 39 meczów. CLV najlepszego kursu (bez giełd i ofert odstających) wobec uczciwej ceny zamknięcia: **≥ 48 h przed meczem −4,5% ± 0,8%, 24–48 h −5,0%, 6–24 h −4,1%, < 6 h −4,0%**; dodatnie CLV tylko w 17–21% przypadków w każdym przedziale. Pinnacle: od −5,2% (wcześnie) do −3,2% (tuż przed meczem).
  - **Wniosek:** nawet najlepszy kurs z ok. 20 bukmacherów jest średnio ok. 4% gorszy od ceny zamknięcia, niezależnie od momentu – przesuwanie typów na wcześniejsze kursy nie da przewagi. Zgodne z analizą braku typów z 21.11 (mediana −4,4% wobec Pinnacle). Próba mała (15–32 mecze na przedział), giełda przy niskich obrotach Ekstraklasy bywa niedokładna – wynik kierunkowy.
- **Strona „System” w aplikacji (punkt 3 przeglądu z 22.11).** Stan zadań (ostatni sukces, błędy z 7 dni, „spóźnione”, gdy sukces jest za stary: etap 2 > 30 min, newsy > 3 h w dzień, etap 1 > 13 h, rozliczenie > 14 h, kopia > 26 h), przerwy w pracy harmonogramu (luki etapu 2 > 40 min), mecze bez etapu 2, kredyty The Odds API (z logu), zużycie Gemini na newsy, kolejka newsów, ostatnia kopia bazy. Funkcje w `typerai/report.py` (`job_status`, `downtime`, `missed_stage2`, …).
  - **Pierwszy odczyt:** od przeniesienia harmonogramu do domu (21.11) komputer nie pracował przez **326 z 441 h (74%)**, 19 przerw; w ostatnich 30 dniach 16 meczów bez etapu 2. To dziś największa strata danych testu na żywo – rozwiązanie jest po stronie komputera (nie usypiać w dni meczowe), a strona pozwala to sprawdzić od razu.
- **Kopia bazy i dzienny limit Gemini dla newsów (punkty 1 i 2 przeglądu z 22.11).**
  - **Kopia:** nowe zadanie harmonogramu `backup` o 7:00 (nadrabiane po wybudzeniu): `db.daily_backup()` robi spójną kopię `typer_RRRR-MM-DD.db` do `config.BACKUP["dir"]` – domyślnie `OneDrive\TyperAI\kopie-bazy` (zmiana: `TYPERAI_BACKUP_DIR` w `.env`), trzyma 7 ostatnich (ok. 350 MB). Plik powstaje najpierw jako `.tmp`, więc OneDrive nie wyśle połowy kopii. Pierwsza kopia 9.12: 53,5 MB, 4,3 s, `integrity_check` ok. **Laptop:** brać najnowszą kopię z tego folderu jako `data/typer.db`.
  - **Limit newsów:** `NEWS["daily_llm_budget"] = 30` zapytań dziennie (liczone z `DECISION_LOG` od północy czasu polskiego), reszta limitu Gemini zostaje dla czatu. Artykuły starsze niż 3 dni (`classify_max_age_days`) są oznaczane „pominięty (stary)” bez zapytań, a kolejka idzie od najnowszych. Stan 9.12: z 404 w kolejce 291 zostanie pominiętych, 113 świeżych czeka.
- **Przegląd i scalenie PR #13 (RAG, Adam).** Testy 173 + nowy; wyszukiwanie BM25 na 233 fragmentach zwraca właściwe paragrafy w top 3 dla 6 typowych pytań; czat (Gemini lite, 1,8 s) na pytanie o przerwany mecz w STS odpowiedział zgodnie z pkt 15.1.3–15.1.4, z [1] i linkiem do PDF.
  - **Poprawiony błąd G6:** przy dwóch wyszukiwaniach w jednej odpowiedzi (regulamin + słownik) oba liczyły fragmenty od [1], więc lista „Źródła” wskazywała zły dokument. Teraz numeracja jest ciągła w ramach odpowiedzi (`tools.reset_doc_numbers()` w `answer_question`), z testem.
  - **Uzgodnione:** format wyniku `szukaj_w_dokumentach` zgodny z resztą narzędzi – zatwierdzony; korpus zostaje w `data/rag/` jako wyjątek opisany w CONTRIBUTING.
  - **Na później:** przy odpowiedzi z regulaminu guardrail dopisuje notę „To analiza statystyczna…” (reguła na słowo „zakład”); model embeddingów ładuje się ok. 27 s przy pierwszym pytaniu – wczytać przy starcie aplikacji.
- **Stan testu na żywo (21.11–9.12):** harmonogram bez błędów (2 przerwane przebiegi: brak internetu po wybudzeniu, uśpienie w trakcie), ale komputer domowy był usypiany ok. 15 razy (ręcznie – w dzienniku Windows przyczyna „Application API”, m.in. 27.11 17:42 – 29.11 18:50 i 8.12 8:00 – 9.12 19:33). **Etap 2 przepadł przed 14 z 25 meczów**; m.in. nie potwierdzono wstępnego typu oficjalnego Zagłębie – Wisła (4.12), który by wygrał. Wynik: oficjalne 2 typy (1 trafny, −0,28 j.), „cień” 3 (2 trafne, +0,59 j.). Newsy: 897 artykułów, 404 w kolejce do klasyfikacji, do 74 zapytań Gemini dziennie (więcej niż budżet z 22.11). Kredyty The Odds API: 452.

## 2026-12-06

- **Korpus regulaminów (233 fragmenty z regulaminami i słownikiem):** oficjalne PDF-y STS (regulamin ogólny + zasady dla sportów), Fortuny (regulamin internetowy) i Betclic (regulamin z 08.06.2026), pobrane 6.12 ze stron „Regulaminy” bukmacherów i zamienione na Markdown poleceniem `python -m typerai.rag import` (mechanicznie, bez redakcji; adresy w nagłówkach plików).
  - **Z zasad STS dla poszczególnych sportów zostają tylko rozdz. 1, 2 i 15 (piłka nożna).** Z wszystkimi 28 sportami pytanie o przerwany mecz zwracało zasady żużla i squasha, bo każda dyscyplina ma własny akapit o przerwaniu; projekt dotyczy tylko Ekstraklasy.
  - **Kontrola na 7 typowych pytaniach** (przerwany i przełożony mecz, walkower, dogrywka, AKO z anulowanym zdarzeniem, błędny kurs, rzuty rożne): w top 3 są właściwe punkty (np. Fortuna 9.1.1.2 i 10.4.5, STS 15.1). Ocena ilościowa (Recall@5, 40 par) – w ewaluacji RAG.
  - **Braki:** szczegółowe zasady dyscyplin Betclic są tylko na stronie HTML (bez PDF); regulaminy się zmieniają, więc przy aktualizacji import pod tą samą nazwą i `python -m typerai.rag build`.
- **RAG, pierwsza wersja (gałąź `feat/rag-regulaminy`):** pakiet `typerai/rag/` i narzędzie czatu `szukaj_w_dokumentach(zapytanie, typ=regulamin|slownik|wszystko)`. Korpus: regulaminy bukmacherów (Markdown w `data/rag/regulaminy/`, paragraf = fragment) i słownik z rozdz. 12 (hasło = fragment).
  - **Wyszukiwanie hybrydowe:** BM25 z prostym stemmerem (bez polskich znaków, bez typowych końcówek, 6 liter) + embeddingi `sdadas/mmlw-retrieval-roberta-base` w ChromaDB (`data/chroma`), połączone metodą RRF (k = 60). Reranking jeszcze nie.
  - **Zależności w osobnej grupie `[rag]`** (chromadb, sentence-transformers, torch CPU), żeby harmonogram na komputerze domowym ich nie wymagał. Bez nich albo bez zbudowanego indeksu działa samo BM25, a narzędzie mówi o tym w polu `tryb_wyszukiwania`.
  - **Guardrail G6 wdrożony:** jeśli czat użył dokumentów, a odpowiedź nie ma numerów [n], jest jedna poprawka; listę „Źródła” z linkiem i datą stanu dopisuje kod, nie model.
  - **Pomiar (słownik, 37 haseł, CPU):** wczytanie modelu ok. 27 s przy pierwszym pytaniu, potem 0,1–0,3 s na zapytanie. Na 5 pytaniach opisowych hybryda dawała trafniejszą kolejność niż samo BM25; oba nie łączą „skalibrowany” z „Kalibracja” – do sprawdzenia w ewaluacji RAG (rozdz. 10, C.3).
  - **Treści regulaminów nie wymyślamy:** czat cytuje paragraf z linkiem, więc tekst musi być dosłowną kopią ze strony bukmachera. W testach jest regulamin fikcyjny.

## 2026-11-22

- **Analiza: co da największy zysk dla sukcesu projektu** (do zatwierdzenia w domu). Kryteria: zaliczenie NLP (główny przedmiot), zaliczenie ML, cel ilościowy.
  - **Najważniejsze ryzyko:** tytuł projektu obiecuje **RAG i model decyzyjny Jev**, a w kodzie nie ma modułu RAG ani ChromaDB, a Jev nie ma klucza (działa tylko plan B na Gemini). Prowadzący oceni projekt według obietnic z tytułu.
  - **Ranking:**
    1. **RAG** (1–2 dni): regulaminy bukmacherów (scenariusz demo „mecz przerwany”), słownik pojęć, artykuły z newsów; wyszukiwanie hybrydowe BM25 + embeddingi `mmlw`, cytat źródła w odpowiedzi czatu.
    2. **Jev** (1 h na start): konto zakłada Tomasz. Jeśli Jev jest niedostępny lub słaby, opisać to w dokumentacji i porównać z `LLMEngine`.
    3. **Zbiory testowe NLP** (2–3 dni, dwie osoby): 70 pytań do czatu, przykłady do guardrails, 150 oznaczonych artykułów. Te same etykiety posłużą klasyfikatorowi ML (rozdz. 13.3.1). Zacząć od razu.
    4. **Ciągłość testu na żywo** (ok. 3 h): kopia bazy i monitoring (przegląd przepływu danych niżej). Przerwa zimowa zwykle od połowy grudnia, więc zostało ok. 3–4 tygodni meczów. Sprawdzić, czy raport pokazuje CLV.
    5. **Analizy ROI** (2–4 h): moment zakładu i odchylenia rynku (wpis niżej); wynik negatywny też jest wartościowy.
    6. **Elementy demo** (1–2 dni): strony „System” i „Mecz”, powiadomienia Telegram.
    7. **ML** (1–2 dni na element): klasyfikator newsów, potem model kartek.
  - **Teraz nie robić:** kolejnych cech modelu goli (nie biją rynku), kilku dostawców LLM (Groq, Bielik – wystarczy porównanie „lite” vs 3.5-flash), pełnego przewidywanego składu z newsów (mały wpływ).
  - **Cel ilościowy:** trafność > 50% realna; ROI > 0 mało prawdopodobne i statystycznie nierozstrzygalne przy ok. 20–30 typach przed przerwą. Sukces = działający system z rzetelną ewaluacją, uczciwie pokazujący, gdzie jest przewaga, a gdzie jej nie ma (zgodnie z ryzykami w rozdz. 11.3).
- **Mechanizmy, które mogą podnieść ROI (pomysły do decyzji, nic nie wdrożone).** Model na obecnych cechach nie pobija rynku, więc przewagi szukamy poza samym algorytmem:
  1. **Moment zakładu (najbardziej obiecujące).** Rynek jest najbardziej efektywny tuż przed meczem, a etap 2 działa właśnie wtedy. Kursy z kilku dni wcześniej są „miększe”. **Do sprawdzenia za darmo:** `POL.csv` ma kursy wcześniejsze (zbierane kilka dni przed kolejką) i zamknięcia (kolumny z „C”); symulacja reguł na kursach wcześniejszych z oceną CLV względem zamknięcia. Jeśli wyjdzie dodatnio: większy nacisk na etap 1, etap 2 jako kontrola.
  2. **Systematyczne odchylenia rynku Ekstraklasy** (efekt faworyt–outsider, remisy, przewaga gospodarzy). Do sprawdzenia na ok. 3900 meczach z kursami Pinnacle, ocena „każdy sezon po kolei”; zostaje tylko efekt stabilny w większości sezonów. Łączy się z korektorem rynku (rozdz. 13.3.3).
  3. **Rynki mniej efektywne niż 1X2** (kartki z sędzią, rożne). Brak historycznych kursów na kartki, więc przewagę da się sprawdzić tylko w teście na żywo (kurs minimalny).
  4. **Szybsza reakcja na newsy o składzie** (część bukmacherów reaguje wolniej niż Pinnacle). Efekt mały (diagnoza składu z 21.11) i kosztowny w kredytach The Odds API.
  - **Nie podniosą ROI:** stawkowanie Kelly'ego (zmienia ryzyko, nie znak przewagi), kupony (marża się mnoży), giełdy typu Betfair (niższa marża, ale nielegalne w Polsce, więc wynik byłby nierealny), mocniejszy model na tych samych cechach.
  - **Miara:** przy ok. 22 typach na sezon ROI to głównie szum, dlatego każdy pomysł oceniamy najpierw przez **CLV** (kurs typu vs kurs zamknięcia).
  - **Propozycja:** zacząć od 1 i 2 (analizy wsteczne, ok. 1–2 h każda, tylko odczyt bazy, więc można je robić na dowolnym komputerze). Decyzja: Tomasz, na komputerze domowym.
- **Przegląd przepływu danych – co wymaga poprawy** (do zrobienia, kolejność według ważności):
  1. **Wspólny limit Gemini dla newsów i czatu (ważne).** `LLMEngine` (`typerai/decision/engine.py`) używa tego samego klucza i łańcucha co czat (`cli.MODELS`). Zadanie `news` działa 8 razy dziennie po maks. 10 artykułów (`config.NEWS["max_classify_per_run"]`), czyli do 80 zapytań dziennie przy ok. 120 dla całego łańcucha. Czat (np. na zajęciach) może zostać bez limitu. **Poprawka:** dzienny budżet dla newsów (np. ok. 30 zapytań, liczony z `DECISION_LOG`), pierwszeństwo dla czatu. Docelowo limit odciąży własny klasyfikator (rozdz. 13.3.1).
  2. **Brak kopii zapasowej bazy (ważne).** Cała historia jest w jednym pliku `data/typer.db` na komputerze domowym; kursów historycznych The Odds API nie da się pobrać ponownie w darmowym planie. **Poprawka:** codzienne zadanie w `typerai/scheduler.py` wywołujące `db.backup()` do folderu synchronizowanego z chmurą (do ustalenia, np. OneDrive). Laptop brałby kopię z tego folderu zamiast ręcznego przenoszenia.
  3. **Awarie zbierania danych są niewidoczne (średnie).** Błędy są tylko w `JOB_RUN` i `data/scheduler.log`; uśpiony laptop zauważyliśmy po 13 dniach. **Poprawka:** codzienne podsumowanie stanu (ostatnie udane zadania, błędy, kredyty The Odds API, liczba typów) na stronie „System”, potem powiadomienie (Telegram).
  4. **Nieprecyzyjna kadra do rozpoznawania zawodników w newsach (średnie).** `squad()` w `typerai/news/extract.py` bierze 35 zawodników z największą liczbą minut z 365 dni: nie zna nowych zawodników przed debiutem, a trzyma sprzedanych. **Poprawka:** krótsze okno (2–3 miesiące lub bieżący sezon) i dopisywanie zawodników z newsów kategorii „transfer”.
  5. **Progi pewności nie działają przy Gemini (znane).** Prawdopodobieństwa prawie zawsze 0 albo 1; pola „pewność” nie traktujemy jako miary jakości, dopóki nie ma Jev lub własnego klasyfikatora.
  - **Świadomie niedokończone:** newsy na razie nie wpływają na typy, tylko na czat. Jeśli mają wpływać, lepsza jest bramka (weto przy zmianie trenera, kryzysie) niż korekta liczb modelu (diagnoza składu z 21.11).
  - **Sposób wdrożenia:** gałąź i pull request; na komputerze domowym po scaleniu `git pull` i ponowne uruchomienie zadania `TyperAI_Scheduler`.
- **Projekt zalicza też przedmiot „Uczenie maszynowe”** (zgoda prowadzącego ML; rodzaj algorytmów dowolny). Decyzja: wybieramy elementy ML, które rozwiązują problemy aplikacji, a na razie **tylko je dokumentujemy** (rozdz. 13). Plan według korzyści: (1) własny klasyfikator newsów – TF-IDF / embeddingi + regresja logistyczna zamiast części zapytań do Gemini (limity, czas); (2) model kartek – regresja ujemna dwumianowa z sędzią; (3) gradient boosting jako korektor rynku 1X2, porównany z regresją logistyczną i rynkiem; (4) kalibracja Platta / izotoniczna. Wszystko z tym samym podziałem czasowym i oceną „każdy sezon po kolei”.

## 2026-11-21

- **Twitter/X jako źródło – sprawdzone, decyzja: ręczne potwierdzenia.**
  - **Bluesky:** API darmowe i bez logowania (czytanie wpisów wybranych kont), ale polskie konta piłkarskie są martwe – żadne z 13 sprawdzonych (Ekstraklasa, kluby, Meczyki, Przegląd Sportowy, dziennikarze) nie pisało w ostatnich 14 dniach; konta klubów puste. Strony 18 klubów nie mają kanałów RSS.
  - **API X:** od 6.02.2026 tylko płatność za użycie, 0,005 USD za odczytany wpis, bez darmowego planu (20 USD kredytu na start); 10 kont ≈ 10–25 USD/mies. Scrapowanie X bez API łamie regulamin – odpada.
  - **Decyzja (Tomasz):** ręczne potwierdzenia w aplikacji zamiast płatnego API: formularz na stronie „Newsy” (drużyna, kategoria, zawodnik z kadry, status, pewność, wpływ, opis ze źródłem, link), fakty `source = manual` w tej samej tabeli i z tymi samymi zasadami scalania; możliwość wycofania pomyłki. Widoczne w czacie (`newsy`, z typem źródła) i na stronie „Newsy”. Nowe kolumny `news_fact.note`, `source_url`, `created_at` (migracja); odczyt działa też na starszej kopii bazy bez tych kolumn.
- **Zespół:** Tomasz Dziedzic, Adam Nowak (README, slajd tytułowy prezentacji PoC, notebook). **Komputer domowy:** usypianie przy zasilaniu z sieci wyłączone (sprawdzone `powercfg`: 0 = nigdy).
- **Newsy w czacie i aplikacji:** narzędzie czatu `newsy` (aktywne fakty z pewnością i źródłem + tytuły ostatnich artykułów), fakty obu drużyn w wyniku `analiza_meczu` (pole `newsy`), reguła 14 w prompcie (podawaj pewność i źródło; newsy nie zmieniają prawdopodobieństw ani typów), strona aplikacji „Newsy” i sekcja 3.5 w notebooku. Sprawdzone: pytanie o Śląsk → narzędzie `newsy`, odpowiedź w 2,1 s ze źródłem. Krótkie nazwy drużyn („Lech”, „Pogoń”, „Górnik”, „Korona”, „Motor”, „Piast”, „Płock”, „GieKSa” i in.) dodane jako aliasy w `teams.py` (21.11); „Lech” i „Lechia” rozróżniane, „Górnik” = Zabrze, „Wisła” = Kraków.
- **Pipeline newsów (docs/05), pierwsza wersja.**
  - **Źródła:** kanały RSS Sportowych Faktów (Ekstraklasa), Interii (Ekstraklasa), TVP Sport, Sport.pl i Weszło (`config.NEWS_SOURCES`). Sprawdzone 21.11: robots.txt żadnego z nich nie blokuje zwykłych botów; Meczyki, Onet (Ekstraklasa) i strony klubów nie mają działającego RSS.
  - **Decyzja: pobieramy pełne artykuły** (trafilatura), ale tylko te, w których tytuł lub zajawka wspomina drużynę Ekstraklasy (wzorce odmiany nazw, np. „Legii”, „Lechem”, z wykluczeniem Lechii). Przed każdym pobraniem sprawdzany jest robots.txt, między zapytaniami do serwisu 2 s przerwy. Regulaminy serwisów (zastrzeżenia TDM) sprawdza zespół – otwarta sprawa wyżej.
  - **Klasyfikacja:** `typerai/decision/engine.py` (`DecisionEngine`, `LLMEngine` na Gemini jako plan B dla Jev, każde zapytanie w `DECISION_LOG`) i `typerai/news/extract.py`: pytania i progi z docs/05 i docs/06 w jednym zapytaniu na artykuł, najwyżej 3 drużyny i ich kadry (zawodnicy tylko z listy). Fakty z ważnością według kategorii, nowszy fakt zastępuje starszy, chyba że starszy jest pewniejszy i sprzeczny; duplikat podnosi pewność.
  - **Próba 21.11:** z 115 pozycji RSS zapisano 17 artykułów (ok. 40 s); 3 sklasyfikowane poprawnie (zmiana trenera Śląska i Cracovii, zapowiedź transmisji bez faktu), ok. 15 s na zapytanie. Gemini zwraca prawdopodobieństwa prawie zawsze 0 lub 1, więc progi pewności działają jak zwykłe decyzje – do porównania z Jev.
  - **Harmonogram:** zadanie `news` o 8, 10, …, 22, najwyżej 10 artykułów do LLM na przebieg (limit chroni darmowe zapytania, z których korzysta też czat).
- **Motywacja z tabeli (model v2) bez stabilnego zysku.** Tabela przed meczem z formatem sezonów (ESA-37 z połowieniem punktów po 30. kolejce, 30 kolejek w 2020/21, 34 od 2021/22; spadki 2/3/1/3; 3 miejsca pucharowe; podział na grupy przybliżony jedną tabelą). Cechy w ostatnich 12 kolejkach: presja spadkowa, presja pucharowa, „nic do grania” (ostatnie 5 kolejek). Ocena „każdy sezon po kolei”: cała grupa +0,34 (t = 0,5, lepiej w 6/9), pojedynczo od −0,22 do +0,61 (najlepsza: rywal nie ma o co grać, t = 1,1). Drużyny w strefie spadkowej strzelają ok. 10% ponad λ DC, ale to tylko 309 wierszy i efekt nie przenosi się między sezonami. Cechy nie wchodzą do v2.
- **Podsumowanie modelu v2 po 21.11:** z cech z darmowych danych stabilnie pomaga tylko forma (log-loss 1X2 po zmieszaniu z rynkiem: 1,0592 → 1,0587 i 1,0220 → 1,0214). Skład oficjalny pomaga trochę, ale przed meczem go nie znamy. Ratingi, odpoczynek, skład z poprzedniego meczu i motywacja – bez zysku. Rynek (Pinnacle) pozostaje lepszy od modelu, więc przewaga z samego modelu jest mało prawdopodobna; to uczciwy wynik badawczy do raportu (tabela ablacji w `evaluation/reports/validate_v2.json`).
- **Ratingi Elo i pi-ratings (model v2) nic nie dodają do Dixona-Colesa.** Zaimplementowane według docs/04, 4.2 (`typerai/model/ratings/`), siatka ze specyfikacji: Elo K ∈ {15, 20, 25, 30} × HFA ∈ {40, 60, 80}, pi λ ∈ {0,025; 0,035; 0,045} × γ ∈ {0,5; 0,7; 0,9}. W ocenie „każdy sezon po kolei” wszystkie ustawienia dają ≈ 0 (od −0,12 do +0,03 na 1000 wierszy, lepiej w 4–5 z 9 sezonów). Same ratingi działają poprawnie – przewidują różnicę goli tak jak DC (korelacja 0,23–0,25) – ale są z nim silnie skorelowane (0,81 Elo, 0,87 pi), więc nie wnoszą nowej informacji. Na samym 2023/24 wyglądały na zysk (1,0627 → 1,0600), co znowu pokazuje, że jeden sezon walidacyjny myli. Parametry zostają domyślne (K = 20, HFA = 60, λ = 0,035, γ = 0,7); cechy nie wchodzą do v2.
- **Diagnoza cech składu (model v2):** ocena na dwóch sezonach walidacyjnych była za słaba – efekt składu w 2024/25 miał odwrotny znak niż w 7 z 9 sezonów. Dodano ocenę „każdy sezon po kolei” (leave-one-season-out, 9 sezonów 2016/17–2024/25, zmiana log-wiarygodności liczby goli względem Dixona-Colesa).
  - **Skład oficjalny ma prawdziwy, ale mały efekt:** udział podstawowych zawodników i ich wkład w atak dają +1,1 na 1000 wierszy (lepiej w 7/9 sezonach); forma +2,0 (7/9); forma + skład oficjalny +3,2 (t = 2,5). To nie błąd w kodzie: wynik prawie się nie zmienia przy oknie 5/10/20 meczów i przy ważeniu świeżych meczów (półokres 3 i 6).
  - **Odrzucone (bez sygnału):** skład z poprzedniego meczu, różnica dni odpoczynku, bramkarz rezerwowy rywala (flaga w 24% meczów, bo po zmianie bramkarza okno długo uznaje starego), udział podstawowych u rywala. Wcześniejszy „realny v2” 1,0575 w 2023/24 był szczęściem: skład z poprzedniego meczu nie ma sygnału.
  - **Wnioski:** realny v2 na dziś = v1 + forma (1X2: 2023/24 1,0627 → 1,0591, 2024/25 1,0414 → 1,0400). Informacja o składzie dałaby niewiele nawet przy pełnej wiedzy, więc newsy o kontuzjach mają małą wartość dla liczb modelu – ich rola to raczej bramka typów i czat. Przewagi szukamy w ratingach i motywacji.
- **Model v2, krok 1 (`evaluation/validate_v2.py`):** λ-GLM z offsetem log λ Dixona-Colesa, uczony na sezonach 2016/17 – S−1 (λ DC spoza próby, walk-forward co tydzień). Cechy liczone tylko z wcześniejszych meczów (`typerai/model/features.py`): forma goli (półokres 8 meczów), różnica dni odpoczynku (tylko liga – pucharów nie mamy w bazie), siła składu w dwóch wariantach: skład z poprzedniego meczu (dostępny w etapie 1) i skład oficjalny (górna granica, znany tuż przed meczem).
  - Log-loss 1X2, v1 → forma + odpoczynek + skład poprzedni: 2023/24 1,0627 → 1,0575 (rynek 1,0613), 2024/25 1,0414 → 1,0404 (rynek 1,0204); po diagnozie (wpis wyżej) zysk przypisany formie. Forma ma ujemny współczynnik (powrót do średniej po serii goli).
  - Skład oficjalny w tej ocenie nie pomógł (1,0649 i 1,0421), choć drużyny z najwyższym `reg_off` strzelały 18% ponad λ DC, a z najniższym 2% – wyjaśnione w diagnozie wyżej.
  - Alpha wybierana na sezonie walidacyjnym (zgodnie z docs/04, 4.10) – wyniki są więc lekko optymistyczne. Sezon testowy 2025/26 nieużyty. v2 **nie** jest jeszcze w produkcji.
- **Nowa kolejność modeli Gemini i limit 30 s.** Pomiar 21.11 (jedno krótkie zapytanie na model): `3.5-flash` 503 po 36 s (wcześniej 504 po 60 s), `3.7/3.6/3.8-flash` 503 po 2–8 s, działały tylko `3.5-flash-lite` (0,5 s) i `3.1-flash-lite` (2,9 s). Kolejność: `3.5-flash-lite` → `3.1-flash-lite` → `3.5-flash` → większe modele; limit czasu 60 → 30 s (`GEMINI_TIMEOUT_S`). Analiza meczu w czacie: 3,3 s zamiast ok. 68 s. Modele „lite” poprawnie wywołują narzędzia, a zmyślone liczby wyłapuje kontrola G5; jakość porównamy w ewaluacji.
- **Aplikacja Streamlit, pierwsza wersja:** Czat (z panelem „Jak powstała odpowiedź”), Typy (z tabelą „dlaczego jest albo nie ma typu”), Wyniki. Baza otwierana tylko do odczytu (`typerai/report.py`), więc aplikacja działa też na kopii na laptopie. Zależności w osobnych grupach `[app]` i `[notebook]`, żeby harmonogram ich nie wymagał.
- **Notebook na zajęcia 22.11** (`notebooks/postep_po_PoC.ipynb`): walidacja walk-forward liczona na żywo (ok. 45 s) zamiast „epok”, bo model v1 nie ma treningu iteracyjnego; symulacja reguł odtwarza liczby z analizy progu EV (8 → 22,5 typu/sezon). Zapisany z wynikami, żeby dało się go pokazać bez bazy.
- **Harmonogram działa na komputerze domowym** (zadanie `TyperAI_Scheduler`, start 12:20). Testy: 104 przeszło. Po starcie nadrobił etap 1 (ok) i rozliczenie; pierwsze 2 typy strategii „cień”, oficjalnych 0. Od teraz `data/typer.db` na tym komputerze jest bazą główną.
- **Analiza braku typów (8–21.11):** trzy przyczyny.
  1. Laptop spał: etap 1 wykonał się **raz** zamiast ok. 26 razy; etap 2 316 razy, czyli laptop działał ok. 53 h w 13 dni.
  2. Przerwa na reprezentację: brak meczów Ekstraklasy 9–19.11.
  3. Reguły: z 70 ocenionych zdarzeń (12 meczów) próg **EV ≥ 3% blokował 69**. Najlepszy kurs spośród ok. 20 bukmacherów jest zwykle **gorszy** od uczciwej ceny Pinnacle (mediana −4,4%, maks. +2,5%), a przy wadze rynku 85% EV ≥ 3% jest prawie nieosiągalne. Założenie, że wybór najlepszego kursu da przewagę, się nie sprawdziło.
- **Symulacja na sezonach walidacyjnych 2023/24 + 2024/25** (1X2, najlepszy kurs zamknięcia; małe próbki, ostrożnie): obecne reguły 8 typów/sezon (43,8%, ROI −18%); EV ≥ 1% 22/sezon (55,6%, −0,3%); w = 0,3 18/sezon (57,1%, +6,1%); w = 0,5 24/sezon (55,1%, +4,3%); sam model 40/sezon (50%, −6%).
- **Decyzja: oficjalny próg EV z 3% na 1%**, waga modelu bez zmian (0,15 – wynika z log-loss; zmiana wagi po wyniku ROI byłaby przeuczeniem). Oczekiwanie: ok. 22 typy oficjalne na sezon.
- **Strategia „cień”** (EV ≥ 0%, p ≥ 45%, kurs 1,50–3,00) zapisywana obok oficjalnej, wyłącznie do pomiaru modelu; na 12 meczach z listopada dałaby 3 typy (oficjalna: 0).
- **Harmonogram nadrabia pominięte terminy:** etap 1 i rozliczenie wykonają się po wybudzeniu komputera, jeśli ostatni termin przepadł (każda próba, także nieudana, liczy się jako wykonanie, żeby błąd API nie zużywał limitów co minutę).
- **Harmonogram usunięty z laptopa**, kopia bazy zrobiona (4215 meczów, 43 122 kursy, integralność OK). Od startu 8.11 harmonogram nie wydał ani jednego typu – reguły (p ≥ 52%, EV ≥ 3%, kurs 1,50–2,30) przy mieszance 85% rynku rzadko są spełnione; do przeanalizowania przy modelu v2.
- **Praca na 3 komputerach (laptop, komputer domowy, komputer kolegi).** Claude Code nie ma natywnie wspólnego czatu dla dwóch kont; udostępnienie sesji w chmurze to podgląd stanu, bez aktualizacji na żywo. Nieoficjalnych wtyczek do wspólnych sesji nie używamy: polecenia drugiej osoby wykonywałyby się na cudzym komputerze. **Wspólny kontekst = repozytorium:** `CLAUDE.md`, ten dziennik, `docs/`. Zasady w [CONTRIBUTING.md](../CONTRIBUTING.md).
- **Harmonogram ma działać na komputerze domowym**, nie na laptopie: laptop jest noszony i usypiany, więc gubi etapy przed meczami.
- **Dodano `python -m typerai.db --backup PLIK`:** spójna kopia bazy także w trakcie pracy harmonogramu (zwykłe kopiowanie pliku w trybie WAL może dać uszkodzoną kopię).

## 2026-11-08 (zajęcia: Proof of Concept)

- **Chatbot PoC:** Gemini z function calling i 5 narzędziami (`terminarz`, `forma_druzyny`, `analiza_meczu`, `przelicz_kurs`, `typy`), uruchamiany przez `python -m typerai.chat.cli`.
- **Limity Gemini (darmowy plan):** ok. 20 zapytań dziennie **na model**; pytanie z narzędziami zużywa 2–4 zapytania. Alias `gemini-flash-latest` jest niedostępny dla naszego klucza, a `gemini-2.5-flash` i `2.5-flash-lite` dla nowych kont zwracają 404. **Łańcuch modeli:** `3.5-flash` → `3.5-flash-lite` → `3.7-flash` → `3.6-flash` → `3.8-flash` → `3.1-flash-lite`, z przełączaniem przy 404, 429, błędach 5xx i przekroczeniu 60 s, z zachowaniem historii. Kolejność według pomiarów czasu: `3.5-flash` 3–9 s, `3.5-flash-lite` poniżej 1 s, większe modele 20–70 s.
- **Słabszy model zmyślił liczby** (np. szansa 60,1% zamiast 64,9% z narzędzia), więc dodano **kontrolę liczb (guardrail G5):** liczby dziesiętne i procenty z odpowiedzi muszą występować w wynikach narzędzi z tej tury; jeśli nie, model dostaje polecenie poprawy, a potem użytkownik widzi ostrzeżenie.
- **Testy hipotez na danych 2015–2026:**
  - w 1X2 faworyt ma ≥ 52% szans tylko w **31%** meczów (≥ 60% w 14%),
  - „najczęstszy wynik z 4 ostatnich H2H” trafia **37,9%**, faworyt bukmachera **46,5%**,
  - derby (109 meczów) nie mają więcej kartek: **4,01** żółtej na mecz vs 4,21; czerwona w 14,7% vs 15,3% meczów; mniej goli (2,42 vs 2,67).
- **Decyzja:** H2H i forma są w chacie **kontekstem** z liczbą meczów („3 z 4”). Do prawdopodobieństwa wejdą tylko wtedy, gdy backtest w modelu v2 pokaże, że coś wnoszą.
- **Kurs minimalny** = (1 + 3%) / p, dla zdarzeń bez naszego kursu: „warto tylko, jeśli twój bukmacher daje co najmniej X” (np. do porównania z ofertą STS).
- **Model kartek wraca do planu** (wcześniej poza zakresem z powodu braku kursów): na danych z 90minut.pl, z kursem minimalnym zamiast naszych kursów.
- Harmonogram założony jako zadanie Windows (`scripts/setup_scheduler.bat`). Prezentacja PoC: `prezentacja/TyperAI_PoC.pptx`.
- Usunięto e-mail z nagłówka User-Agent kolektora 90minut.pl (neutralna nazwa projektu).

## 2026-11-02 – 2026-11-03

- **Historia składów z 90minut.pl pobrana:** 3359 meczów (2015/16–2026/27), 2395 zawodników. Kontrola jakości: wyniki w 100% zgodne z football-data, 990 minut na drużynę w każdym meczu, wszystkie gole poza 309 samobójczymi przypisane strzelcom.
- Kolektor 90minut.pl ponawia zapytania z rosnącym odstępem po błędach sieci (przerwa w nocy przez uśpienie komputera).

## 2026-11-01

- **Źródła danych (tylko darmowe, bez obchodzenia zabezpieczeń):**
  - **STS** odrzucony: oferta przez websocket, ochrona przed botami,
  - **SofaScore** odrzucony: po godzinie działania odpowiedź `403 challenge` (ochrona przed botami),
  - **Flashscore** i **ekstraklasa.org** odrzucone: zabezpieczony kanał danych lub zakaz w `robots.txt`,
  - **API-Football** odrzucone: darmowy plan bez bieżącego sezonu, brak xG dla Ekstraklasy,
  - przyjęte: **football-data.co.uk** (wyniki i kursy 1X2 od 2012/13), **The Odds API** (ok. 20 bukmacherów, darmowe 500 kredytów miesięcznie), **90minut.pl** (składy; **zgoda redakcji 1.11.2026**).
- **Kursy Pinnacle** w football-data kończą się w połowie 2025/26, więc punktem odniesienia w historii jest też Betfair Exchange.
- **Rynki:** 1X2, podwójna szansa, gole, BTTS, handicap. Rożne i kartki bez typów (brak kursów).
- **Jev (TypeSafe AI)** jako silnik decyzyjny wyłącznie z **prawem weta** (nie zmienia prawdopodobieństw, nie dodaje typów): ocena newsów, bramka typu, routing pytań, guardrails. Plan B: ten sam interfejs na LLM.
- **Model v1 i walidacja walk-forward** (log-loss 1X2): rynek 1,0408, model 1,052, mieszanka 1,0406 (dwa sezony łącznie). Model na samych wynikach **nie pokonuje rynku**. Zamrożone: ξ = 0,0005, waga modelu w = 0,15. Przewaga v1 = wybór najlepszego kursu spośród ok. 20 bukmacherów.
- **Reguły typu:** p ≥ 52%, EV ≥ 3%, kurs 1,50–2,30, EV ≤ 25%, jeden typ na mecz; kurs odstający o ponad 8% od mediany odrzucany. Dwa etapy: typ wstępny i potwierdzenie ok. 60 min przed meczem.
- Commity po angielsku w stylu Conventional Commits, bez stopek AI (`CLAUDE.md`).

## 2026-10-18

- Wybór tematu: **Typer AI**, polskojęzyczny chatbot LLM z RAG do analizy meczów Ekstraklasy. Cel: trafność typów > 50% i dodatni ROI.
