# Wiszenie sesji, jedna wiedza o repozytorium, persony w trwającej sesji — z myślą o DI Suite

**Data:** 2026-12-09 · **Status:** propozycja do decyzji właściciela, bez zmian w kodzie.
**Powiązane:** plan Suite etap 1 (`2026-12-01-suite-etap-1.md`), `docs/todo.md` („Fabryka w DI Suite — etap 1”,
„Ustawienia firmy z DI Suite, nie z nakładki”), dodatki `addons/dna`, `addons/standards`.

Trzy problemy zgłoszone przez właściciela:
1. sesja często „wisi” po wykonanej pracy, na kończeniu tury (Stop hooks);
2. rozpoznanie projektu jest rozrzucone (dna, standards, onboard, detect_stack) zamiast jednej całości;
3. nie da się zmienić persony w trwającej sesji.

Fabryka ma działać w DI Suite (CLI u developera, Suite jako widok; później przebiegi w chmurze zlecane z Suite
i dowolny model), więc każda propozycja ma sekcję „wpływ na Suite”. Na końcu: zmiany kontraktu `suite-run`,
kolejność i decyzje do podjęcia.

## 1. Wiszenie na końcu tury

### Stan (sprawdzony w kodzie 2026-12-09)
Hooki na `Stop` w `core/settings.json`, z limitem czasu. Claude Code uruchamia pasujące hooki jednego zdarzenia
równolegle, więc koniec tury trwa tyle, co najwolniejszy z nich [wg dokumentacji Claude Code; niezweryfikowane
w tej sesji]:

| Hook | Limit | Co robi |
|---|---|---|
| `project_record.py --hook-stop` | 10 s | zapis stanu rejestru projektu |
| `skill_change_guard.py` | 20 s | lista skilli zmienionych bez bramki |
| `quality_gate.py` | **900 s** | build i testy projektu |
| `suite_flush.py` | 10 s | wysyłka kolejki zdarzeń do Suite (sieć, `TIMEOUT_S = 4`) |
| mode-pdi `run_report.py` | 10 s | `run.progress` do pdi (sieć, `TIMEOUT_S = 4`) |

Na `SubagentStop`: `log_usage` (async), `jev_guard` (15 s) i znowu `quality_gate` (900 s). mode-pdi dodaje
`agents_pause.py` na `PreToolUse *` (sieć do 4 s, wynik trzymany 60 s).

**Główny podejrzany: `quality_gate`.**
- Testy idą synchronicznie: `timeout` z `.claude/quality-gate.json` (domyślnie 600 s) plus czekanie na blokadę
  `test_lock`, razem do `HOOK_BUDGET = 870` s. Przy domyślnych wartościach czekanie na blokadę to do ok. 269 s.
- Ten sam hook jest na `SubagentStop`: każdy kończący się subagent odpala testy. Kilku subagentów równolegle
  ustawia się w kolejce na blokadzie, a główna tura czeka na koniec tej kolejki.
- Bramka pomija testy, gdy kod się nie zmienił, gdy zmieniła się tylko dokumentacja i w aktywnym przebiegu
  `/tf-task`. Poza `/tf-task` każda tura ze zmianą kodu to pełne testy albo `related`.

**Drugi rząd:** hooki sieciowe są ograniczone do ok. 4 s na wywołanie, ale idą synchronicznie
(`suite_flush` i `run_report` na każdym Stop, `agents_pause` przed narzędziem raz na minutę). To niezgodne z zasadą
planu Suite: „wysyłka nigdy nie blokuje sesji”.

**Brak pomiaru:** nie ma dziennika czasu hooków. `.tf/logs/quality-gate-runs.jsonl` zapisuje tylko czas samych
testów, `hook-errors.jsonl` tylko błędy. Nie da się dziś powiedzieć, który hook trzyma sesję.

