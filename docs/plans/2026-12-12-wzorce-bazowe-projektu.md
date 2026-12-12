# Wzorce bazowe wskazane przez projekt

Część A pozycji „Wzorce bazowe projektu i tryb kodu w `core-sweep`” (`docs/todo.md`, 2026-12-12). Dziś `tf init`
sam znajduje pliki-wzory (`repo-recipes`), a zwiadowca podaje wzór na kawałek; brakuje wzorców wybranych przez
człowieka i podania ich zadaniu, gdy dotyka danej sprawy. Deterministycznie, bez sieci i bez modelu.

## Zakres
- Klucz `patterns` w konfiguracji (warstwy jak reszta; zwykle `.tf/config/config.yaml`):
  `patterns: {<sprawa>: {file: <ścieżka>, when_paths: [<glob>, …], note: "<krótko, co w nim naśladować>"}}`;
  nazwa sprawy: małe litery, cyfry, `-`. Domyślnie `{}` w `core/factory/config.yaml` (z komentarzem i przykładem).
- Nowy silnik `core/factory/patterns.py`:
  - `load(root)` → (wpisy, błędy); błędny wpis (bez `file`, zły typ) zgłoszony i pominięty;
  - `hint --files a,b` → dla wpisów, których `when_paths` pasuje do któregoś pliku: `Baseline pattern for <sprawa>:
    follow <file> (<note>) — chosen by the project (patterns)`; bez dopasowania nic;
  - `check` → `⚠ patterns: <sprawa>: <file> does not exist` (kod 1), błędy wpisów; `✓`/nic przy braku konfiguracji;
  - `--json` dla `hint` i `check`.
- `run_state.py plan` (po `--rigor`): `patterns.py hint --files <pliki planu>` — wypisuje linie wzorców.
- `tf init`: `repo-recipes` zaczyna się sekcją „Baseline patterns (chosen by the project)” z wpisami; powstaje też,
  gdy wykrytych wzorów nie ma, a wpisy są.
- `tf doctor`: wynik `patterns.py check` jako ostrzeżenie (wynik doktora bez zmian).

## Testy (najpierw czerwone)
- `core/tests/test_patterns.py` PT-1..6: wczytanie i błędne wpisy; dopasowanie `when_paths` (z `**`); brak
  dopasowania; `check` z nieistniejącym plikiem; `--json`; `run_state.py plan` i `tf doctor` wołają silnik (źródło).
- `test_repo_init.py` R-patterns: `repo-recipes` z sekcją wzorców bazowych przed wykrytymi.

## Dokumentacja
- `PUBLIC_API.md` (klucz, polecenia), `GUIDE.md` „What can I set”, `tf-task/references/repo-knowledge.md` (zwiadowca
  i plan biorą wzorzec bazowy przed wykrytym), `docs/todo.md`, archiwum.
