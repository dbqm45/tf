# Zaufani autorzy zgłoszeń przy pracy bez nadzoru (`tf work`)

**Zrobione 2026-12-11** według planu wykonania niżej.

Data: 2026-12-11. Źródło: `docs/todo.md` („zaufani autorzy zgłoszeń przy pracy bez nadzoru”).

## Problem
`tf work` bierze każde zadanie w trybie `auto` (`work.py` `refusal`). Proces fabryki sam tryb tylko obniża, ale
styl `autonomous` (`task.default_mode: auto`) daje `auto` każdemu nowemu zadaniu bez zgody człowieka na to zadanie.
Zgłoszenie z trackera napisane przez kogokolwiek trafia wtedy do pracy bez nadzoru. Treść zgłoszenia jest już
traktowana jako dane; brakuje filtra *czyje* zgłoszenie może iść bez nadzoru.

## Stan (sprawdzony w kodzie 2026-12-11)
- `intake.py` `fetch_github` / `fetch_jira` czytają zgłoszenie skryptem; autora i etykiet nie zapisują.
- `task_state.py start` zapisuje `mode` (z `--mode` albo z `task.default_mode`), bez `mode_by`; `tf task mode`
  zapisuje `mode_by: human`.
- `work.py` `refusal`: tylko `mode == "auto"`; `mode_by` sprawdza wyłącznie `waits_for_human` (plan czekający na zgodę).

## Decyzje człowieka (2026-12-11)
- Puste listy zaufanych = **ściśle**: zadanie z trackera w `auto` bez zgody człowieka nie idzie bez nadzoru.
- Ręczne `auto` od człowieka (`tf task mode <KEY> auto`, `tf task start … --mode auto`, `/tf-task <KEY> --auto`)
  **omija** filtr: człowiek przeczytał zadanie i bierze odpowiedzialność.

## Plan wykonania (przed kodem)
1. **`task_state.py start`:** `--mode` podane jawnie → `mode_by: human`; tryb z `task.default_mode` →
   `mode_by: style`. Nowe polecenie `origin <KEY> --tracker <github|jira> [--author <id>]… [--label <nazwa>]…`
   zapisuje `origin` w task.json (`tracker`, `authors`, `labels`, `at`).
2. **`intake.py`:** `fetch_github` zwraca `authors` (`user.login`) i `labels` (`labels[].name`); `fetch_jira` pyta
   też o pola `reporter,labels` i zwraca `authors` (`accountId`, `name`, `emailAddress` — te, które są) i `labels`.
3. **`run_report.py start --from-tracker`:** po utworzeniu zadania wywołuje `task_state origin` z tym, co zwrócił
   skrypt (model czytający zgłoszenie przez MCP niczego tu nie zapisuje — wtedy autor jest nieznany).
4. **`work.py` `refusal`:** zadanie w `auto`, którego `mode_by` nie jest `human`, nie jest wycinkiem pdi (`change`)
   i nie ma klucza lokalnego (`T-<data>-…`) → wymaga autora z `work.trusted_authors` albo etykiety z
   `work.trusted_labels` (bez rozróżniania wielkości liter). Inaczej odmowa: kto jest autorem (albo „autor nieznany”),
   czego brakuje i polecenie `tf task mode <KEY> auto`.
5. **`config.yaml`:** `work.trusted_authors: []`, `work.trusted_labels: []` z komentarzem: lista przychodzi z
   repozytorium (jak cała sekcja), więc zmiana listy w cudzym PR wymaga przeglądu jak każda zmiana konfiguracji.
6. **Dokumentacja:** docstring `work.py`, `docs/todo.md`.

## Testy
- `test_task_state.py`: `start --mode auto` → `mode_by: human`; bez `--mode` → `mode_by: style`; `origin` zapisuje pola.
- `test_github_fetch.py` (atrapa `gh` na PATH) i `test_jira_fetch.py` (lokalny serwer): autor i etykiety, `origin`
  w task.json po `start --from-tracker`; w Jirze identyfikatory, nie nazwa wyświetlana.
- `test_work_trusted.py` (TW-1…TW-8): `auto` ze stylu, autor spoza listy → odmowa z autorem i poleceniem; autor z listy
  → bierze; etykieta z listy → bierze; brak `origin` (autor nieznany) → odmowa; `tf task mode … auto` → bierze;
  klucz `T-…` ze stylu → bierze.
- Istniejące testy `tf work` tworzą zadania z `--mode auto` (człowiek), więc działają bez zmian.

## Uzupełnienie: komentarze w rundach PR (`tf work --prs`, 2026-12-12)
**Problem.** `pr_signals` (`work.py`) bierze do `pr-signals.json` komentarz każdego człowieka; odsiewa tylko boty i
własne odpowiedzi fabryki. Na publicznym repo obca osoba może komentarzem uruchomić rundę i sterować agentem.

**Sygnał zaufania.** GitHub podaje związek autora z repozytorium (`authorAssociation` w `gh pr view`,
`author_association` w REST; sprawdzone 2026-12-12 na `dbqm45/tf`: `OWNER`). `OWNER`, `MEMBER` i `COLLABORATOR` mają
już prawo zapisu, więc nie wymagają listy. Do tego `work.trusted_authors` (te same co dla zgłoszeń) i zalogowany
użytkownik `gh` (`gh api user`: człowiek, który uruchamia `tf work`).

**Plan wykonania (przed kodem).**
1. `pr_signals`: każdy komentarz człowieka dostaje `trusted` (związek, lista albo zalogowany użytkownik; bez rozróżniania
   wielkości liter). Komentarz niezaufany zostaje w pliku bez treści: `body` zamienione na notkę „dla człowieka”.
   Boty bez zmian.
2. `run_prs`: komentarz niezaufany sam nie uruchamia rundy; wypisuje się jako „komentarz od autora spoza zespołu — dla
   człowieka” z adresem. Przy rundzie z innego powodu trafia do pliku (bez treści) i do `seen`.
3. `references/pr-round.md`: komentarz z `trusted: false` nie ma treści — bez odpowiedzi, bez czytania go przez `gh`;
   wymieniony w podsumowaniu dla człowieka. Zmiana skilla: najpierw scenariusz ewaluacji tf-task, `skill_gate`, sync.
4. Testy `test_work_prs.py`: P-15 komentarz od `NONE`/`CONTRIBUTOR` bez listy → bez treści, bez rundy, wypisany;
   P-16 ten sam autor w `work.trusted_authors` → treść i runda; P-17 `MEMBER` → zaufany bez listy; istniejące
   atrapy dostają `authorAssociation`, jak w prawdziwym `gh`.