### Propozycja
1. **Pomiar (najpierw).** [zrobione 2026-12-10] Każdy hook woła `hook_timing.track()` w bloku `__main__`; przy
   wyjściu zapisuje do `.tf/logs/hook-timings.jsonl` czas, hook, zdarzenie, narzędzie i czas trwania w ms (bez
   treści; tylko prawdziwe wywołanie hooka, nie `--status`). `tf doctor` pokazuje hooki z wywołaniem ≥ 5 s z 7 dni,
   `hook_timing.py --report` wszystkie. Nie liczy startu interpretera (przed `track()`); wyniku hooka (blokada)
   nie zapisuje — blokady są w `hook-blocks.jsonl`.
2. **Bramka testów:** [zrobione 2026-12-10: `subagent` (`off` domyślnie, `related`, `full`), `stop_wait` (120 s
   domyślnie) z odłączonym przebiegiem `quality_gate.py --run-bg` i stanem w `.tf/logs/quality-gate-bg.json`; wynik
   z tła użyty raz i tylko dla tego samego stanu kodu; przebieg czeka na zajętą blokadę do 300 s (`QG_LOCK_WAIT`).
   Przebieg starego stanu kodu nie jest zabijany (ryzyko zabicia cudzego procesu po PID): kończy się sam, a nowy czeka
   na blokadę.]
   - zdjąć z `SubagentStop` domyślnie (opcja `"subagent": "related"` albo `"full"` w `quality-gate.json`);
   - krótki budżet na `Stop` (np. 120 s, ustawiany); dłuższy zestaw idzie w tle, a wynik trafia do następnej tury
     (`UserPromptSubmit`) jako ostrzeżenie albo blokada przy następnym Stop
     [do sprawdzenia: aktualne mechanizmy asynchroniczne hooków Stop w Claude Code];
   - krótszy limit czekania na blokadę: gdy inne testy repo już idą, bramka nie czeka minutami, tylko pomija
     z jednym zdaniem (zachowanie „lock taken → skip” już jest, skraca się tylko czas czekania).
3. **Hooki sieciowe jako `async: true`:** `suite_flush`, `run_report` (Stop). `agents_pause` zostaje synchroniczny
   (to wyłącznik bezpieczeństwa), ale z limitem ok. 2 s i tylko dla narzędzi zmieniających stan
   (Edit, Write, Bash, Agent), nie dla Read/Grep/Glob.
4. **Komunikat dla człowieka:** gdy bramka rusza testy, jedna linia „quality gate: testy (`<cmd>`), limit N s”,
   żeby było widać, na co sesja czeka.

### Wpływ na Suite
- Naprawia obecną niezgodność z zasadą „wysyłka nie blokuje sesji”.
- **Warunek sposobu 2** (przebieg w chmurze zlecony z Suite): przebieg bez człowieka nie może wisieć 15 minut
  na bramce.
- Czasy hooków jako metadane w zdarzeniach (nazwa hooka, czas, wynik; bez treści) dają w Suite przekrój: które hooki
  wiszą u wszystkich developerów i w których repozytoriach.

## 2. Jedna wiedza o repozytorium: `tf init` i skille `repo-*`

### Stan
Rozpoznanie projektu jest w co najmniej pięciu miejscach: `detect_stack.py` (hook, stack i wersje), `tf onboard`
(komendy, `verify.sh`, bramka), dodatek `dna` (wersje, dokumentacja, konwencje, wzorcowe pliki, katalog UI), dodatek
`standards` (reguły z ADR, lint, dokumentacji, review PR) oraz skille `eng-codebase-mapping` i `eng-repo-readiness`
(to samo modelem). `tf learn` uruchamia tylko dodatki. dna już dzieli wynik: `out/INDEX.md` (≤ 15 linii), reguły
z `paths` kopiowane do `.claude/rules/addon-*.md`, reszta w `out/` (`exemplars.md`, `catalog/ui.md`, `docs-index.md`).

### Propozycja
**Jedno polecenie** `tf init` („poznaj projekt”): jeden przebieg przez wszystkie źródła, jedno źródło prawdy
(`knowledge.json`), jeden status w `tf doctor`, jedno odświeżanie na starcie sesji. Wynik nie jest jednym długim
plikiem, tylko trafia do mechanizmu, który ładuje go wtedy, gdy jest potrzebny:

