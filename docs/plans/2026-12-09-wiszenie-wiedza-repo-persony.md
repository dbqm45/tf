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

**Miejsce [zdecydowane 2026-12-11]: wszystko w `.claude/`, w jednym egzemplarzu, bez kopii.**

```
.claude/skills/repo-stack/SKILL.md       wersje i indeks dokumentacji tych wersji
.claude/skills/repo-recipes/SKILL.md     „jak się tu robi X”: wzorcowy plik i test
.claude/skills/repo-ui/SKILL.md          klocki UI i style (gdy jest frontend)
.claude/skills/repo-standards/SKILL.md   uzgodnione reguły ze źródłami
.claude/rules/repo/index.md              ≤ 15 linii, bez `paths`: ładowany zawsze, jak CLAUDE.md
.claude/rules/repo/*.md                  twarde zasady z `paths`
.claude/repo/knowledge.json              fakty: stack, wersje, komendy, źródła, sumy zapisanych plików
.claude/repo/readiness.md                raport gotowości (wcześniej .tf/reports/readiness.md)
```

Sprawdzone na żywo (Claude Code 2.1.345, 2026-12-11): `.claude/rules/repo/*.md` ładuje się z `paths` i bez;
`.claude/skills/<nazwa>/SKILL.md` ładuje się; `.claude/skills/repo/<nazwa>/SKILL.md` (podkatalog) i plugin
w `.claude/skills/repo/.claude-plugin/` **nie** ładują się — stąd prefiks `repo-` zamiast podkatalogu.
Odrzucone: `.tf/repo/` jako źródło + kopie w `.claude/` (dwa egzemplarze, kopię łatwo poprawić i stracić).

**Dlaczego nic nie ginie:** aktualizacja usuwa tylko pliki z manifestu (`remove_obsolete`), a tych plików
w manifeście nie ma; katalogi generowane przy przebudowie to tylko `_generated/`, `catalog.md`,
`.tf/plugin/agents/`; `tf uninstall` bez `--force` zostawia własne skille i reguły; prefiks `repo-` jest
zarezerwowany — fabryka nie dostarcza skilla o takiej nazwie (`build.py check`).

**Ręczne poprawki** nie giną przy następnym `tf init`: `knowledge.json` trzyma sumę każdego zapisanego pliku.
Plik niezmieniony od zapisu `tf init` nadpisuje; plik zmieniony przez człowieka zostawia i mówi, co by zmienił.
Bez osobnego `overrides.yaml`. **Opisy** wygenerowanych skilli przechodzą `skill_gate` jak własne.

**Git:** tryb prywatny — trzy wpisy w `.git/info/exclude` (`.claude/skills/repo-*/`, `.claude/rules/repo/`,
`.claude/repo/`); tryb współdzielony — wszystko do commita.

**Kto co robi [zdecydowane 2026-12-11]:** praca bez modelu to skrypty (moduły w `core/factory/knowledge/`),
nie agenci: wersje, komendy, wzorcowe pliki, katalog UI, ADR, lint, dokumentacja, skille standardów, pobranie
dokumentacji wersji. Model tylko do trzech zadań oceny — konwencje z kodu, strony Confluence, powtarzające się uwagi
z review PR — każde jako subagent na najtańszym modelu, równolegle, bez person (zlecenie z gotowym promptem;
Confluence przez `mcp-runner`). Skrypt sprawdza dowody odpowiedzi, zanim coś trafi do `repo-*`.

```
tf init   (terminal, skrypt: sekundy, $0)   → kroki ogłaszane („→ Collecting stack and versions…”), zapis wiedzy,
                                               „N items need a model — run /tf-init in a session”
/tf-init  (skill w sesji, zastępuje tf learn) → tf init → subagenci (haiku) na zleceniach z .claude/repo/pending.json
                                               → tf init --merge (walidacja dowodów, dopisanie do repo-*)
SessionStart → tf init --refresh (tylko skrypt, tylko gdy źródła się zmieniły; część z modelem: tylko „nieaktualne”)
/tf-task etap 3 → tf init --check (zamiast dna check)
```

**Źródła standardów: zapytać, nie zgadywać; indeks, nie treść [zdecydowane 2026-12-11].**
- *Znaleźć tanio:* skrypt zbiera kandydatów w sekundach — konfiguracje lintu/formatera/`.editorconfig`, ADR,
  `CONTRIBUTING.md` i dokumenty o standardach, skille standardów w `.claude/skills/`, pliki instrukcji innych agentów,
  linki do wiki (Confluence, Notion, Google Docs…) wyciągnięte z tych plików i skilli.
