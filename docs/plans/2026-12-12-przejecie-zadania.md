# Przejęcie zadania przez człowieka

Pozycja 1 z `docs/todo.md` (2026-12-12).

## Zakres
- `run_state.py takeover <katalog> --by human:<id> [--reason "…"]` (reguła `ask`): człowiek kończy zadanie ręcznie.
  Zamyka oczekiwanie (`close_wait`), zapisuje `run.json` `takeover` `{by, at, reason, stage}` (etap przed przejęciem),
  wpis `takeover` w `events.jsonl` zadania i ustawia etap `done` — pętla i `tf work` już go nie ruszają. Odmawia bez
  `human:<id>` i dla zadania już zakończonego.
- `metrics.py`: `task_runs` → `takeover`; `interventions` → `takeovers` (wlicza się do interwencji); wiersz raportu.
- Dokumentacja: `modes-and-stops.md` (człowiek mówi „dokończę sam”), docstring `run_state.py`, PUBLIC_API.
  Bez zmian w `tf-task` SKILL.md (na limicie znaków).

## Testy (najpierw czerwone)
- `test_checkpoint.py` CP-9: odmowa bez człowieka; zapis, etap `done`, wpis w events.jsonl; odmowa drugiego przejęcia;
  reguła `ask`.
- `test_metrics.py` M-12: przebieg z przejęciem w oknie bieżącym.
