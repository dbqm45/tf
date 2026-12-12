# Przewodnik czytania PR

Pozycja 1 z `docs/todo.md` (2026-12-12). Deterministycznie, bez modelu i bez sieci, z tego samego diffu co triaż.

## Zakres (`risk_triage.py`, czyli `tf risk`)
- `triage()` zwraca dodatkowo `guide`:
  - `order`: grupy plików w kolejności czytania — kontrakt i specyfikacja (kategoria `spec`, `.proto`, `openapi*`,
    `contracts/`, `schemas/`), testy, kod, konfiguracja i wdrożenie (`deploy`, manifesty zależności), dokumentacja;
    puste grupy pominięte; w grupie pliki od największej zmiany (`git diff --numstat`, dodane + usunięte; binarne 0);
  - `focus`: 2–3 miejsca do uważnego przejrzenia — najpierw pozycje wysokie triażu (najpierw kategorie `owner_gate`,
    potem osłabione testy, potem reszta; jeden wpis na plik), dopełnione największymi zmianami w kodzie
    (powód: „the largest code change: N lines”); dokumentacja i manifesty nigdy; przy zmianie jednego pliku — jeden.
- `--md` (opis PR, `run_state.py` dokłada go do sekcji ryzyka): podsekcja `### How to read` — numerowana kolejność
  (grupa: pliki, najwyżej 5 na grupę, „+N more”) i „Look closely at” z plikiem i powodem.
- `--json`: pole `guide`. Wynik nadal doradczy (kod wyjścia 0).
- Poza zakresem: kolejność według zależności importów (wymaga parsera języka).

## Testy (najpierw czerwone)
- `test_risk_triage.py` R-guide-1..4: kolejność grup (spec → testy → kod → CI → docs) i sortowanie po rozmiarze;
  focus z plikiem auth przed osłabionym testem i dopełnieniem największym kodem, bez docs; najwyżej 3 wpisy;
  sekcja `How to read` w Markdown.

## Dokumentacja
- Docstring `risk_triage.py`, `GUIDE.md` (sekcja `tf risk`), `PUBLIC_API.md` (pole `guide`), `docs/todo.md`,
  `docs/todo-archiwum.md`.