- *Zapytać raz:* `tf init` w terminalu pokazuje listę i pyta „Where are this project's standards?” (dopisz ścieżki,
  URL-e, skille; Enter = przyjmij). Odpowiedź w `.claude/repo/sources.yaml` — kolejne uruchomienia nie pytają.
  `--yes`: to, co znalezione, plus `sources.yaml`.
- *Indeks zamiast czytania:* konfiguracje to gotowe reguły (czytane skryptem); ADR i dokumenty — tytuł, status,
  ścieżka; strony zewnętrzne — tytuł i link; skille — odsyłacz. Treść czyta agent dopiero w zadaniu, które dotyka
  obszaru. `tf init` nie czyta stron na zapas.
- *Wnioskowanie z kodu:* tylko gdy źródeł brak lub nie pokrywają obszaru; skrypt wybiera próbkę 10–20 wzorcowych
  plików, jeden subagent (haiku) z twardym limitem, szacunek kosztu przed startem; konwencja zostaje tylko
  z potwierdzonymi przykładami. Przyrostowo: suma każdego źródła, czytane tylko zmienione.

**Kroki (każdy osobny PR z TDD):**
1. [zrobione, PR #498] Jedno `tf init` z zapisem do `.claude/` (`index.md`, `repo-stack`, `knowledge.json`,
   `readiness.md`), ochrona ręcznych zmian sumami, kroki ogłaszane na stderr.
