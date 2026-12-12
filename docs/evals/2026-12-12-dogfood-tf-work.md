# Dogfood: `tf work --once` na prawdziwym zadaniu (2026-12-12)

Cel: sprawdzić, czy bramki dodane 2026-12-11/12 (test odtwarzający błąd, test-fit, werdykt skilli, filtr autorów,
zgoda na nakładki) nie blokują się nawzajem w całym przebiegu „zadanie → PR”, bez nadzoru.

Projekt testowy: mała biblioteka Pythona `textstats` (2 funkcje, 2 testy `unittest`, bez `pyproject.toml`), git bez
zdalnego repo, fabryka 25.10.0 zainstalowana prywatnie (`--packs none`), `tf init --yes --offline`. Zadanie lokalne:
`tf task start T-20261212-word-count --title "word_count counts empty strings …" --weight light --mode auto`, potem
`tf work --once --budget 3`. Model: domyślny sesji, limit przebiegu 3 USD.

## Przebieg 1 (main 25.10.0): STOP na starcie, 0,35 USD

1. **Błąd:** `run_report.py start --begin` uznał folder zadania (`docs/project/changes/<KEY>/task.json`, utworzony
   przez `tf task start` i skopiowany przez `tf work` do worktree jako nieśledzony) za zmianę człowieka → STOP
   „working tree is not clean”. Udokumentowana droga `tf task start … --mode auto` + `tf work` zawsze tu stawała,
   chyba że człowiek najpierw zacommitował folder zadania. **Naprawione:** folder własnego zadania (`--key`) nie
   liczy się do brudnego drzewa; inny plik człowieka dalej zatrzymuje (`test_loop_composite.py` C-13, C-13b).
2. **Błąd:** `intake.py resolve <KEY>` dla zadania bez przebiegu i bez planu mówił „resume … read plan.md”; agent
   tracił tury (`ls`, `git status`, `--help`), zanim sam wymyślił `start --key`. **Naprawione:** takie zadanie dostaje
   `run: new` i gotowe polecenie `run_report.py start "<title>" --key <KEY> --story-file .tf-story.md --begin …`
   (`test_intake.py` I-17e).
3. **Tarcie:** brak semgrep. Agent zapowiedział drugi STOP (w `--auto` nie może zapytać). `tf work` mógłby to
   sprawdzić przed startem agenta, bez kosztu → **naprawione** w kolejnym kroku (`docs/plans/2026-12-12-poprawki-dogfood.md`).
4. **Tarcie:** `tf init` nie rozpoznał `python3 -m unittest discover -s tests`, więc bramka jakości została wyłączona
   → **naprawione** tamże (także `python3 -m unittest` bez `discover` nie znajdował testów w `tests/` bez `__init__.py`).

## Przebieg 2 (z poprawkami 1–2, semgrep zainstalowany): do PR, 0,44 USD, 48 s

- Test przed kodem: trzy testy na kryteria (czerwone 3/5 na starym kodzie), poprawka `text.split(" ")` →
  `text.split()`, cały zestaw zielony, skan bezpieczeństwa i przegląd zakresu bez uwag, commity
  `fix(textstats): …` i `docs(task): …`.
- STOP na PR: brak zdalnego repo — poprawne zachowanie w projekcie testowym.
- Agent zauważył poza zakresem niezgodność docstringu `top_words` z kodem i odłożył ją do `parked.md` (KISS).
- Bramki nie blokowały się nawzajem. Waga podniesiona przez pętlę z `light` na `normal` (dozwolony kierunek).

Środowisko: ostrzeżenie Claude Code o braku `bwrap`/`socat` (piaskownica wyłączona) dotyczy kontenera, nie fabryki.
