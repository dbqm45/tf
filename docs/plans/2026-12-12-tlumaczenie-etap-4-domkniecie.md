# Tłumaczenie, etap 4: domknięcie

Pozycja z `docs/todo.md` (2026-12-12). Otwarte punkty etapu 4 w archiwum sprawdzone w kodzie.

## Zakres
- `qa-test-design`: szablon `templates/test-strategy.md` po angielsku; profile bazy testów (`none`/`sparse`/
  `substantial`), stany faz (`not started` → … → `done`), „Review results”, „Recipes”, `TBD — phase N` w
  `references/project-test-strategy.md`. Żaden skrypt ich nie czyta (grep). Kontrola: `translation_check` (różnice
  tylko w przetłumaczonych wartościach), bramka skilla w obszarze pack-it. Bez modelu (szablon, nie instrukcje).
- `modes/mode-pdi/tests/test_triage_pdi.py`: brief w danych testu z nagłówkiem „Brief for the implementer”.
- Archiwum: odhaczone punkty zrobione w 4f–4i, archiwa po polsku (decyzja 4j); prompty sędziego → „Czeka na
  właściciela” razem z pomiarem sędziego.
- `docs/todo.md`: pozycja odłożona „Wzorce bazowe… / granice architektury” wraca (warunek: pusta lista).

## Testy
- `test_triage_pdi.py` 38/38, `skill_gate.py qa-test-design`, `workspace.py check --changed-from origin/main`.
