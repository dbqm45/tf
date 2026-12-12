# Bramka obszarów w `tf risk` / `tf-task` (2026-12-12)

Źródło: `docs/todo.md` („`tf risk`: bramka według rodzaju zmiany”), archiwum „Walidacja ustaleń audytu…” (Kikimora:
migrację bazy wdrożono przez fabrykę i nikt z inżynierów o tym nie wiedział).

## Stan dziś (sprawdzony w kodzie)
- `risk_triage.py` ocenia `auth`, `payments`, `schema`, `deploy`, `spec` jako wysokie; wynik jest doradczy, trafia do
  opisu PR (`run_state.py pr-body`).
- `core-git-workflow` zaleca CODEOWNERS i ochronę gałęzi, ale żaden skrypt fabryki nie czyta CODEOWNERS.
- `close` w Auto zatrzymuje się na pushu tylko przy domyślnym `git_push: confirm`; przy `allow` gałąź z migracją idzie
  do PR bez wskazania właściciela obszaru. To, kto zlecił zadanie, nie ma tu znaczenia — i nie powinno.

## Zmiana
1. `risk_triage.py`: kategorie z bramką `autonomy.triage.owner_gate` (domyślnie `schema`, `auth`); dla każdego pliku
   takiej kategorii właściciele z CODEOWNERS (`.github/`, korzeń, `docs/`; ostatnie dopasowanie wygrywa), pole `owners`
   i `unowned` w `--json`, sekcja „Area owners” w `--md`.
2. `run_state.py close`: gałąź z plikami kategorii z bramką →
   - w Auto: STOP `permissions` przed etapem PR, z listą plików i właścicieli (brak właściciela → „dopisz CODEOWNERS
     albo zatwierdź”), chyba że zadanie ma zapis zgody: `run_state.py area-approve <katalog> --by human:<id>`
     (reguła `ask` w ustawieniach, jak `skill_audit.py --record`; zgoda wiąże się z odciskiem listy plików — nowy plik
     w obszarze wymaga nowej zgody);
   - bez Auto: człowiek jest obecny — `close` wypisuje właścicieli, opis PR ma sekcję i podpowiedź `--reviewer`.
3. Dokumentacja: `tf-task` §4, `PUBLIC_API.md`, `core-git-workflow` (bramka fabryki uzupełnia, nie zastępuje ochrony
   gałęzi).

## Testy (najpierw czerwone)
- `test_risk_triage`: CODEOWNERS → `owners`, brak → `unowned`, ostatnie dopasowanie wygrywa, `owner_gate` z konfiguracji.
- `test_loop_composite`: Auto + migracja → STOP `permissions`; po `area-approve` → przechodzi; nowy plik migracji po
  zgodzie → znowu STOP; tryb normalny → bez STOP, właściciele w opisie PR.
- `test_settings_coverage`: `area-approve` w `ask`.
