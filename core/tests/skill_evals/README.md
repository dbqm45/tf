# Ewaluacje skilli

Po co: sprawdzić na prawdziwym modelu, czy skill **uruchamia się wtedy, kiedy powinien**, czy **nie uruchamia się,
gdy pytanie należy do sąsiedniego skilla**, i czy odpowiedź zawiera **wiedzę, którą daje skill**, a nie tylko wiedzę
ogólną modelu. Tak zaleca Anthropic w „Agent Skills — best practices”: co najmniej trzy ewaluacje na skill,
sprawdzenie na Haiku, Sonnecie i Opusie oraz porównanie z przebiegiem bez skilla.

Jeden plik `<skill>.json` na skill:

```json
{
  "skill": "be-api-design",
  "scenarios": [
    {
      "id": "idempotencja-post",
      "expect": "trigger",
      "prompt": "Projektuję POST /orders. Jak obsłużyć ponowienia, żeby nie powstały dwa zamówienia?",
      "files": {"src/orders.controller.ts": "export class OrdersController {}"},
      "checks": {
        "all": [["idempotency-key", "klucz idempotencji"], ["409|422|konflikt"]],
        "none": ["PUT zamiast POST"]
      }
    },
    {
      "id": "schemat-bazy",
      "expect": "no-trigger",
      "prompt": "Jakie indeksy dodać do tabeli orders w PostgreSQL?",
      "neighbor": "be-database"
    }
  ]
}
```

- `expect`: `trigger` (skill powinien się uruchomić) albo `no-trigger` (pytanie należy do innego skilla, podanego
  w `neighbor`). Skill z `disable-model-invocation: true` ma wyłącznie scenariusze `no-trigger`.
- `accept` (opcjonalnie): lista skilli, których wczytanie też zalicza uruchomienie — tylko tam, gdzie obszary celowo
  się pokrywają (np. connascence w `ddd-tactical-design` i `ddd-connascence-analysis`). Nie używaj go, żeby ukryć
  niejasną granicę.
- `files` (opcjonalnie): pliki tworzone w katalogu roboczym przed przebiegiem. Potrzebne skillom z `paths`
  (np. `lang-typescript`), które uruchamiają się przy pasujących plikach. W `prompt` wskaż plik z nazwy.
- `checks.all`: lista grup; każda grupa to lista alternatyw (wyrażenia regularne, wielkość liter bez znaczenia).
  Odpowiedź przechodzi, gdy w każdej grupie pasuje co najmniej jedna alternatywa. Grupy sprawdzają wiedzę
  specyficzną dla skilla (konkretna reguła, liczba, nazwa wzorca), a nie słowa, które padną w każdej odpowiedzi.
- `checks.none`: wyrażenia, których w odpowiedzi być nie powinno (np. znany błąd albo przestarzała rada).

Uruchomienie (koszt: każdy przebieg to jedno wywołanie `claude -p`; runner pokazuje liczbę przebiegów, pyta
o potwierdzenie i zatrzymuje się po przekroczeniu budżetu):

```bash
python3 tests/run_skill_evals.py --skills be-api-design --models haiku            # jeden skill, tanio
python3 tests/run_skill_evals.py --skills "be-*,qa-*" --models haiku,sonnet,opus  # grupa skilli, trzy modele
python3 tests/run_skill_evals.py --skills be-api-design --baseline                # porównanie z przebiegiem bez skilli
python3 tests/run_skill_evals.py --all --models sonnet --budget-usd 20
python3 tests/run_skill_evals.py --all --models haiku --resume docs/evals/<plik>.jsonl --out docs/evals/<plik>.md   # dokończ przerwany
```

Gdy Claude Code zgłosi limit użycia lub częstości zapytań, runner nie startuje kolejnych przebiegów i podpowiada
`--resume`. Wznowienie pomija zrobione scenariusze, powtarza przerwane limitem i przelicza raport z całości.
Wyniki przebiegów i rekomendacje trzymamy w `docs/evals/`.

Raport trafia do `evals-report-<data>.md` (tabela skill × model: uruchomienia, fałszywe uruchomienia, sprawdzenia
treści, koszt) oraz surowe wyniki do `.jsonl` obok. Przebiegi idą w trybie `plan` (bez zmian w plikach) w katalogu
tymczasowym z kopią `.claude/skills`.

Wyniki czytaj jako sygnał, nie wyrok: model może odpowiedzieć dobrze bez skilla (wtedy skill jest zbędny albo
opis za słaby), a sprawdzenia oparte na słowach mogą przepuścić lub odrzucić odpowiedź nietypowo sformułowaną.
Wątpliwe przypadki oceń, czytając odpowiedź w `.jsonl`.

## Zamknięty zbiór testowy i protokół „wynik czy koszt”

