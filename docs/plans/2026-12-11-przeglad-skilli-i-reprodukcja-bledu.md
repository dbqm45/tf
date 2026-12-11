# Przegląd skilli po zmianie modelu i test odtwarzający błąd

**Data:** 2026-12-11 · **Status:** propozycja, bez zmian w kodzie.
**Źródło:** przegląd pięciu artykułów o agentach (harness, software factories, skille, wzorce, „30 agentów”),
decyzja właściciela 2026-12-11: dopisać oba punkty do planu. Trzeci punkt z tego przeglądu („zmęczenie
zatwierdzaniem”) jest w pdi: `docs/plan-budowy-suity.md`, AN8.

## 1. Przegląd skilli po zmianie modelu: z nimi i bez nich

### Problem
Skill i reguła są spisane pod model, z którym je pisano. Mocniejszy model może już robić to sam, a wtedy tekst
tylko zajmuje kontekst albo zawęża jego wybór. Artykuł o skillach cytuje Anthropic: z promptu systemowego Claude
Code usunięto ponad 80% bez mierzalnej straty w ewaluacjach [cytat z artykułu, źródła nie sprawdzałem].

### Stan (sprawdzony w kodzie 2026-12-11)
- `tests/run_skill_evals.py --baseline` już uruchamia scenariusze także bez skilli fabryki; flow-evals mierzą
  przebiegi całych zadań.
- `core-skill-authoring` robi próbę bez skilla tylko przy jego tworzeniu; skille mają datę `review`, ale przegląd
  nie mówi, co sprawdzić.
- `metrics.py --after-update` porównuje okno przed i po aktualizacji **fabryki** (odsetek revertów, blokady
  i błędy hooków). Zmiany **modelu** nic nie wyzwala.
- `tf-task` SKILL.md ma 14 999 znaków przy limicie 15 000: każde dopisanie wymaga cięcia gdzie indziej.

### Propozycja
1. **Wyzwalacz:** zmiana identyfikatora w `models_current` (`.tf/factory/config.yaml`, czytane przez
   `model_check.py`) albo nowy model w `usage.jsonl` → `tf doctor` i start sesji pokazują jedną linię „nowy model — przegląd skilli nie był robiony”.
   Bez automatycznego uruchamiania.
2. **Przebieg (płatny, tylko na zgodę człowieka):** `run_skill_evals.py --baseline --models <nowy>` dla skilli
   z największym kosztem kontekstu (najpierw `tf`, `tf-task`, skille `core-*` ładowane najczęściej wg
   `log_usage`); limit `--budget-usd`.
3. **Raport** `.tf/reports/skill-review-<model>.md`: per skill wynik z nim i bez niego, rozmiar w tokenach,
   werdykt: `pomaga` / `bez różnicy` / `szkodzi`. „Bez różnicy” i „szkodzi” to kandydaci do skrócenia albo
   usunięcia — decyduje człowiek, zmiana przez `core-skill-authoring` i bramkę skilli.
4. **Sygnał bierny:** `metrics.py --after-update` rozszerzone o zmianę modelu (model z `usage.jsonl`): te same
   wskaźniki przed i po.

### Testy
Wyzwalacz i raport bez sieci (atrapa wyników ewaluacji); werdykt z progów na danych testowych; przebieg płatny
nigdy w CI.

### Otwarte
- Próg „bez różnicy” (szum ewaluacji przy kilku scenariuszach na skill jest duży; być może potrzeba kilku powtórzeń).
- Czy to samo robić dla `core/CLAUDE.md` i reguł z `.claude/rules/` (ewaluacja przepływu bez nich).

## 2. Przy błędzie najpierw test, który go odtwarza

### Problem
`tdd_guard` wymaga czerwonego testu przed kodem i odrzuca „czerwień” bez wykonanej asercji
(`red_without_assertion`). Nie sprawdza jednak, że przy poprawce błędu test pada **na kodzie sprzed zmiany**
i z powodu zgłoszonego błędu. Test może być czerwony, bo woła funkcję, której jeszcze nie ma, albo sprawdzać coś
obok błędu. Artykuł „30 agentów” (wzorzec 16, „Reproduce-First Coding Agent”) robi to mechanicznie: nowy test
pada na starym kodzie i przechodzi na nowym, a stare testy nadal przechodzą.

### Stan (sprawdzony w kodzie 2026-12-11)
- `tf-task` nie ma osobnego typu zadania „błąd”; typ jest w wiadomości commitu kawałka (`finish-slice
  --message "fix(...)"`).
- `finish-slice` zbiera dowód weryfikacji (testy `related` albo `command`) tylko na kodzie po zmianie.

### Propozycja
1. Dla kawałka z typem `fix` `finish-slice` dodatkowo uruchamia testy kawałka (pliki testów z `--files`) na
   kodzie bazowym: pliki produkcyjne z commitu bazowego przebiegu, testy z kawałka (tymczasowy worktree,
   nie w drzewie roboczym).
2. Wymagane: na bazie **pada asercja** (ten sam rozpoznawacz co `red_without_assertion`), nie błąd importu ani
   składni; po zmianie przechodzi. Wynik trafia do dowodu kawałka (`reproduced: true/false`).
3. Brak odtworzenia → `GATE S<n>: FAIL` z opisem; wyjście awaryjne jak przy innych bramkach: `--reason` zapisany
   w dowodzie (np. błąd tylko w konfiguracji, nie do odtworzenia testem jednostkowym).
4. `references/` tf-task: jedna linia o tym, że przy błędzie pierwszy kawałek to test odtwarzający zgłoszenie
   (pamiętać o limicie znaków SKILL.md — raczej w referencji niż w SKILL.md).

### Testy
Repozytorium testowe z błędem: test odtwarzający → `reproduced: true`; test, który pada tylko na imporcie →
FAIL; test przechodzący na bazie → FAIL; `--reason` → przechodzi z zapisem.

### Otwarte
- Koszt czasu: drugi przebieg testów kawałka (tylko testy kawałka, więc zwykle krótki).
- Kawałek `fix` bez zmian kodu produkcyjnego (sam test) — pominąć sprawdzenie.

## Kolejność
Punkt 2 najpierw (mały, bez kosztu modelu, mechaniczny). Punkt 1 przy najbliższej zmianie modelu domyślnego;
wyzwalacz i raport można zrobić wcześniej, sam przebieg czeka na zgodę.
