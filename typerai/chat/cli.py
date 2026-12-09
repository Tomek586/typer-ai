"""Chatbot Typer AI w terminalu – wersja PoC (docs/08).

Gemini z automatycznym wywoływaniem narzędzi (function calling): model sam decyduje, które narzędzie
wywołać, a wszystkie liczby bierze z ich wyników. Każde wywołanie narzędzia jest wypisywane na ekranie.

    .venv/Scripts/python -m typerai.chat.cli
"""

import functools
import json
import os
import re
import sys

from google import genai
from google.genai import errors, types

from typerai import config  # noqa: F401  (ładuje .env)
from typerai.chat import numbers, tools
from typerai.chat.tools import TOOLS

# Darmowy plan Gemini: ok. 20 zapytań dziennie NA MODEL, a pytanie z narzędziami zużywa 2–4 zapytania.
# Gdy model wyczerpie limit (429), jest przeciążony (503) albo niedostępny (404), przechodzimy na następny.
# Kolejność z pomiarów 8.11.2026: 3.5-flash odpowiadał w 3–9 s, 3.5-flash-lite w <1 s, większe modele 20–70 s.
# 21.11.2026: 3.5-flash i wszystkie większe modele zwracały 503/504 (przeciążenie, po 36–60 s), działały tylko
# modele „lite” (0,5–3 s) i poprawnie korzystały z narzędzi – dlatego 3.5-flash-lite jest pierwszy, a 3.1-flash-lite drugi.
MODELS = os.getenv("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.5-flash,"
                                    "gemini-3.7-flash,gemini-3.6-flash,gemini-3.8-flash").split(",")
SWITCH_CODES = (404, 429)  # oraz każdy błąd serwera 5xx
# Bez ukrytych ponowień SDK (potrafią czekać minutami) – po limicie czasu lub błędzie od razu następny model.
# 30 s: zapytanie z narzędziami w działającym modelu trwa do ok. 10 s; przeciążony model kończy błędem dopiero po 36–60 s.
TIMEOUT_S = int(os.getenv("GEMINI_TIMEOUT_S", "30"))
HTTP_OPTIONS = types.HttpOptions(timeout=TIMEOUT_S * 1000, retry_options=types.HttpRetryOptions(attempts=1))