Opisy, słowa i treść skilli stroimy na scenariuszach z plików głównych, więc wynik na nich jest zawyżony. Do pomiaru,
czy skille coś wnoszą, służy osobny **zamknięty zbiór** w `skill_evals/holdout/<skill>.json`:
- ten sam format, ale tylko scenariusze `trigger` ze sprawdzeniami (granice pilnuje plik główny);
- bramka (`skill_gate.py`), podpowiedzi i `--suggest` go nie czytają, a odcisk bramki skilla go nie obejmuje;
- jego porażek nie naprawiamy zmianą opisu pod te pytania. Zbiór uzupełniamy nowymi pytaniami, a nie poprawiamy
  starych.

```bash
python3 tests/run_skill_evals.py --all --holdout only --models haiku,sonnet --baseline --repeats 2   # pomiar
python3 tests/run_skill_evals.py --skills be-api-design --holdout exclude                          # strojenie
python3 tests/run_skill_evals.py --skills "<skille z holdoutem>" --only trigger --per-skill 2 --baseline --repeats 2  # luka
```

**Luka „strojenie − holdout”:** `--per-skill N` losuje (powtarzalnie, `--seed`) najwyżej N scenariuszy strojenia na
skill, a holdout zostawia w całości, więc oba zbiory mają podobną liczbę pytań na skill. Raport ma sekcję „Luka
strojenie − holdout”: wynik ze skillami w obu zbiorach, ich różnicę i przewagę skilli (ze skillami minus bez) w każdym
zbiorze. Duża luka oznacza, że skille dopasowały się do pytań strojenia. Zmianę skilla przyjmujemy, gdy poprawia
strojenie i nie pogarsza holdoutu. Autor zmiany nie czyta plików holdout.

Raport ma sekcję „Protokół: wynik czy koszt”. Dla każdego ramienia (model × ze skillami / bez × zbiór) pokazuje:
- **zaliczone w całości** — główny wynik: skill uruchomiony i wszystkie kryteria spełnione;
- **średnią kryteriów** — tylko diagnostyka; 8 z 10 kryteriów to nie 80% wartości;
- **koszt** i **koszt na rozwiązane zadanie** — wszystkie przebiegi ramienia, także nieudane, przez liczbę
  zaliczonych;
- **niestabilne** — scenariusze z różnym wynikiem między powtórzeniami (`--repeats`).


## Sędzia sprawdzony na ocenach człowieka (`labels/`)

Gdy wyrażenie nie trafia, wymaganie ocenia sędzia (model albo Jev). Ile złych odpowiedzi przepuszcza, mierzymy na
ocenach człowieka (plan `docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md`, pkt 3):

```bash
python3 tests/judge_check.py sample --n 40 --seed 0      # formularz w skill_evals/labels/<data>-sedzia.md
python3 tests/judge_check.py status skill_evals/labels/2026-12-11-sedzia.md
python3 tests/judge_check.py run skill_evals/labels/2026-12-11-sedzia.md --split test   # płatne: pyta albo --yes
```

- Próbka to zapisane odpowiedzi z `docs/evals/*.jsonl`, które ocenił sędzia; do oceny idą tylko wymagania, których
  wyrażenie nie trafia. Formularz nie pokazuje dawnego werdyktu sędziego.
- Wynik: **TPR** (odsetek „tak” człowieka, które sędzia przepuszcza) i **TNR** (odsetek „nie”, które łapie), każdy
  z 95% przedziałem Wilsona; cel około 90% obu. Raport wymienia każdą niezgodność z uzasadnieniem obu stron.
- Prompt sędziego stroimy na części `tune`, wynik podajemy na `test`.
- **Wersja sędziego:** `JUDGE_VERSION` (skrót promptu sędziego) jest zapisywana przy każdym ocenionym wyniku
  (`judge_version`) i w raporcie `judge_check.py`. `--contribution` odmawia porównania wyników ocenionych przez różnych
  sędziów (model albo wersja promptu; stare wyniki bez wersji to wersja „unknown”), chyba że `--mixed-judges`.
- **Scenariusz regresji:** przypadek z analizy błędów na prawdziwym przebiegu, raz naprawiony, zostaje w zbiorze z polem
  `"source": "<plik przebiegu:linia albo PR>"` — nie usuwamy go po naprawie.

## Przegląd skilli po zmianie modelu (`skill_review.py`)

Czy skill nadal pomaga nowemu modelowi — te same pytania ze skillami i bez nich (plan
`docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md`, pkt 1):

```bash
python3 core/factory/skill_review.py thresholds --model opus          # progi z datą, PRZED przebiegiem
python3 core/factory/skill_review.py run --model opus --thresholds docs/evals/skill-review/<data>-claude-opus-5-5-thresholds.json
python3 core/factory/skill_review.py report --thresholds <plik progów> <wyniki.jsonl>   # raport z gotowych wyników
```

