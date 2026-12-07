# Przegląd luk integracji z pdi L1–L10 (stan 2026-12-07)

**Data:** 2026-12-07 · **Źródło luk:** przegląd planu `tf analyze` z 2026-11-08 (`docs/todo.md`, „Integracja planu
z pdi i ci_for_sdlc — luki L1–L10”), pisany przy kontrakcie pdi 0.10.0. Od tego czasu kontrakt jest w
`dbqm45/di-contract` (0.34.0), a pdi, tf i ci_for_sdlc zbudowały większość połączeń. Ten przegląd sprawdza w kodzie,
co z każdej luki zostało. Nic tu nie jest nową decyzją.

**Wynik:** zamknięte 5 (L1, L2, L4, L7, L9), częściowo 4 (L3, L5, L8, L10), otwarta 1 (L6, bez pilnej potrzeby).
To, co zostaje, czeka głównie na pdi jako usługę (DA4) i na `tf login` (S4): dziś rejestr pdi leży na komputerze
właściciela, więc sesja tf może go czytać tylko lokalnym poleceniem.

| Luka | Stan | Co jest (dowód) | Co zostaje |
|---|---|---|---|
| L1 dwa źródła prawdy | **zamknięta** | Decyzja właściciela 2026-11-23 (plan D3): decyzje repo zostają w `docs/project/decisions.md` i ADR, pdi trzyma indeks suity. `decision_publish.py` (SessionStart/End) wysyła je jako `decision.recorded`, idempotentnie, z kolejką ponowień. Decyzje zmiany idą przez `decision_record.py decision pending/mark`. Kopia indeksu suity tylko do odczytu: `decision_cache.py` (D8), z wykrywaniem ręcznej edycji. | — |
| L2 typy pytań i blokad pętli | **zamknięta (inaczej niż w luce)** | Zamiast `question.raised/answered`: pytania w `gate.requested.payload.questions` z `blocking`, `reversibility`, `closes_at`, `default_option`, `asked` (kontrakt 0.19.0, N2), odpowiedzi w `answers` decyzji (0.11.0). `phase_run.py` nie startuje dostawy z pytaniem bez odpowiedzi i odrzuca artefakt powtarzający rozstrzygnięte pytanie (Z1). Pętla PR: `pr_loop.py` (N2 pdi), sterowana przez pdi. | Osobne zdarzenia pytań tylko, gdy pytanie ma żyć poza bramką (dziś brak takiego przypadku). |
| L3 droga powrotna decyzji do sesji lokalnej | **częściowo** | Faza w CI: pdi po `approved` uruchamia `sdlc-phase.yml` (`workflow_dispatch`), a `decision_record.py decision gate` zapisuje `gate.decided` z wejść workflow do `decisions.md` (sent: yes). Sesja lokalna: `decision_cache.py` przy starcie kopiuje decyzje zmian z `pdi-records changes`; `decision import` przenosi je ręcznie. | Automatyczny zapis `gate.decided` do `changes/CHG-n/decisions.md` w sesji lokalnej. Wymaga API pdi (DA4) albo polecenia lokalnego; to samo co L10. |
| L4 tryb wykonania, gdy człowiek decyduje w przeglądarce | **zamknięta** | Rozstrzygnięte przez F4/Z8a: decyzja w konsoli pdi → pdi uruchamia następną fazę (`phase_run.py run` w kontenerze albo `sdlc-phase.yml` w CI), sesja lokalna nie jest potrzebna. Sesja lokalna dalej działa, gdy człowiek sam ją prowadzi (etap 1 planu `2026-12-01-suite-etap-1.md`). | — |
| L5 PO dubluje ci_for_sdlc | **częściowo** | Tryb `mode-quorum` (decyzja 2026-11-30, `#478`): prekontrola zadania przez MCP `ci-sdlc` (luki, blokujące ustalenia, pytania, konflikty z decyzjami) przed planem; odpowiedzi na ustalenia ci_for_sdlc przez `decision_record.py decision add --finding` (PRB-16). | Czytanie Jiry, Confluence i Figmy przez persony tf nadal obok ci_for_sdlc; moduł `po-source` z planu `tf analyze` niezbudowany. Warto dopiero, gdy ci_for_sdlc wystawi te źródła przez MCP (R2–R6 w ci_for_sdlc). |
| L6 typy ustaleń `tf analyze` vs ci_for_sdlc | **otwarta, bez pilnej potrzeby** | `tf analyze` (`core/factory/analyze.py`) ma własne ustalenia (`rule`, `severity`, `confidence`, id `<prefix>-<6 hex>`) w `.tf/`; ci_for_sdlc ma GAP, CONFLICT, AMBIGUITY, OUTDATED, MISSING_COVERAGE, DRIFT. Kontrakt nie ma wspólnego typu ustalenia. | Mapowanie potrzebne dopiero, gdy ustalenia `tf analyze` mają trafić do suity (np. dashboard w Suite, S7). Do tego czasu bez zmian. |
| L7 powiadomienia | **zamknięta** | Powiadamia pdi, nie tf: przypomnienia i terminy (N3), trzy poziomy (N5), adresaci z modelu operacyjnego (N1, pole `to`), wysyłka przez DI Channels. tf zgłasza bramkę (`gate.requested`), a stan przebiegu przez `run_report.py`/`suite_flush.py`. Moduł `notifier` tf zbędny. | — |
| L8 tożsamość decydującego | **częściowo** | W konsoli pdi decyzja ma `decided_by_id` z sesji suity i od 0.34.0 `authority`. W tf autor przebiegu to `git config user.name` (`run_report.py`), a decyzja zapisywana w repo ma `--by` z ręki. | Konto suity w tf: `tf login` (S4, plan `2026-12-01-suite-etap-1.md`), czeka na tożsamość i API w suicie. |
| L9 wspólna kolejność z krokami pdi | **zamknięta (zastąpiona)** | Jedna kolejność dla całej suity: plan budowy suity w pdi (`docs/plan-budowy-suity.md`, §4 i §8). K-2 zrobione (skrzynka i graf śladu w konsoli). G6/P1 i DA5 są tam jako otwarte decyzje. | — |
| L10 hook startu sesji „co czeka na mnie” | **częściowo** | SessionStart: `project_record.py --hook-session` (stan faz, punkty kontrolne `wip`), `decision_cache.py` (jedna linia o kopii decyzji), `run_report.py`; PreToolUse `agents_pause.py` (wstrzymanie agentów i zmiany z pdi). | Linia „czeka na człowieka: N bramek, wróciło: M decyzji od ostatniej sesji”. `pdi-records` nie ma dziś polecenia skrzynki; wymaga go albo API pdi (DA4). |

## Propozycja

1. Zamknąć pozycję L1–L10 w `docs/todo.md` tym przeglądem.
2. Zostawić w `docs/todo.md` jedną pozycję **„Sesja lokalna a skrzynka pdi (L3 + L10)”**: przy starcie sesji linia
   o bramkach czekających na człowieka i decyzjach, które wróciły, oraz zapis `gate.decided` do
   `changes/CHG-n/decisions.md`. Najmniejsza droga przed DA4: polecenie `pdi-records inbox --since ZNACZNIK` w pdi
   (jak `changes`, czytane przez `TF_DECISION_CACHE_CMD`); docelowo API pdi.
3. L5, L6 i L8 zostają przy swoich krokach: R2–R6 w ci_for_sdlc, S7 i S4 w planie etapu 1. Nie są osobnymi
   pozycjami.