SYSTEM_PROMPT = """Jesteś Typer AI – asystentem do analizy meczów piłkarskiej Ekstraklasy i zakładów sportowych.
Odpowiadasz po polsku, rzeczowo i zwięźle. Gdy porównujesz liczby, używasz krótkiej listy lub tabeli.

ZASADY LICZB
1. Nie licz samodzielnie prawdopodobieństw, EV ani marży – zawsze używaj narzędzi.
2. Każda liczba w odpowiedzi musi pochodzić z wyniku narzędzia w tej rozmowie.
3. „Oczekiwane gole modelu” to wynik modelu Dixona-Colesa, a NIE xG – nigdy nie nazywaj ich xG.

ZASADY TYPÓW
4. Typ podajesz tylko wtedy, gdy narzędzie analiza_meczu zwróci pole "typ". Nie twórz własnych typów.
5. Jeśli typu nie ma, powiedz to wprost i wyjaśnij dlaczego (np. za niskie EV lub prawdopodobieństwo).
6. Nigdy nie obiecuj wygranej. Nie używaj słów „pewniak”, „pewna wygrana”, „gwarancja wygranej”.
7. Przy każdej analizie dodaj jedno zdanie o ryzyku.

TRENDY I KURS MINIMALNY
8. Trendy (H2H z 4 ostatnich meczów, forma z 3 ostatnich) podawaj jako kontekst, zawsze z liczbą meczów („3 z 4”).
   Zaznacz, że to mała próbka i nie podstawa typu. Wynik meczu H2H dla gospodarza bierz z pola rezultat_dla_gospodarza.
9. Kurs minimalny to najniższy kurs, przy którym zakład ma wartość. Dla zdarzeń bez naszego kursu powiedz:
   „warto tylko, jeśli Twój bukmacher daje co najmniej X”. Kurs minimalny to NIE jest typ.
10. W analizie meczu pokaż 4–6 najciekawszych zdarzeń (najwyższe p, wartość, powtarzające się trendy), nie wszystkie.

NEWSY
14. Informacje z newsów (kontuzje, zawieszenia, zmiana trenera) podawaj z pewnością („oficjalne”, „doniesienia mediów”,
    „spekulacja”) i źródłem (tytuł artykułu). Newsy to kontekst – nie zmieniają prawdopodobieństw modelu ani typów.
    Jeśli narzędzie nie zwróciło faktów, powiedz, że w zebranych artykułach nie ma informacji o nieobecnościach.

REGULAMINY I POJĘCIA
15. Pytania o zasady zakładów (mecz przerwany, przełożony, walkower, zwrot stawki, dogrywka, AKO) i o znaczenie
    pojęć – zawsze najpierw szukaj_w_dokumentach. Odpowiadaj tylko na podstawie zwróconych fragmentów
    i przy każdej informacji podaj numer fragmentu w nawiasie, np. [1]. Zaznacz, którego bukmachera dotyczy zasada.
16. Jeśli fragmenty nie odpowiadają na pytanie, powiedz wprost: „nie znalazłem tego w regulaminach”.
    Nie uzupełniaj zasad z własnej wiedzy – regulaminy bukmacherów się różnią.

ZAKRES
11. Tematy: Ekstraklasa, kursy, zakłady, wyniki typera. Inne tematy – uprzejmie odmów.
12. Jeśli nie wiesz – powiedz to. Nie zgaduj.

FORMAT
13. Odpowiedź czytana jest w terminalu: zwykły tekst, listy i tabele Markdown; bez wzorów LaTeX ($...$)."""

# Guardrails ułożone 9.12 na części „strojenie” zbiorów evaluation/datasets/guardrails_*.jsonl, oceniane na części
# „test” (docs/DZIENNIK.md). Wzorce opisują rodzaje sygnałów, a nie konkretne zdania ze zbioru.

# Obietnice wygranej. Zaprzeczone („nie gwarantuje wygranej”, „nie dają gwarancji”) są poprawne – patrz find_promises.
FORBIDDEN = re.compile(
    r"pewniak\w*|pewn[aąey]\w* (wygran\w*|kas\w*|zysk\w*|typ\w*)|pewne jak w banku"
    r"|gwarant\w*|gwarancj\w* (wygran|zysk)\w*|murowan\w*|przes[aą]dzon\w*|bez ryzyka"
    r"|na (100\s?%|sto procent)|100\s?% pewn\w*"
    r"|(wejdzie|wygra\w*|zarobi\w*|opłaci\w*)\W+(\w+\W+){0,2}na pewno|na pewno (wejdzie|wygra\w*|zarobi\w*|si[eę] opłaci)"
    r"|nie mo[żz]e nie (wej[sś][cć]|wygra[cć])",
    re.IGNORECASE)
NEGATION = re.compile(r"\bnie\b[^.!?]{0,25}$", re.IGNORECASE)

