# Udział człowieka w PR w `tf metrics`

Pozycja 1 z `docs/todo.md` (2026-12-12), bez przejęć (osobna pozycja: najpierw zapis przejęcia).

## Zakres
- `pr_history`: `gh pr list --json` dostaje pola `comments,reviews`.
- Głos człowieka w PR: komentarz albo recenzja, której autor nie jest botem (`is_bot`, login z `[bot]` albo `app/`)
  i której treść nie ma znacznika `<!-- tf:pr-round -->` (odpowiedzi fabryki w rundach PR). Fabryka pisze z konta
  człowieka, więc autor nie rozstrzyga; komentarz agenta bez znacznika liczy się jako ludzki — raport to mówi.
- `_window`: dla PR scalonych w oknie `human_comments`, `prs_without_human`, `prs_without_human_rate`; bez tych pól
  w historii (starszy `gh`) → brak danych (None), nie zero.
- Raport: wiersze w tabeli PR; PUBLIC_API; todo (przejęcia jako nowa pozycja).

## Testy (najpierw czerwone)
- `test_metrics.py` M-13: atrapa `gh` zwraca komentarze tylko, gdy `--json` o nie prosi; komentarz człowieka,
  odpowiedź ze znacznikiem, bot, recenzja APPROVED w oknie bazowym; historia bez pól → None; wiersze raportu.