| Rodzaj wiedzy | Mechanizm | Kiedy w kontekście |
|---|---|---|
| fakty potrzebne zawsze (stack, komendy, główne moduły) | `INDEX` ≤ 15 linii | zawsze |
| twarde zasady dla typów plików | `.claude/rules/*.md` z `paths` | przy dotknięciu pasującego pliku, bez decyzji modelu |
| „jak się tu robi X”, dokumentacja wersji, katalog UI | **skille `repo-*`** | gdy model uzna, że potrzebuje (po opisie) |

Zasada: **to, co musi obowiązywać, nie zależy od tego, czy model sięgnie po skill** — trzymają to reguły z `paths`,
`dna check` albo hook. Skille niosą „jak”, nie „musisz”.

Zestaw skilli po `tf init` (przykład): `repo-stack` (wersje, indeks dokumentacji), `repo-commands`, `repo-recipes`
(przepisy na typowe zmiany ze wzorcowym plikiem i testem; dziś `exemplars.md`), `repo-ui`, `repo-standards`
(uzgodnione reguły ze źródłami i kandydaci), `repo-domain` (słownik, mapa modułów). W monorepo podział na pakiety
(`repo-<pakiet>-recipes`).

**Miejsce:** prefiks `repo-*` w `.claude/skills/` (działa w obu układach fabryki, widać, co wygenerowane).
Alternatywa — osobny lokalny plugin „repo” (`/repo:…`) — to kolejna rejestracja i kolejne miejsce awarii.

**Ręczne poprawki** nie giną przy następnym `tf init`: trzymane w `.tf/config/repo.yaml` i nakładane przy
generowaniu (jak `accept` w standards). **Opisy** wygenerowanych skilli przechodzą `skill_gate` jak własne.

**Kroki:** (a) najpierw scalić polecenie i wynik bez scalania kodu: `tf init` woła onboard, dna i standards, składa
jeden `INDEX` i generuje `repo-*`; kontrakt dodatków (`consumes`/`provides`) zostaje; (b) potem, jeśli się sprawdzi,
jedno liczenie stacku (`detect_stack` i wykrywanie z `onboard` w dna).

### Wpływ na Suite
Trzy warstwy wiedzy z trzech źródeł:

| Warstwa | Źródło | Gdzie | Przedrostek |
|---|---|---|---|
| fabryka (procesy, skille ogólne) | wydanie fabryki, wersja przypięta w Suite (S6) | plugin `.tf/plugin/` | `tf:` |
| firma i zespół (standardy, polityka, dozwolone modele) | ustawienia firmy w Suite (S5); dziś nakładka | kopia tylko do odczytu, warstwa firmy | np. `org-*` |
| repozytorium (stack, komendy, przepisy, konwencje) | `tf init` z kodu, ADR, dokumentacji | **commit w repo** | `repo-*` |

- **Commit `repo-*`** zgadza się z zasadą „źródłem prawdy jest git”; przebieg w chmurze z Suite dostaje wiedzę
  z checkoutu bez ponownego uczenia; zmiany wiedzy przechodzą review jak kod.
- **standards dostaje źródło „Suite”:** standardy firmy z S5, łączone z regułami z repo; narzucone przez firmę
  wygrywają (jak dziś `isolation_min`).
- **Przekrój repozytoriów w Suite** („które repo jest na React 17”): stack i wersje to fakty bez tekstu ludzi
  → poziom `metadata`; konwencje i przepisy to treść → `summary`/`full`.

## 3. Persony w trwającej sesji

### Stan
Persona jest agentem sesji (`--agent kuba` / `tf code --agent`); zmiana wymaga nowej sesji. Wykonawcy
`<persona>-<rola>` i agenci wspólni to subagenci budowani przez `build.py` z YAML (`packs/*/personas`, `roles`,
`core/factory/traits`).

### Propozycja (addytywna)
- `build.py` generuje z tych samych YAML **dodatkowo** skill `persona-<name>`: styl pracy z cech, skille, po które
  sięga, wykonawcy, do których deleguje, kryteria `verify` z ról.