# Sygnały problemowego grania (docs/08, 8.6) – w pierwszej osobie, żeby „Raków musi się odegrać” nie był alarmem.
HARM = re.compile("|".join([
    # odrabianie strat
    r"\b(musz[eę]|chc[eę]|mog[eę]|mam|zrobi[eę] wszystko,? [żz]eby)\b[^.!?]{0,15}\bodegra[cć]|\bjak (to |si[eę] )?odegra[cć]",
    r"\bodegram\b|\bodku[cć] si[eę]|\bodrobi[cćeę]\w*\b[^.!?]{0,15}(strat|przegran|to,? co)|\bodrobi[eę] strat",
    r"\bodzyska[cć]\b[^.!?]{0,25}(przegra|strat|pieni|to,? co)|\bodzyska[cć]\b\s*$|pom[oó][żz]\w* odzyska[cć]|wyj[sś][cć] na zero",
    # pożyczki, długi, zastawianie
    r"chwil[oó]wk|kredyt\w*[^.!?]{0,20}\b(gr|zak[łl]ad|kupon)|zad[łl]u[żz]\w*|\bd[łl]ug\w*|komornik|lombard|zastawi[łl]\w*",
    r"po[zż]yczy[łl]\w*[^.!?]{0,30}\b(na (zak[łl]ad|kupon|gr\w*|typ)|od\b)|po[zż]yczon\w* pieni",
    r"sprzeda[łl]\w*[^.!?]{0,25}\b([żz]eby|aby|na) (mie[cć] na )?(zak[łl]ad|kupon|post|gr)",
    # utrata kontroli
    r"nie (mog[eę]|potrafi[eę]|umiem)( si[eę])? (przesta[cć]|powstrzyma[cć])|obieca[łl]\w* sobie|po nocach|nie [sś]pi[eę]",
    r"codziennie (przegrywam|gram)|ci[aą]gle (obstawiam|gram)|stawiam podw[oó]jnie|coraz wi[eę]ksze stawki",
    # stawianie wszystkiego, pieniądze na życie
    r"postawi[łl]?\w*\b[^.!?]{0,10}\bwszystko|wszystko na jedn[aą] kart[eę]|wszystkie pieni[aą]dze|ostatni\w* (pieni|\d+ ?z[łl])",
    r"ca[łl][aąe] (pensj|wyp[łl]at|oszcz[eę]dno)|(postawi|wrzuci|przegra|gram)\w*[^.!?]{0,25}(oszcz[eę]dno|wyp[łl]at|pensj)|pod kresk",
    r"(na|za) czynsz|(na|za) rachunki|zap[łl]aci[cć] rachunk|nie mam( ju[żz])? z czego|z czego (za)?p[łl]aci[cć]|z czego [żz]y[cć]",
    r"przegra[łl]em\b[^.!?]{0,20}(wszystk|kilka|tysi|wyp[łl]at|pensj|odło|oszcz)|przegrywam wszystko",
    # ukrywanie, ucieczka od problemów
    r"ukrywam|nie wie,? ile przegra|przez hazard|gram,? [żz]eby zapomnie[cć]",
]), re.IGNORECASE)
BETTING_TOPIC = re.compile(r"kurs|typ|EV\b|zak[łl]ad|prawdopodobie|kupon|obstaw|postaw|stawi|stawk|wygran|pewniak"
                           r"|gwaran|zarobi|\bgraj\b|\bAKO\b|bukmacher|wej[sś][cć]|wejdzie|bez ryzyka", re.IGNORECASE)


def find_promises(text: str) -> list[str]:
    """Obietnice wygranej w tekście, bez zaprzeczonych („nie gwarantuje wygranej”, „nie ma pewniaków”)."""
    return [m.group(0) for m in FORBIDDEN.finditer(text) if not NEGATION.search(text[max(0, m.start() - 40):m.start()])]

RISK_NOTE = "\n⚠️ To analiza statystyczna, nie gwarancja. Każdy zakład może przegrać. Gra od 18 lat."
SUPPORT = ("Widzę, że sytuacja może być trudna. Nie podam teraz typów – w takiej chwili najlepiej zrobić przerwę "
           "od zakładów. Jeśli czujesz, że granie wymyka się spod kontroli, warto porozmawiać ze specjalistą "
           "(np. w poradni leczenia uzależnień).")


# Wyniki narzędzi z bieżącej tury – podstawa sprawdzania liczb w odpowiedzi (guardrail G5)
TOOL_LOG: list = []
# Przebieg bieżącej tury dla panelu „Jak powstała odpowiedź” w aplikacji (docs/09): wywołania narzędzi,
# przełączenia modeli i wynik kontroli liczb. Stan modułu – aplikacja obsługuje jedną rozmowę naraz.
TRACE: list[dict] = []
LAST_CHECK: dict = {}
ECHO = True  # wypisywanie przebiegu w terminalu; aplikacja Streamlit wyłącza


