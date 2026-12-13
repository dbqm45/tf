# Sesja pomiarowa z budżetem — lista przebiegów i szacunek kosztu (2026-12-13)

Stan: **plan, nic nie uruchomione.** Przebiegi są płatne i ruszają dopiero po zgodzie właściciela, z kwotą.
Źródło pozycji: `docs/todo.md`, „Czeka na właściciela” → „Sesja pomiarowa z budżetem”.

## Skąd szacunki
Szacunki opierają się na kosztach z wcześniejszych pomiarów w `docs/evals/`. Nie są zgadywane.
- Pytania ze skillami i bez skilli (`run_skill_evals.py`): 192 przebiegi za 19,59 USD, czyli około 0,10 USD na
  przebieg razem z sędzią (`2026-10-30-wynik-czy-koszt.md`). PR agenta: 32 przebiegi za 2,71 USD
  (`2026-11-16-pr-agenta-holdout.md`).
- Pętla `tf-task` od zgłoszenia do PR: zadania S kosztowały 0,35–0,44 USD (`2026-12-12-dogfood-tf-work.md`).
  Zadania S i M z delegacją kosztowały 0,30–0,76 USD (mediana), a 36 przebiegów łącznie 12 USD
  (`2026-12-11-pomiar-person-delegacja.md`).
- Benchmark z Maister: 3 repozytoria, około 10 USD za obie strony (`2026-10-24-f4-benchmark-maister.md`). Ten
  pomiar obejmował onboarding, a nie przebieg od zgłoszenia do PR.
- Przy każdym bloku jest twardy limit: `--max-total-usd` w `tf stress` i `--budget-usd` w runnerach. Sesja
  nie przekroczy kwoty, nawet gdy szacunek okaże się za niski.

## Bloki

| # | Blok | Co mierzy | Przebiegi | Szacunek | Limit |
|---|---|---|---:|---:|---:|
| A | Recenzja per kawałek czy jedna na końcu | punkt 4.1 planu z 2026-12-11 | 16 | 8–11 USD | 12 USD |
| B | Próg ostrzeżenia o kontekście: 100k czy 300k | punkt 4.2 tego planu | 4 | 4–7 USD | 7 USD |
| C | Wynik czy koszt na pytaniach `h2-*` | czy skille dają przewagę na świeżych pytaniach | 80 | 8–10 USD | 10 USD |
| D | Ewaluacja `qrm-task-check` (mode-quorum) | czy skill uruchamia się i działa | 24 | 2–3 USD | 3 USD |
| | **Razem A–D** | | **124** | **22–31 USD** | **30 USD** |
| E | Ponowny benchmark z Maister 3.0 | od zgłoszenia do PR | 6 | 8–15 USD | osobna zgoda |

Limit łączny 30 USD obowiązuje w kolejności D → C → A → B. Jeśli sesja dojdzie do limitu, B zostaje na później.
Bez danych z B nie zmieniamy progu ostrzeżenia o kontekście.

### A. Recenzja per kawałek czy jedna na końcu
- **Narzędzie:** `tf stress` z wariantem `--set` (para „bez zmiany / z wariantem”; limit kampanii ucina całe pary).
- **Scenariusze:** LOOP-002 (S), LOOP-003 (M, API + UI), LOOP-005 (S, poprawka błędu) i LOOP-008 (M, po angielsku).
  Każdy w 2 wariantach, po 2 powtórzenia, co daje 16 przebiegów. Model sesji: Sonnet.
- **Mierzymy:** koszt, czas, zadania dowiezione, błędy wykryte przez sprawdzenia scenariusza i uwagi recenzenta.
- **Reguła decyzji:** wariant „jedna recenzja na końcu” przechodzi, gdy dowozi tyle samo zadań, nie przepuszcza
  błędu, który wariant per kawałek łapie, i jest tańszy o więcej niż pasmo szumu między powtórzeniami. W
  przeciwnym razie zostaje recenzja per kawałek.
- **Przygotowanie (bezpłatne, przed sesją):** dziś nie ma przełącznika. `tf-task` zawsze woła `scope-reviewer`
  po każdym kawałku. Trzeba dodać klucz konfiguracji, na przykład `loop.review: per-slice|final`, z domyślną
  wartością `per-slice`. Klucz przechodzi przez TDD, bramkę skilli i osobny PR. Bez niego nie da się
  uruchomić wariantu. Przy okazji: prompty recenzentów zmienione 2026-12-11 (punkty 14a i 15) są już na main,
  więc oba warianty mierzą nowe prompty.

### B. Próg ostrzeżenia o kontekście
- **Scenariusze:** LOOP-004 (L, filtry i eksport CSV) i LOOP-010 (M, Python). Tylko w takich zadaniach kontekst
  dochodzi do 100k. Każdy w 2 wariantach (`CLAUDE_CONTEXT_WARN_K=100` i `300`), po jednym przebiegu: 4 przebiegi.
- **Mierzymy:** zadania dokończone, przedwczesne STOP-y i checkpointy, koszt.
- **Przygotowanie (bezpłatne):** `--set` w `tf stress` ustawia dziś konfigurację, a nie zmienne środowiska.
  Trzeba dodać ustawienie zmiennej w scenariuszu (na przykład `--env KEY=VALUE`) i test do niego.
