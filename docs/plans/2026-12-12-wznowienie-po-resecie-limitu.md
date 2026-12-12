# Wznowienie kolejki po resecie limitu konta (`tf work --drain --resume-after-reset`)

Pozycja 1 z `docs/todo.md` (2026-12-12).

## Zakres (`work.py`)
- `reset_time(text, now)`: godzina resetu z komunikatu limitu — `…|<epoch>` albo `resets 3pm`, `resets 3:30pm (Europe/Warsaw)`,
  `resets 14:00 (UTC)`; bez strefy — strefa systemu; godzina już miniona → następny dzień; brak → None.
  [unverified] dokładna postać komunikatów CLI zmienia się między wersjami — stąd kilka wzorców i jawne „nieznana”.
- Limit w `--drain`: zapis `.tf/work-limit.json` (`at`, `key`, `reset_at` albo null, `message`, `budget`, `parallel`,
  `max_total`, `spent`, `base`), wiersz z godziną resetu i poleceniem wznowienia; `reset_at` także we wpisie `drain`.
- `--drain --resume-after-reset [--max-wait-hours N]` (domyślnie 12): bez zapisu albo bez godziny → odmowa (2);
  reset dalej niż N godzin → odmowa; inaczej czeka do resetu + margines (`TF_WORK_RESET_MARGIN_S`, domyślnie 120 s,
  zmienna dla testów) i drenuje z ustawieniami z zapisu (`--budget`, `--parallel`, `--base` z wiersza poleceń mają
  pierwszeństwo), z limitem całości pomniejszonym o wydane; zapis usuwany przed startem.

## Testy (najpierw czerwone)
- `test_work_drain.py` D-22..27: wzorce godziny; zapis po limicie; odmowy (brak zapisu, nieznana godzina, za daleko);
  wznowienie po minionym resecie (zadania wzięte, limit całości 8 z 9, zapis usunięty); krótkie czekanie.