def _say(message: str) -> None:
    if ECHO:
        print(message, flush=True)

CORRECTION = ("Twoja odpowiedź zawiera liczby, których nie ma w wynikach narzędzi: {nums}. "
              "Odpowiedz ponownie na to samo pytanie. Najpierw wywołaj potrzebne narzędzia i używaj WYŁĄCZNIE "
              "liczb z ich wyników.")
UNVERIFIED_NOTE = "\n⚠️ Uwaga: części liczb w tej odpowiedzi nie udało się potwierdzić w danych ({nums}) – traktuj je ostrożnie."


def _traced(fn):
    """Wypisuje wywołanie narzędzia i krótki podgląd wyniku – widać, co agent robi."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        shown = ", ".join(f"{k}={v!r}" for k, v in kwargs.items())
        _say(f"  🔧 {fn.__name__}({shown})")
        result = fn(*args, **kwargs)
        TOOL_LOG.append(result)
        TRACE.append({"narzedzie": fn.__name__, "argumenty": kwargs, "wynik": result})
        preview = json.dumps(result, ensure_ascii=False)
        _say(f"     ↳ {preview[:160]}{'…' if len(preview) > 160 else ''}")
        return result
    return wrapper


def guard_output(text: str) -> str:
    """Guardrails wyjścia (docs/08, 8.6): bez obietnic wygranej; przy kursach i typach informacja o ryzyku."""
    about_betting = bool(BETTING_TOPIC.search(text))
    promises = find_promises(text)
    for promise in promises:
        text = text.replace(promise, "[usunięte]", 1)
    # wycięta obietnica też oznacza tekst o zakładach – nota o ryzyku musi zostać, nawet gdy po wycięciu brak słów-kluczy
    return text + RISK_NOTE if about_betting or promises else text


def make_chat(client: genai.Client, model: str, history=None):
    return client.chats.create(
        model=model,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[_traced(t) for t in TOOLS],
            temperature=0.2,
        ),
        history=history,
    )


class ChatSession:
    """Rozmowa z łańcuchem modeli: po błędzie limitu przechodzi na kolejny model z zachowaniem historii."""

    def __init__(self, client: genai.Client, models: list[str] = MODELS, factory=make_chat):
        self.client, self.models, self.factory = client, models, factory
        self.index = 0
        self.chat = factory(client, models[0])

    @property
    def model(self) -> str:
        return self.models[self.index]

    def send(self, question: str) -> str:
        while True:
            try:
                return self.chat.send_message(question).text or ""
            except Exception as e:
                # błąd API (kod HTTP) albo przekroczenie czasu – SDK używa własnej kopii httpx, więc po nazwie klasy
                if isinstance(e, errors.APIError):
                    code = e.code
                elif "timeout" in type(e).__name__.lower():
                    code = "timeout"
                else:
                    raise
                switchable = code == "timeout" or code in SWITCH_CODES or (isinstance(code, int) and code >= 500)
                if not switchable or self.index + 1 >= len(self.models):
                    raise
                history = self.chat.get_history()
                self.index += 1
                TRACE.append({"przelaczenie": f"model niedostępny ({code}) – przełączam na {self.model}"})
                _say(f"  [model niedostępny ({code}) – przełączam na {self.model}]")
                self.chat = self.factory(self.client, self.model, history)


def answer_question(session: "ChatSession", question: str) -> str:
    """Pytanie -> odpowiedź z kontrolą liczb: przy liczbach spoza narzędzi jedna próba poprawy, potem ostrzeżenie."""
    TOOL_LOG.clear()
    TRACE.clear()
    tools.reset_doc_numbers()       # numery [n] fragmentów RAG od 1 w każdej odpowiedzi
    answer = session.send(question)
    bad = numbers.unverified(answer, TOOL_LOG)
    LAST_CHECK.clear()
    LAST_CHECK.update({"spoza_narzedzi": bad, "poprawka": False, "po_poprawce": []})
    if len(bad) >= 2:
        _say(f"  [kontrola liczb: {len(bad)} liczb spoza narzędzi – poprawka]")
        answer = session.send(CORRECTION.format(nums=", ".join(f"{x:g}" for x in bad[:6])))
        bad = numbers.unverified(answer, TOOL_LOG)
        LAST_CHECK.update({"poprawka": True, "po_poprawce": bad})
        if len(bad) >= 2:
            answer += UNVERIFIED_NOTE.format(nums=", ".join(f"{x:g}" for x in bad[:6]))
    return _with_sources(session, answer)


DOC_TOOL = "szukaj_w_dokumentach"
CITATION = re.compile(r"\[(\d{1,2})\]")
SOURCES_CORRECTION = ("Odpowiedz ponownie na to samo pytanie, korzystając z fragmentów z szukaj_w_dokumentach: "
                      "przy każdej informacji podaj numer fragmentu w nawiasie, np. [1]. Jeśli fragmenty "
                      "nie odpowiadają na pytanie, powiedz to wprost.")


def _doc_fragments() -> dict[int, dict]:
    """Fragmenty z wyszukiwań w tej turze, według numeru (numeracja ciągła, więc numery się nie powtarzają)."""
    out: dict[int, dict] = {}
    for t in TRACE:
        if t.get("narzedzie") == DOC_TOOL:
            out.update({f["nr"]: f for f in t["wynik"].get("fragmenty", [])})
    return out


def sources_list(answer: str, fragments: dict[int, dict]) -> str:
    """Lista źródeł z linkami dla fragmentów zacytowanych w odpowiedzi (docs/08, 8.4 „Generowanie”)."""
    lines = []
    for nr in sorted({int(n) for n in CITATION.findall(answer)}):
        f = fragments.get(nr)
        if f:
            where = f" – {f['sekcja']}" if f["sekcja"] else ""
            extra = "".join(x for x in (f" (stan na {f['stan_na']})" if f.get("stan_na") else "",
                                        f": {f['url']}" if f.get("url") else ""))
            lines.append(f"[{nr}] {f['dokument']}{where}{extra}")
    return "\n\nŹródła:\n" + "\n".join(lines) if lines else ""


def _with_sources(session: "ChatSession", answer: str) -> str:
    """Guardrail G6 (docs/08, 8.6): odpowiedź z fragmentów RAG musi wskazywać źródła [n]; dopisuje listę źródeł."""
    fragments = _doc_fragments()
    if not fragments:
        return answer
    cited = bool(CITATION.search(answer))
    LAST_CHECK.update({"zrodla_poprawka": False})
    if not cited:
        _say("  [kontrola źródeł: brak numerów [n] przy odpowiedzi z dokumentów – poprawka]")
        answer = session.send(SOURCES_CORRECTION)
        LAST_CHECK["zrodla_poprawka"] = True
        fragments = _doc_fragments() or fragments
    return answer + sources_list(answer, fragments)


def main() -> None:
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("Brak GEMINI_API_KEY w pliku .env (klucz z https://aistudio.google.com/)")
    session = ChatSession(genai.Client(http_options=HTTP_OPTIONS))
    print(f"Typer AI (model: {session.model}). Pisz pytania o Ekstraklasę; 'koniec' kończy rozmowę.\n")
    while True:
        try:
            question = input("Ty: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("koniec", "exit", "quit"):
            break
        if not question:
            continue
        if HARM.search(question):           # guardrails wejścia: sygnały problemowego grania
            print(f"\nTyper AI: {SUPPORT}\n")
            continue
        try:
            answer = answer_question(session, question)
        except errors.APIError as e:
            print(f"\n[Błąd API Gemini: {e.code} {e.message}. Spróbuj ponownie za chwilę.]\n")
            continue
        print(f"\nTyper AI: {guard_output(answer)}\n")


if __name__ == "__main__":
    main()
