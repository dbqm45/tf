# Poprawki z dogfood `tf work` (2026-12-12)

Źródło: `docs/evals/2026-12-12-dogfood-tf-work.md`, pozycja 1 w `docs/todo.md`.

## 1. `tf work`: skaner przed startem agenta

Problem: bez semgrep i bez decyzji `security.scanner off` każdy przebieg płaci za start agenta i staje na §0 (w `--auto`
agent nie może zapytać). Przy `--drain` koszt mnoży się przez liczbę zadań.

Zmiana: `work.py` przed kolejką (`--once`, `--drain` przez `--once`, rundy PR, także `--dry-run`) uruchamia sprawdzenie
pętli `security_scan.py scanner` z instalacji projektu (`.claude/skills/tf/scripts/` albo `.tf/plugin/skills/tf/scripts/`).
Kod 1 (brak skanera, brak decyzji) → odmowa, kod 2, bez agenta, z poleceniem instalacji albo decyzji. Brak skryptu
albo błąd uruchomienia → bez odmowy (pętla i tak sprawdzi to sama).

Testy: `test_work_once.py` W-scan (brak skanera → kod 2, agent nie ruszył; decyzja człowieka → przebieg rusza);
pomocnicze `env()` w testach `tf work` dostają atrapę semgrep (`TF_SCAN_PATH`), żeby nie zależały od maszyny.

## 2. `tf init`: testy `unittest` w Pythonie

Problem: projekt z `tests/test_*.py` bez `pyproject.toml`, `requirements*.txt`, `setup.py` i `pytest.ini` nie jest
rozpoznany jako Python → „brak polecenia testów”, bramka jakości wyłączona. Do tego `python3 -m unittest` bez
argumentów nie znajduje testów w `tests/` bez `__init__.py` (Python 3.13: „NO TESTS RAN”).

Zmiana (`core/factory/knowledge/project.py` `_python`): katalog `tests/` albo `test/` z plikami `test*.py` wystarcza do
rozpoznania Pythona; polecenie `python3 -m unittest discover -s <katalog>`, gdy katalog nie jest pakietem (bez
`__init__.py`); z pakietem zostaje `python3 -m unittest`. pytest wykryty jak dotąd ma pierwszeństwo.

Testy: `test_project_setup.py` O-5b (bez manifestu, `tests/` bez `__init__.py` → `discover -s tests`), O-5c
(`pyproject.toml` bez pytest, pakiet `tests/` → `python3 -m unittest`), O-5d (`tests/` bez plików `test*.py` → nic).
