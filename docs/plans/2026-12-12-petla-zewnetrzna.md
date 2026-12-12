# Pętla zewnętrzna dla drogich sprawdzeń

Pozycja 1 z `docs/todo.md` (2026-12-12). Bez nowego kodu: mechanizm już jest (`finish-slice` w kawałku, `close` z pełną
suitą, `loop.extra_steps` z `before: pr`); brakuje opisu, które sprawdzenie należy do której pętli, i miejsca projektu
w dokumentacji tf-task i GUIDE (`loop.extra_steps` opisane dotąd tylko w PUBLIC_API, config.yaml i docstringu skryptu).

## Zakres
- `tf-task/references/verify-scope.md`: sekcja `## Inner and outer loop` — tabela: pętla wewnętrzna (każdy kawałek:
  test czerwony→zielony, wąski `verify`/`related`, skan bezpieczeństwa, bramka jakości przy końcu tury), pętla
  zewnętrzna (raz na PR, w etapie 4: panel przy full, „try it as a user”, pełna suita w `close`, kroki
  `loop.extra_steps` z `before: pr`, recenzja AI na PR); zasada: drogie (minuty, płatne, sieć) → zewnętrzna; miejsce
  projektu: `loop.extra_steps` z przykładem testów mutacyjnych (`when_paths`, `required: false` na start); nigdy
  w `finish-slice --command`.
- `tf-task/SKILL.md`: odsyłacz przy „`close` runs the full suite” (skrócić inną linię, limit 15 000 znaków).
- `GUIDE.md` „What can I set”: wiersz `loop.extra_steps`.
- Scenariusz oceny w `core/tests/skill_evals/tf-task.json` (bez uruchamiania modelu).

## Testy (najpierw czerwone)
- `test_tf_skill.py` T-42: sekcja w verify-scope.md z `extra_steps`, `before: pr`, `finish-slice`, `close`; odsyłacz
  w SKILL.md; wiersz w GUIDE.md.