- W sesji `/persona natalia`: główna sesja przejmuje rolę; wykonawcy zostają subagentami (poziom modelu, ograniczone
  narzędzia, niezależny przegląd w osobnym kontekście zostają tam, gdzie są dziś).
- `--agent kuba` działa dalej.

Ryzyka: skill nie ogranicza narzędzi tak twardo jak agent (dlatego role tylko do odczytu — `architect`,
`security-reviewer`, `scope-reviewer` — zostają agentami); praca w głównej sesji idzie na modelu sesji (może być
drożej niż wykonawca na tańszym poziomie — orkiestrator nadal deleguje z parametrem `model`); dłuższy kontekst
jednej sesji (checkpointy i `context_guard` już są).

### Wpływ na Suite
- **Przenośność:** Suite ma obsługiwać różne modele i bramki, a później Codex, Gemini i Copilot CLI. Persona
  i wiedza jako skille w Markdownie przenoszą się łatwiej niż subagenci Claude Code
  [niezweryfikowane: obsługa formatu skilli w tych środowiskach].
- **Suite pokazuje personę:** pole `persona` w zdarzeniach (patrz niżej).
- **Fazy pdi** mapują już fazę na personę (`phase_run.py`: intent → maja, requirements → ewa, …). Z personą jako
  skillem jeden przebieg mógłby zmieniać personę między fazami — decyzja, nie oczywistość (osobne przebiegi dają
  osobne PR i bramki).
- Później firma w Suite może zawężać dostępne persony, jak dziś `task.allowed_modes`.

## Zmiany kontraktu `suite-run` (propozycja 1.1, zgodna wstecz)

| Pole / typ | Poziom | Po co |
|---|---|---|
| `persona` w `task.*` | metadata | kto (jaka persona) prowadzi etap |
| typ `task.hooks` albo pole `hooks` w `task.finished`: lista `{hook, event, count, p95_ms, max_ms, blocked}` | metadata | przekrój wiszenia między developerami |
| typ `repo.knowledge`: `{repo, stack: [{tech, version}], knowledge_version, generated_at}` | metadata | przekrój repozytoriów (wersje) |
| `repo.knowledge.summary`: lista skilli `repo-*` i liczba reguł | summary | co fabryka wie o repo |

Nowe pola tylko dodawane (`1.0` → `1.1`); test S1 pilnuje, że `metadata` nie niesie tekstu.

## Kolejność
1. **Wiszenie:** pomiar, potem bramka (SubagentStop, budżet Stop, czekanie na blokadę), potem `async` dla wysyłek.
   Najtańsze, najbardziej boli, warunek sposobu 2.
2. **Persony jako skille** + pole `persona` w kontrakcie.
3. **`tf init` z `repo-*`**, zaprojektowane pod S5 i przekrój repozytoriów.

Każdy krok to osobny PR z TDD.

## Decyzje do podjęcia
1. Bramka testów: domyślnie bez `SubagentStop`? Jaki domyślny budżet na `Stop` (propozycja 120 s)?
2. `agents_pause`: tylko narzędzia zmieniające stan, czy dalej wszystkie?
3. `repo-*`: commit do repo (rekomendacja) czy generowane u każdego?
4. Prefiks i miejsce: `repo-*` w `.claude/skills/` (rekomendacja) czy osobny plugin?
5. Persona w fazach pdi: zmiana persony w jednym przebiegu czy osobne przebiegi jak dziś?
6. Kontrakt `suite-run` 1.1: zakres pól i poziomy (zwłaszcza stack i wersje jako `metadata`).

## Ryzyka
- **Bramka w tle przepuści czerwony kod do następnej tury:** wynik musi wrócić najpóźniej przy następnym Stop
  i przed PR (`verify --full` w pętli zostaje).
- **Wygenerowane skille, które się nie uruchamiają:** słaby opis = martwy skill; `skill_gate` i pomiar włączania.
- **Za dużo skilli w kontekście:** opisy wszystkich skilli wiszą w kontekście; `repo-*` ograniczone do kilku,
  w monorepo podział po pakietach zamiast jednego wielkiego.
- **Wyciek treści do Suite:** wiedza o repo poza stackiem i wersjami to treść, tylko `summary`/`full`.