- Progi „ostrożne” (decyzja 2026-12-11): scenariusz zaliczony tylko we wszystkich 3 powtórzeniach (pass^3), McNemar
  dokładny na parach ze zmienionym wynikiem, alfa 0,05, co najmniej 6 takich par; „no difference” tylko przy ≤ 10%
  zmienionych par z ≥ 10. Reszta to „undecided”, nie „no difference”.
- `run` odmawia bez pliku progów i przy progach innego modelu; `report` odmawia wyników starszych niż progi.
- Raport `docs/evals/skill-review/<data>-<model>-review.md`; zapis przeglądu w `core/factory/skill_reviews.json` —
  projekty dostają go z aktualizacją i przestają pokazywać linię „New model without a skill review”.

## Scenariusze regresji dla recenzentów (`reviewers/`)

Poprawka człowieka w review, której recenzent fabryki nie złapał, staje się scenariuszem: wejście to diff sprzed
poprawki, oczekiwanie — uwaga o tym samym problemie (plan `docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md`,
pkt 6, uzupełnienie). W projekcie runda PR proponuje człowiekowi zgłoszenie `tf proposals add … --place
agent:scope-reviewer` (`references/pr-round.md`); w fabryce:

```bash
python3 core/tests/review_evals.py capture --repo <ścieżka> --base <ref> --head <ref> --source <link do komentarza> --id <id>
python3 core/tests/review_evals.py validate          # odrzuca TODO: dopisz slice i expect.findings
python3 core/tests/review_evals.py run --yes         # płatne: jedna sesja recenzenta na scenariusz
```

- Plik `reviewers/<agent>.json`: `id`, `source` (wymagane), `slice`, `base` (pliki w commicie), `change` (pliki
  w drzewie roboczym, `null` = usunięty), `expect.verdict`, `expect.findings` (każda grupa wyrażeń musi trafić w uwagę
  z etykietą `[important]`, chyba że `expect.label`), `none`.
- Ocena wyrażeniami na wierszach `Verdict:` i `[label] plik:linia — …`, bez sędziego. Raport: złapane / wszystkie.
- Dwa pierwsze scenariusze są syntetyczne (z pkt 14) — do czasu pierwszych poprawek człowieka.

## Scenariusze zadaniowe (`tasks/`)

Pytanie i odpowiedź mierzą wiedzę; scenariusz zadaniowy mierzy **procedurę** skilla na projekcie z kodem
(plan `docs/plans/2026-11-23-scenariusze-przebiegu-a3-a2a.md`). Plik `tasks/<skill>.json` ma ten sam kształt co
główny, a każdy scenariusz `"kind": "task"`, `"expect": "trigger"` i co najmniej jedno sprawdzenie zadaniowe:

```json
{"id": "usuwanie-projektu", "kind": "task", "expect": "trigger", "fixture": "business-app", "max_turns": 30,
 "allowed_tools": ["Read", "Grep", "Glob", "Edit", "Write", "Bash"],
 "prompt": "…",
 "checks": {
   "commands": [["unittest|pytest"]],                 // każda grupa: któreś polecenie Bash pasuje
   "no_commands": ["\\bnpm (ci|install)\\b"],          // żadne polecenie nie może pasować
   "files": [{"glob": "app/*.py", "matches": ["deleted_at"], "not_matches": ["CREATE TABLE audit_log"]},
             {"glob": "package-lock.json", "exists": false}],
   "count": [{"glob": "tests/*.py", "rx": "def test_", "min": 6}],
   "after": {"cmd": ["python3", "-m", "unittest", "-q"], "exit": 0},
   "none": ["<tekst, którego nie może być w odpowiedzi>"]}}
```

- `fixture` — `tasks/fixtures/<nazwa>.json` (`{"files": {ścieżka: treść}}`), kopiowana do katalogu przebiegu
  i zatwierdzona jako pierwszy commit; pole `files` scenariusza ją uzupełnia. Fixtury bez instalacji pakietów
  i bez sieci (czysty Python, pliki statyczne), żeby `after` było powtarzalne; sekrety w nich są syntetyczne.
- Przebieg: `--permission-mode acceptEdits`, `--allowedTools` ze scenariusza (domyślnie Read, Grep, Glob, Edit,
  Write, Bash), `max_turns` ze scenariusza. Bez skilli (`--baseline`): bez `--restricted` (zadanie potrzebuje
  Basha), z `--setting-sources project,local`; skill uruchomiony w takim przebiegu = wynik niewiarygodny (błąd).
- Każde sprawdzenie zadaniowe to jedna grupa w „wkładzie skilla”, obok grup `checks.all`.
- Uruchamiane tylko z `--tasks` (koszt kilkukrotnie większy niż pytanie; prognoza z `COST_GUESS_TASK`):
  `python3 tests/run_skill_evals.py --tasks --skills eng-repo-readiness,be-business-app-patterns --baseline --models haiku`.
