# Powiadomienie o STOP z treścią przy `tf work`

Pozycja 1 z `docs/todo.md` (2026-12-12). Dziś STOP zadania z kolejki widać tylko w `tf status` w jego worktree
(i jako `task.stop` do DI Suite, gdy projekt wysyła).

## Zakres (`work.py`)
- Po przebiegu agenta `stop_summary(worktree, key)`: z `run.json` worktree (etap `needs`) i komunikatów pętli
  (`stop_messages.json`): kod, co się stało (`co`), powód (`stop_text`), czego potrzeba (`potrzeba`), pytanie,
  zalecana odpowiedź, co potem; zgoda na plan — osobny tekst.
- `run_once`: wiersze „⏸ STOP <KEY> …” w wyjściu, pole `stop` we wpisie `end` dziennika `work.jsonl`, powiadomienie.
- Kanał wybrany przez człowieka: zmienna środowiskowa `TF_WORK_NOTIFY` (polecenie, dzielone jak linia powłoki,
  bez powłoki; treść na stdin, `TF_NOTIFY_KEY` / `TF_NOTIFY_CODE` w środowisku; 30 s). Nie z `config.yaml`: plik
  z repozytorium przyszedłby z cudzym PR i mógłby wysyłać treść zadań gdzie indziej (jak `TF_WORK_ENV_ALLOW`).
  Błąd kanału → ostrzeżenie, przebieg idzie dalej.
- `--drain`: podsumowanie kończy lista „waiting for you” (klucz, co, pytanie).

## Testy (najpierw czerwone)
- `test_work_drain.py` D-18..21: dwa zadania kończą STOP-em → dwa powiadomienia z kluczem, powodem i tym, czego
  potrzeba; lista w podsumowaniu i `stop` w dzienniku; błędny kanał → ostrzeżenie, kod 0; bez zmiennej → bez
  powiadomień, lista zostaje.
