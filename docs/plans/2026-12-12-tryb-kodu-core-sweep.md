# Tryb kodu w `core-sweep`

Część B pozycji „Wzorce bazowe projektu i tryb kodu w `core-sweep`” (`docs/todo.md`, 2026-12-12). Opiera się na
`patterns` (część A, `.tf/factory/patterns.py`). Raport dla człowieka, bez poprawek.

## Zakres
- `sweep_scan.py scan`: rodzaj `off-pattern` — plik dodany lub zmieniony od ostatniego raportu
  (`.tf/reports/sweep-<data>.json` sprzed dziś; bez raportu `--since-months`), pasujący do `when_paths` wpisu
  `patterns`, bez samego pliku-wzoru; fakty: ostatni commit, `concern`, `baseline`, `since`. Skrypt nie ocenia.
  Bez `patterns` albo bez silnika `patterns.py` — brak trybu. `apply` traktuje je jak edycję ręczną (bez archiwum).
- `core-sweep/SKILL.md`: wiersz tabeli rodzajów, słowa kluczowe; `references/code-mode.md`: faza 2 (tani agent
  porównuje z wzorcem, `plik:linia` po obu stronach; styl to nie wzorzec), faza 3 (niezależne sprawdzenie), faza 4
  (Conflicts: człowiek decyduje — zmiana kodu zadaniem albo zmiana wzorca w `patterns`).
- Scenariusz oceny `kod-odbiega-od-wzorca` (bez uruchamiania modelu).

## Testy (najpierw czerwone)
- `test_sweep_scan.py` krok 9: tylko plik zmieniony po ostatnim przeglądzie w ścieżkach sprawy, z wzorcem i datą;
  tekstowe wyjście; bez `patterns` — brak kandydatów.
