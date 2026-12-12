# Interwencje człowieka na zadanie w `tf metrics`

Pozycja 1 z `docs/todo.md` (2026-12-12). Tani wskaźnik autonomii z danych, które fabryka już zapisuje.

## Zakres
- `run_state.py`: `close_wait` zapisuje w `waits` kod STOP-u (`code`) — dziś ginie przy wyjściu z oczekiwania.
- `metrics.py`:
  - `task_runs` dodaje do przebiegu: `auto`, `stops` (kody STOP z `waits` i otwarty STOP), `answers` (wpisy
    `answer` człowieka `human:*` w `events.jsonl` zadania), `area_approvals` (zgody z bramki obszarów);
  - `interventions(runs, start, end)`: zadania rozpoczęte w oknie, STOP-y (z podziałem na kody; stary wpis bez kodu →
    `unknown`), odpowiedzi, rewizje planu, zgody obszarów, interwencje na zadanie, zadania bez interwencji (zgoda na
    plan się nie liczy — to bramka z założenia) i ich odsetek; osobno zadania w Auto;
  - `compute` → `w["interventions"]`; raport: sekcja „Human interventions per task”.
- Poza zakresem (zostaje w `docs/todo.md`): komentarze ludzi w PR i PR bez udziału człowieka (GitHub API),
  przejęcia zadania przez człowieka (brak zapisu).

## Testy (najpierw czerwone)
- `test_metrics.py` M-12: przebiegi z STOP-ami (kod i stary bez kodu), otwartym STOP-em, odpowiedzią człowieka
  i odpowiedzią procesu (nie liczy się), zgodą obszaru, rewizją; okno bazowe; zadanie bez interwencji; raport .md.
- `test_loop_composite.py` C-15f: po STOP-ie `permissions` i zgodzie `waits` ma wpis `needs: stop`, `code: permissions`.

## Kolejność
plan → testy (czerwone) → `run_state.close_wait` → `metrics.py` → PUBLIC_API/docstring → bramki → todo.