- **Uwaga:** jeden przebieg na wariant daje tylko sygnał, nie dowód. Jeśli wynik będzie bliski, decyzja
  wymaga powtórki.

### C. Wynik czy koszt na pytaniach `h2-*`
- **Narzędzie:** `run_skill_evals.py`, w trybie porównania ze skillami i bez skilli.
- **Scenariusze:** 20 pytań `h2-*`, po 2 na każdy z 10 skilli w plikach `holdout/` (4 skille z core, 6 z pack-it).
  Archiwum mówi o 24 pytaniach dla 12 skilli, ale w repo jest dziś 20. Każde pytanie idzie w 2 ramionach (ze
  skillami i bez), po 2 powtórzenia, co daje 80 przebiegów. Model: Sonnet.
- **Raport:** osobno od starego holdoutu, z pasmem szumu. Wcześniej szacowaliśmy 20–25 USD dla dwóch modeli.
  Tutaj jest jeden model.
- **Reguła decyzji:** jeśli skill nie ma przewagi większej niż pasmo szumu na świeżych pytaniach, staje się
  kandydatem do skrócenia lub do `skills_off`. Ten wynik wraca też do odłożonej pozycji `skills_off`.

### D. Ewaluacja `qrm-task-check`
- **Scenariusze:** 6 z `modes/mode-quorum/tests/skill_evals/qrm-task-check.json`. Każdy w 2 ramionach, po 2
  powtórzenia: 24 przebiegi. Model: Haiku, tańszy, a scenariusze dotyczą uruchomienia i reguł trybu.
- **Reguła decyzji:** skill uruchamia się co najmniej w 5 z 6 scenariuszy i zgłasza lukę tam, gdzie ona jest.
  Wtedy tryb zostaje bez zmian. W przeciwnym razie poprawiamy opis i robimy małą powtórkę za około 0,50 USD.

### E. Ponowny benchmark z Maister 3.0 (poza limitem 30 USD)
- Według protokołu `docs/evals/protokol-porownania-przeplywow.md`: 3 zgłoszenia, każde przez `tf-task` i przez
  Maister 3.0. Ocena jest ślepa (`tools/flow_compare.py`): 6 przebiegów.
- **Potrzebne:** instalacja Maister 3.0 z sieci, a więc host w ustawieniach sieci środowiska, oraz wybór
  zgłoszeń. Proponuję osobną zgodę po blokach A–D.

## Co odblokowuje sesja
- Blok A daje decyzję o recenzji według ryzyka (punkt 4.1). Blok B daje decyzję o progu `context_guard`
  (punkt 4.2).
- Blok C daje dane do odłożonej pozycji `skills_off` i do przeglądu skilli.
- Bloki A i B są pierwszym przebiegiem `tf stress` na modelu. Po nich wraca odłożona pozycja „`tf stress` ze
  scenariuszem z prawdziwego zadania; jakość kodu w czasie”.

## Kolejność pracy
1. Bezpłatnie: przełącznik `loop.review` (A) i `--env` w `tf stress` (B). Każdy w PR, z testami.
2. Bezpłatnie: `--validate` lub `list` dla wszystkich bloków i szacunek z narzędzi (`tf stress` liczy go z
   historii przebiegów) przed pierwszym płatnym przebiegiem.
3. Płatnie, po zgodzie, w kolejności D → C → A → B, z limitami z tabeli.
4. Raporty w `docs/evals/2026-12-*-*.md` (linia „Pliki:”, `claims_check.py` bez błędów) i decyzje w `docs/todo.md`.

## Plan wykonania przygotowań (przed kodem)

### `--env` w `tf stress` (blok B)
Pliki: `tools/stress.py` (funkcja `ab_variants`, opcja `--env KEY=VALUE`, łączy się z `--set`), `tests/test_stress.py`
(S-5h), `docs/stress.md` (przykład). Wariant dostaje istniejący błąd wstrzykiwany `env`, a id wariantu `~KEY`.

### Przełącznik `loop.review` (blok A)
- **Kontrakt:** `loop.review: per-slice` (domyślnie, bez zmiany zachowania) albo `final`. Przy `final`:
  - `finish-slice … --review final` kończy kawałek bez recenzji zakresu. Kawałek trafia do `review_deferred` w `run.json`.
  - `run_state.py review-final <katalog> pass|fail` zapisuje wynik jednej recenzji całej gałęzi wobec planu
    (`scope-reviewer`, diff od bazy). Nowy odroczony kawałek unieważnia wcześniejszy wynik.
  - `stage pr` odmawia, gdy są odroczone kawałki, a recenzja całości nie przeszła. Komunikat mówi, co zrobić.
  - `--review final` przy `per-slice` to odmowa. Przy `final` zwykłe `--review pass` dalej działa (recenzja per
    kawałek wolno zrobić zawsze).
- **Pliki:** `core/skills/tf/scripts/run_state.py`, `core/factory/config.yaml` (klucz z komentarzem), `tf-task`
  SKILL.md (krok 3, jedno zdanie; limit 15000 znaków, więc skracam inne zdanie), test w `core/tests/`,
  scenariusz ewaluacji `tf-task.json`, bramka skilli.
- **Kolejność:** testy (czerwone), potem `run_state.py`, konfiguracja, SKILL.md, bramka.
- Zmiana służy pomiarowi. Domyślna wartość zostaje `per-slice`, dopóki pomiar nie pokaże zysku.
