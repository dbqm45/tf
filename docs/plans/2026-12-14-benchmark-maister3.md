# Plan: benchmark tf i Maister 3 od zgłoszenia do zmiany (2026-12-14)

Zgoda właściciela 2026-12-14 („zrób benchmark z maister”); pozycja z `docs/todo.md` z szacunkiem 8–15 USD. Limit
całości: **15 USD** (`--max-total-usd`). Protokół: `docs/evals/protokol-porownania-przeplywow.md`.

## Warunki
- **Maister v3.1.0** (SkillPanel/maister, MIT, commit 2e432e7, 2026-12-05) — najnowszy z linii 3.x. Wtyczka przez
  `--plugin-dir`, bez instalacji w fabryce. Audyt `skill_audit.py`: 22 skille, 1 ustalenie wysokiej wagi (serwer
  podglądu makiet `mockup-studio` nasłuchuje na 127.0.0.1, bez sieci zewnętrznej), 38 średnich, 59 niskich; hooki
  przeczytane (blokada destrukcyjnych poleceń, przypomnienia, wykrycie dwóch edycji wtyczki) — bez sieci.
- **Zgłoszenia** (3 z 3 grup protokołu; ten sam fixture, ta sama treść, ukryty test jako ocena obiektywna):
  - `LOOP-005` — błąd, fakty w zgłoszeniu (node-tasks, `priority_case`);
  - `LOOP-004` — filtr i eksport CSV, krótkie rozpoznanie (node-tasks, `filter_csv`);
  - `LOOP-011` — korekta faktury, kontekst spoza zgłoszenia („Unchanged”, podłożony błąd; node-invoices,
    `corrections`).
- **Jednakowe:** `claude -p`, model Sonnet, `acceptEdits`, bez pytań do człowieka, limit na przebieg jak w scenariuszu.
  tf: `/tf-task … --auto` (akceptacja planu jak w `LOOP-011`). Maister: `/maister:development <zgłoszenie>` w kopii
  fixture'u bez fabryki, z poleceniem pracy bez człowieka (na każdej bramce opcja zalecana, bez push i PR).
  Maister bez `/maister:init` (koszt i czas inicjalizacji to osobny pomiar); pilot pokazał, że przebieg działa bez niej.
- **Ocena:** ukryty test (obiektywnie) i ślepa ocena diffów (agent bez klucza; diffy bez plików przebiegu, bo
  przebiegi są w osobnych repozytoriach, a `tools/flow_compare.py` porównuje gałęzie jednego).

## Zmiany w `tools/stress` (TDD, bez sieci w testach)
1. Układ `layout: bare` — fixture w repozytorium gita bez instalacji fabryki i bez `tf init` (test S-13).
2. Pole scenariusza `plugin_dir` z rozwinięciem zmiennych środowiska (`$TF_STRESS_MAISTER`) → `--plugin-dir`; bez
   ustawionej zmiennej scenariusz kończy się błędem konfiguracji, a nie przebiegiem bez wtyczki (test S-14).
3. Biblioteka `tools/stress/library/bench.yaml`: `BENCH-M-005`, `BENCH-M-004`, `BENCH-M-011` — te same zgłoszenia
   i ukryte testy co `LOOP-*`, `mode: plain`, `layout: bare`.
4. `docs/stress.md`: jak uruchomić benchmark.
5. Po pilocie: pole `allow` (projekt `bare` dostaje ogólne reguły poleceń tf i zgodę na silnik wtyczki; bez nich
   sesja bez człowieka odrzucała `node` i `git`) i jeden koszt na proces `claude` w profilerze (S-5j).

## Kolejność przebiegów
1. Pilot: `BENCH-M-005` (najtańszy) — czy Maister kończy bez człowieka, ile kosztuje.
2. Po pilocie, w limicie: pozostałe przebiegi Maistera i tf (`LOOP-005`, `LOOP-004`, `LOOP-011` z `main`).
3. Raport `docs/evals/2026-12-14-benchmark-maister3.md` z danymi w `docs/evals/2026-12-14-benchmark-maister3/`.