2. [zrobione, PR #498] **Źródła standardów:** `knowledge/sources.py` (odkrywanie, linki, konfiguracje), pytanie i `sources.yaml`,
   `repo-standards` jako indeks. Dodatek standards przestaje zasilać `repo-standards`.
3. [zrobione, PR #498] **Czytniki dna do rdzenia:** jedno liczenie stacku, dokumentacja wersji (`--offline`),
   wzorcowe pliki (`repo-recipes`), katalog UI (`repo-ui`), `tf init --check`, `tf docs`. Kod w
   `core/factory/knowledge/` (`learn.py` jako biblioteka), fakty w `.claude/repo/code.json`, cache w `.tf/cache/init/`;
   `addons/dna` usunięty. Uzgodnione reguły dodatków (`provides.decisions`) nadal sterują wzorcami i `--check` — do
   kroku 5, gdy standardy wejdą do rdzenia.
4. [zrobione, PR #498] **Część z modelem:** `pending.json` (odczyty i pytania do najtańszego modelu), `tf init --merge`
   (cytaty sprawdzane przed przyjęciem), `tf init --pending`, skill `/tf-init` z promptami (konwencje z próbki,
   strony standardów, review PR), limit `init.model.*` i szacunek kosztu. Reguły uzgodnione w rdzeniu
   (`knowledge/agreed.py`, `pages.py`, `reviews.py`): ograniczenia importów z lint, reguły potwierdzonych stron,
   kandydaci z review (przyjęcie przez `init.standards.accept`); trafiają do `repo-standards` i `--check`. Celowo bez
   wyciągania reguł regexem z docs/ADR/skilli (sprzeczne z „indeks, nie treść”); źródła git standardów firmy
   (`addons.standards.sources`) nie przeniesione. `addons/standards` znika w kroku 5.
5. [zrobione, PR #498] **Sprzątanie (wersja główna):** usunięte `addons/`, `addons.py`, polecenia `tf onboard`,
   `tf learn`, `tf addon` — bez aliasów i komunikatów; `onboard.py` → `knowledge/project.py`; klucz `addons` w
   konfiguracji i reguły z `.tf/addons/*/addon.yaml` nie są już czytane (reguły tylko z `knowledge/agreed.py`); hook
   startu `repo_refresh.py` uruchamia `tf init --refresh` w tle i mówi, co czeka na `/tf-init`; `CLAUDE.md` bez sekcji
   komend (są w `index.md`), aktualizacja usuwa starą sekcję z bloku fabryki.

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

[zmienione 2026-12-10: zamiast skilli `persona-<name>` — sesja ogólna ze skillami, persony jako presety, agenci tylko
z powodem. Inwentaryzacja: `docs/evals/2026-12-10-inwentaryzacja-agentow.md`.]

### Stan
Persona jest agentem sesji (`--agent kuba` / `tf code --agent`); zmiana wymaga nowej sesji. Wykonawcy
`<persona>-<rola>` i agenci wspólni to subagenci budowani przez `build.py` z YAML (`packs/*/personas`, `roles`,
`core/factory/traits`). Inwentaryzacja (`--packs all`): 96 agentów, w tym 23 persony i 46 wykonawców ról; 33
wykonawców różni się od siebie tylko promptem, a ta sama rola powtarza się pod wieloma personami (`backend` ×6,
`frontend` ×5). Wiedza ról już jest w skillach (pole `skills` roli); prompt wykonawcy to tożsamość + lista skilli.

### Dlaczego nie „persona jako skill”
Skilla nie da się wyładować: `/persona natalia` po `/persona kuba` dokłada instrukcje, nie zamienia ich, więc persony
się mieszają. Skill nie ogranicza też narzędzi ani modelu tak jak agent.

### Propozycja
Zasada: **osobny agent tylko z powodem** — delegacja z osobnym kontekstem, niezależna ocena, inny poziom modelu, inne
narzędzia lub uprawnienia. Reszta to skille.

1. **Sesja ogólna ze skillami** (domyślna `tf code`): orkiestrator sięga po skille dziedzin sam, bez przełączania. To
   rozwiązuje „swobodę w trwającej sesji”: nie ma czego przełączać.
2. **Skill roli** `role-<name>` generowany z YAML roli: tożsamość, `triggers`, lista skilli, kryterium `verify`.
   Używa go sesja i wspólny wykonawca.
3. **Wspólni wykonawcy** zamiast `<persona>-<rola>`: `executor` (sonnet, pełne narzędzia) dostaje w zadaniu nazwę roli
   i ładuje `role-<name>`. Role z własnym powodem (opus, bez Bash, haiku) zostają agentami, jeden na rolę
   (`ddd-analyst`, `tech-writer`, `security-architect`…), nie jeden na personę.
4. **Persona = preset**: cechy (styl pracy), preferowane role i skille, `stack`, domyślny model. `--agent kuba` dalej
   działa: build generuje agenta sesji z presetu, ale jego „Twój zespół” wskazuje wspólnych wykonawców i role.
5. **Zmiana persony w trwającej sesji:** nie skillem. Rozmowa z inną personą = nowa sesja z `--agent`
   [niezweryfikowane: wznowienie istniejącej sesji z innym `--agent`]. Praca innej persony = delegacja do wykonawcy
   z jej rolą.
6. **Agenci wspólni i konsultanci zostają** (27): każdy spełnia ≥1 kryterium.

Efekt (inwentaryzacja): ≈36 agentów zamiast 96, ≈2200 linii powtórzonych promptów mniej, krótsze opisy agentów
w kontekście sesji.

### Pomiar przed przełączeniem domyślnych
[zrobione 2026-12-10: `docs/evals/2026-12-10-pomiar-person-abc.md`, 36 przebiegów, A = dziś, B = persona-preset
+ `executor` + `role-*`, C = sesja ogólna bez persony.]
- **Jakość:** taka sama we wszystkich wariantach (akceptacja 36/36, ślepa ocena w szumie).
- **Koszt:** B kosztuje tyle co A, C ok. 16% więcej, bo sesja ogólna niesie więcej narzędzi. Persona jako preset
  się opłaca, sesja „goła” nie.
- **Delegacja i skille:** nikt nie delegował do wykonawców i nie załadowano żadnego skilla. Pomiar nie rozstrzyga
  więc zamiany wykonawców; pokazuje tylko, że na małych zadaniach nic nie kosztuje.
- **Drugi pomiar** [zrobione 2026-12-11: `docs/evals/2026-12-11-pomiar-person-delegacja.md`, 36 przebiegów, zadania
  dla dwóch ról, czysta konfiguracja]:
  - Delegacja zachodzi tylko na prośbę („deleguj części”); wtedy delegują wszystkie warianty.
  - `executor` za każdym razem (16/16) ładował właściwy `role-*`.
  - B wobec A: akceptacja 12/12 w obu, koszt o 7% niższy, ocena podobna.
  - C: +21% kosztu, większe diffy i lepsze testy. [założenie] To skutek braku cech persony, nie struktury agentów.
- **Kierunek:** B (presety person + `executor` + `role-*`) jest potwierdzony w obu pomiarach. Zakres stylu (np. ile
  testów) to sprawa cech presetu, nie struktury agentów. Skille w sesji głównej nie były ładowane w żadnym
  z 72 przebiegów, więc wiedza dla sesji głównej musi być wskazana wprost (prompt presetu, `CLAUDE.md`), a nie
  liczyć na samodzielne sięganie po skill.

### Wpływ na Suite
- **Przenośność:** skille w Markdownie (standard SKILL.md) przenoszą się łatwiej niż subagenci Claude Code
  [niezweryfikowane: obsługa formatu w Codex, Gemini, Copilot CLI].
- **Suite pokazuje personę i rolę:** pola `persona` i `role` w zdarzeniach (patrz niżej).
- **Fazy pdi** mapują fazę na personę (`phase_run.py`); zostaje osobny przebieg na fazę (osobne PR i bramki), persona
  jako preset przebiegu.
- Później firma w Suite może zawężać persony i role, jak dziś `task.allowed_modes`.

## Zmiany kontraktu `suite-run` (propozycja 1.1, zgodna wstecz)

| Pole / typ | Poziom | Po co |
|---|---|---|
| `persona`, `role` w `task.*` | metadata | kto (jaka persona, jaka rola) prowadzi etap |
| typ `task.hooks` albo pole `hooks` w `task.finished`: lista `{hook, event, count, p95_ms, max_ms, blocked}` | metadata | przekrój wiszenia między developerami |
| typ `repo.knowledge`: `{repo, stack: [{tech, version}], knowledge_version, generated_at}` | metadata | przekrój repozytoriów (wersje) |
| `repo.knowledge.summary`: lista skilli `repo-*` i liczba reguł | summary | co fabryka wie o repo |

Nowe pola tylko dodawane (`1.0` → `1.1`); test S1 pilnuje, że `metadata` nie niesie tekstu.

## Kolejność
1. **Wiszenie:** pomiar, potem bramka (SubagentStop, budżet Stop, czekanie na blokadę), potem `async` dla wysyłek.
   Najtańsze, najbardziej boli, warunek sposobu 2.
2. **`tf init` z `repo-*`**, zaprojektowane pod S5 i przekrój repozytoriów (wiedza o repo jako skille — ten sam
   kierunek co część 3).
3. **Skille ról + wspólny wykonawca**: oba pomiary są zrobione (2026-12-10 i 2026-12-11), B bez straty. Następnie:
   generowanie `role-*` i `executor` w `build.py`, presety person jako domyślne, pola `persona`/`role` w kontrakcie.

Każdy krok to osobny PR z TDD.

## Decyzje do podjęcia
1. Bramka testów: domyślnie bez `SubagentStop`? Jaki domyślny budżet na `Stop` (propozycja 120 s)?
2. `agents_pause`: tylko narzędzia zmieniające stan, czy dalej wszystkie?
3. `repo-*`: [zdecydowane 2026-12-11] w trybie współdzielonym commit, w prywatnym lokalnie (jak reszta fabryki).
4. Prefiks i miejsce: [zdecydowane 2026-12-11] wszystko w `.claude/` bez kopii: `skills/repo-*`, `rules/repo/`, `repo/`.
5. Persony: presety + skille ról + wspólny wykonawca (kierunek B; dwa pomiary bez straty) zamiast `<persona>-<rola>`:
   przełączyć domyślnie od razu, czy najpierw jako opcja w `.tf/config`?
6. Kontrakt `suite-run` 1.1: zakres pól i poziomy (zwłaszcza stack i wersje jako `metadata`).
7. Nazwy person: [zdecydowane 2026-12-11] na razie zostają obecne imiona (`kuba`, `ola`, …). Rozważane i odłożone:
   nazwy opisowe (`product-engineer`), imiona angielskie, artyści, nazwa opisowa + imię w `title`. Zmiana nazw
   wymagałaby aliasów `stara → nowa` (`extends`, `--agent`, fazy pdi, pole `persona` w Suite) na jedną wersję główną.

8. Dodatki: [zdecydowane 2026-12-11] po `tf init` znikają `tf onboard`, dodatki dna i standards oraz cały
   mechanizm dodatków (`tf addon`, `addons.py`, `.tf/addons/`, kontrakt `addon.yaml`, hook `addons_refresh`,
   `addons.<name>` w pakietach firmy). Bez aliasów i bez komunikatów (fabryki używa jedna osoba). Wersja główna.
   Wszystkie możliwości dna i standards przechodzą do `tf init` (kroki 2–5 w sekcji 2).

## Ryzyka
- **Bramka w tle przepuści czerwony kod do następnej tury:** wynik musi wrócić najpóźniej przy następnym Stop
  i przed PR (`verify --full` w pętli zostaje).
- **Wygenerowane skille, które się nie uruchamiają:** słaby opis = martwy skill; `skill_gate` i pomiar włączania.
  W pomiarach person (2026-12-10/11) sesja główna nie załadowała żadnego skilla w 72 przebiegach; ładowali je tylko
  wykonawcy, którym każe to ich prompt.
- **Za dużo skilli w kontekście:** opisy wszystkich skilli wiszą w kontekście; `repo-*` ograniczone do kilku,
  w monorepo podział po pakietach zamiast jednego wielkiego.
- **Wyciek treści do Suite:** wiedza o repo poza stackiem i wersjami to treść, tylko `summary`/`full`.
