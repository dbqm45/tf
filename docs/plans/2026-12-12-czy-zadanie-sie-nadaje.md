# Lista „czy zadanie się nadaje” w `tf work --drain --dry-run`

Pozycja 1 z `docs/todo.md` (2026-12-12); punkty z `core-async-delegation` §1.

## Zakres (`work.py`, tylko podgląd — nic nie blokuje)
- Raz na partię: odwracalność (każdy przebieg kończy się gałęzią i PR, nigdy scaleniem) i sekrety przekazane agentowi
  (`TF_WORK_ENV_ALLOW`: nazwy wyglądające na sekret — TOKEN, KEY, SECRET, PASSWORD, CREDENTIAL; bez wartości).
- Na zadanie: kryterium ukończenia (`spec.md`: liczba AC-n; brak specyfikacji → „?”, pisze ją pętla), zakres plików
  (`plan.md`: liczba plików; brak planu → „?”), produkcja (zgoda flagi na środowisko produkcyjne → „✗”).
- Format: `✓` / `✗` / `?` i krótki powód pod zadaniem.

## Testy (najpierw czerwone)
- `test_work_drain.py` D-28..30: zadanie ze specyfikacją i planem; zadanie bez nich („?”); zadanie ze zgodą na prod („✗”);
  wiersz sekretów z nazwą `GITHUB_TOKEN` i bez wartości.
