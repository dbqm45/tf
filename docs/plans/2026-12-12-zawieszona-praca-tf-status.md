# Zawieszona praca w `tf status`

Pozycja 1 z `docs/todo.md` (2026-12-12). Z zapisanych znaczników czasu, bez nowego zapisu i bez sieci.

## Zakres (`task_state.py list`, czyli `tf status`)
- Wiek zadania (`task.json` `created`) i bezczynność (od ostatniego śladu: `task.json` `updated`, `run.json`
  `updated_at`, `needs_at`, oś czasu przebiegu).
- Zawieszone (próg `--stalled-days`, domyślnie 3; zadania zamknięte i przebiegi `done` pomijane), pierwszy pasujący powód:
  czekanie na człowieka dłużej niż próg; etap PR bez śladu ruchu; przebieg zatrzymany bez następnego kroku (nie `done`,
  nie czeka); bez zmian.
- Wyjście: w wierszu zadania „age Nd · idle Md”, pod nim „⚠ stalled: …”; na końcu liczba zawieszonych;
  `--stalled` pokazuje tylko je („raport zawieszonych”); `--json`: `age_days`, `idle_days`, `stalled`.
- Poza zakresem: odczyt ruchu w samym PR na GitHubie (sieć) — PR bez ruchu liczony z zapisów fabryki; mówi to
  komunikat.

## Testy (najpierw czerwone)
- `test_task_state.py` TS-64..67: czekanie 4 dni, PR 6 dni, świeże zadanie; `--stalled`; `--stalled-days 7`; `--json`.
