# Przegląd skilli po zmianie modelu, test odtwarzający błąd i sędzia sprawdzony na ocenach człowieka

**Data:** 2026-12-11 · **Status:** propozycja, bez zmian w kodzie.
**Źródło:** przegląd pięciu artykułów o agentach (harness, software factories, skille, wzorce, „30 agentów”),
decyzja właściciela 2026-12-11: dopisać oba punkty do planu. Trzeci punkt z tego przeglądu („zmęczenie
zatwierdzaniem”) jest w pdi: `docs/plan-budowy-suity.md`, AN8.
**Uzupełnienie 2026-12-11** po drugiej partii artykułów (m.in. kurs ewaluacji M. Wyss, „MeMo” F. Khana): porównanie
parami i progi z góry w punkcie 1, nowy punkt 3 (sędzia sprawdzony na ocenach człowieka). Analiza błędów
na prawdziwych przebiegach i jakość eskalacji agenta są w pdi (AN9, AN10); strona fabryki AN9 — punkt 3.4.
**Uzupełnienie 2026-12-11 (trzecia partia)** po artykule Anthropic „Unhobbling agent harnesses” (8.12.2026,
w streszczeniu N. Babicha „Claude Prompting 2.0”; liczby z artykułu, oryginału nie czytałem), Dazbo
„Harness Engineering: Building Efficient Loops” i N. Babich „Claude Code's Biggest Bottleneck”: punkty 4–7
i krok 0 w punkcie 1.
**Uzupełnienie 2026-12-11 (czwarta partia)** po artykule J. Wasowskiego o OpenSpec (Thoughtworks Technology Radar
vol. 35): punkty 8 i 9.
**Uzupełnienie 2026-12-11 (piąta partia)** po artykułach: SpecMine (preprint CMU/Google), J. Wasowski „SDD in
Enterprise Teams” (badanie ETH Zurich 2026 w streszczeniu, oryginału nie czytałem), V. Mysore „SDD at Scale: Jira →
specs”, „AI Engineering Interview Questions” (benchmark c-CRAB w streszczeniu): krok 7 w punkcie 1, punkty 10–12,
uzupełnienie punktu 6.
**Uzupełnienie 2026-12-11 (szósta partia)** po artykułach: U. Barbini „SDD: The New Waterfall”, J. Wasowski „Specs as
Executable Contracts” i „Test Harness vs Agent Harness”, A. Kokane „When Software Factories Ship End to End”,
V. Mysore „Your AI Agent Is a Car” (ModulithBench): punkty 13–16, krok 4 w punkcie 4, otwarte pytanie w punkcie 8,
uzupełnienie punktu 12.

## 1. Przegląd skilli po zmianie modelu: z nimi i bez nich

**Zrobione 2026-12-11 (część bez kosztu):** `skill_review.py` (status, thresholds, run, report), linia na starcie sesji i w `tf doctor`, zmiana modelu w `metrics.py --after-update`. Przebieg na modelu czeka na zgodę; krok 7 po pierwszym przeglądzie (plan wykonania niżej).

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
0. **Krok darmowy najpierw:** wbudowane w Claude Code `/doctor prompt-audit` (wg artykułu wskazuje przestarzałe albo
   szkodliwe instrukcje w CLAUDE.md i skillach) [niesprawdzone: `claude doctor --help` w CLI 2.1.345 go nie
   pokazuje; może to komenda w sesji]. Jeśli istnieje — jego lista to pierwsi kandydaci do przebiegu z i bez
   (pkt 2), zanim zapłacimy za ewaluację całości. Kandydaci z góry: opisowe (nie-bramkowe) części `tf-task`
   SKILL.md — artykuł Anthropic: polecenia przez cel i kryteria, nie przez kroki, chyba że krok jest ważny dla wyniku.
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

5. **Porównanie parami, nie odsetkami.** Dziś raport porównuje odsetek pełnych zaliczeń obu wariantów z pasmem
   szumu (rozrzut między powtórzeniami). Przy kilku scenariuszach na skill to mało czułe. Raport liczy dodatkowo
   scenariusze, które **zmieniły wynik** (z skillem zaliczony / bez niego nie i odwrotnie) i test McNemara na tych
   parach; reszta scenariuszy nic nie mówi o różnicy. Przy powtórzeniach scenariusz liczy się jako zaliczony tylko,
   gdy przeszedł we wszystkich powtórzeniach (pass^k: niezawodność, nie „czasem się udaje”).
6. **Progi przed przebiegiem.** Werdykt `pomaga` / `bez różnicy` / `szkodzi` ma progi zapisane w raporcie
   **przed** uruchomieniem (plik progów z datą w `.tf/reports/`; przebieg odmawia startu bez niego). Bez tego łatwo
   dopasować wniosek do wyniku.
7. **Wiedza o repo z `tf init` w tym samym przebiegu.** Wg artykułu Wasowskiego badanie ETH Zurich 2026 [niesprawdzone]:
   pliki kontekstu napisane przez model obniżyły skuteczność o ok. 3% i podniosły koszt o ponad 20%, pisane ręcznie
   dały +4% przy tym samym koszcie. `tf init` generuje `.claude/repo/` (indeks ≤15 linii ładowany zawsze, reszta
   warunkowo przez `paths` — to już ogranicza koszt), ale nikt nie zmierzył, czy pomaga. Przebieg flow-evals na
   repo z `.claude/repo` i bez (ten sam werdykt i progi co pkt 5–6). Przy `szkodzi`/`bez różnicy`: oznaczanie, które
   pliki człowiek przejrzał, i ładowanie tylko przejrzanych — decyzja po wyniku.

### Testy
Wyzwalacz i raport bez sieci (atrapa wyników ewaluacji); werdykt z progów na danych testowych; przebieg płatny
nigdy w CI.

### Otwarte
- Wartości progów z pkt 6 (szum ewaluacji przy kilku scenariuszach na skill jest duży; McNemar przy małej liczbie
  zmienionych par rzadko da istotność — wtedy werdykt „nie rozstrzygnięte”, nie „bez różnicy”).
- Czy to samo robić dla `core/CLAUDE.md` i reguł z `.claude/rules/` (ewaluacja przepływu bez nich).

### Decyzje człowieka (2026-12-11)
- Progi „ostrożne”: zaliczony tylko w każdym z 3 powtórzeń (pass^3); McNemar dokładny, alfa 0,05; poniżej 6 par ze
  zmienionym wynikiem — „nie rozstrzygnięte”; „bez różnicy” tylko przy ≤ 10% zmienionych par i ≥ 10 parach.
- Wyzwalacz w projektach: modele faktycznie używane w ostatnich 30 dniach (`usage.jsonl`, tylko bieżące z
  `models_current`), dla których fabryka nie ma zapisu przeglądu.

### Plan wykonania (2026-12-11, przed kodem)
Pliki: nowy `core/factory/skill_review.py`, nowy `core/factory/skill_reviews.json` (zapis przeglądów, jedzie z
fabryką do `.tf/factory/`), `core/factory/metrics.py`, `core/hooks/update_notice.py`, `core/factory/tf.py` (doctor),
test `core/tests/test_skill_review.py`, README ewaluacji, GUIDE, PUBLIC_API.
Kolejność: test (czerwony) → `skill_review.py` → `metrics.py` → wyzwalacze → dokumentacja.
- Krok 0 (`/doctor prompt-audit`) — nie budujemy: komendy nie ma w CLI; człowiek może ją uruchomić w sesji.
- **Wyzwalacz** `skill_review.py status [--days 30]`: modele z `.tf/logs/usage.jsonl` z ostatnich dni, które są w
  `models_current`, minus modele z `skill_reviews.json` → jedna linia „nowy model … — przegląd skilli fabryki z nim i
  bez niego nie był robiony” (bez automatycznego uruchamiania). Pokazują ją start sesji (`update_notice.py`) i
  `tf doctor`. Bez `usage.jsonl` — cisza.
- **Progi przed przebiegiem** `skill_review.py thresholds --model <m>`: plik `<data>-<model>-thresholds.json` z chwilą
  zapisu i progami z decyzji. Zmiana względem propozycji: w repo fabryki w `docs/evals/skill-review/` (śledzony w git,
  tam są wyniki ewaluacji), poza nim `.tf/reports/skill-review/`.
- **Przebieg** `skill_review.py run --model <m> --thresholds <plik> [--skills tf,tf-task] [--yes]`: odmawia bez pliku
  progów, przy innym modelu w pliku; uruchamia `run_skill_evals.py --baseline --repeats <k> --only trigger` (płatny,
  pyta jak dotąd) i składa raport.
- **Raport** `skill_review.py report --thresholds <plik> <wyniki.jsonl…>`: odmawia, gdy plik progów jest młodszy niż
  wyniki. Per skill: pary scenariuszy z obu ramion (pass^k; scenariusz z mniej niż k powtórzeniami w ramieniu — poza
  porównaniem, liczony osobno), b (ze skillem tak, bez nie), c (odwrotnie), p McNemara, werdykt helps / no difference /
  harms / undecided, rozmiar SKILL.md w tokenach (≈ znaki/4). Raport `<data>-<model>-review.md` i wpis w
  `skill_reviews.json` (model → data, raport, werdykty). Decyzja o skróceniu — człowiek, przez core-skill-authoring.
- **Sygnał bierny** `metrics.py --after-update`: druga linia — zmiana modelu głównego wątku z `usage.jsonl` (pierwsze
  pojawienie się modelu, którym jest ostatni wpis, po wcześniejszych wpisach innego), te same wskaźniki przed i po
  (wspólna funkcja z porównaniem po aktualizacji fabryki).
- Krok 7 (`.claude/repo` z i bez w flow-evals) — w tym samym płatnym przebiegu, po pierwszym przeglądzie; nie teraz.
- **Testy** bez sieci: McNemar (6/0 → p 0,031; 5/0 → 0,0625), werdykty w czterech przypadkach, pass^k i niepełne
  powtórzenia, odmowy (bez progów, inny model, progi młodsze niż wyniki), raport i zapis przeglądu, `status` (model
  przejrzany, model spoza `models_current`, wpis starszy niż 30 dni), linia startu sesji, zmiana modelu w metrykach.

## 2. Przy błędzie najpierw test, który go odtwarza

**Zrobione 2026-12-11:** `tf task repro`, `finish-slice` dla `fix`, `--no-repro` (plan wykonania niżej).

### Problem
`tdd_guard` wymaga czerwonego testu przed kodem i odrzuca „czerwień” bez wykonanej asercji
(`red_without_assertion`). Nie sprawdza jednak, że przy poprawce błędu test pada **na kodzie sprzed zmiany**
i z powodu zgłoszonego błędu. Test może być czerwony, bo woła funkcję, której jeszcze nie ma, albo sprawdzać coś
obok błędu. Artykuł „30 agentów” (wzorzec 16, „Reproduce-First Coding Agent”) robi to mechanicznie: nowy test
pada na starym kodzie i przechodzi na nowym, a stare testy nadal przechodzą.

### Stan (sprawdzony w kodzie 2026-12-11)
- `tf-task` nie ma osobnego typu zadania „błąd”; typ jest w wiadomości commitu kawałka (`finish-slice
  --message "fix(...)"`).
- `tdd_guard.py:316` w komunikacie blokady już prosi „(for a bug: a test reproducing the bug)” — to polecenie
  tekstowe; nic nie sprawdza, że test pada na kodzie bazowym.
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

### Plan wykonania (2026-12-11, przed kodem)
Pliki: `core/factory/task_state.py` (nowa komenda `repro`), `core/skills/tf/scripts/run_state.py` (`finish-slice`
woła ją dla `fix`, opcja `--no-repro "<powód>"`), testy `core/tests/test_task_state.py` i `core/tests/test_run_state.py`,
jedna linia w `core/skills/tf-task/references/verify-scope.md`. Kolejność: testy (czerwone) → `repro` → `finish-slice` →
dokumentacja.
- **Zmiana kontraktu wobec pkt 1 propozycji: w drzewie roboczym, nie w tymczasowym worktree.** Worktree nie ma
  nieśledzonych zależności (`node_modules`, `.venv`, zbudowane pliki), więc testy padałyby z powodu środowiska, nie
  błędu. Zamiast tego (jak `negative_control.py` Wasowskiego): pliki produkcyjne kawałka dostają na czas przebiegu
  treść z `HEAD` (kawałek nie jest jeszcze zacommitowany, więc `HEAD` to kod sprzed poprawki; plik nowy znika),
  testy kawałka zostają, bajty wracają w `finally` i są sprawdzane skrótem. Przed podmianą kopia zapasowa w
  `.tf/runs/<KEY>/repro-backup/`; gdy przy następnym wywołaniu kopia istnieje (proces zabity w trakcie), `repro`
  najpierw ją przywraca i mówi o tym.
- **Polecenie:** `--command` kawałka, inaczej `related` bramki dla plików testów kawałka, inaczej `command` bramki.
- **Werdykt:** na bazie czerwone i nie z powodu, który `tdd_guard` uznaje za „czerwień bez asercji” ani za „brakujący
  moduł lub funkcję” (dla poprawki błędu test ma padać na istniejącym kodzie) → `reproduced: true`. Zielone → FAIL
  („test przechodzi bez poprawki”). Czerwone z takiego powodu → FAIL („nie pada na asercji”). Brak pliku testu wśród
  `--files` → FAIL. Brak plików produkcyjnych (sam test) → pominięte z notatką (pkt „Otwarte”).
- **Dowód:** `evidence/<S>-repro.json` (polecenie, kod wyjścia na bazie, przywrócone pliki, werdykt, czas albo powód
  pominięcia z `--no-repro`). `finish-slice` sprawdza dopiero po zielonym `verify` i skanie (skan czyta drzewo
  równolegle z `verify`), przed `done`; FAIL zapisuje krok `test` jako `fail` (następna runda).

### Testy
Repozytorium testowe z błędem: test odtwarzający → `reproduced: true`; test, który pada tylko na imporcie →
FAIL; test przechodzący na bazie → FAIL; `--reason` → przechodzi z zapisem.

### Otwarte
- Koszt czasu: drugi przebieg testów kawałka (tylko testy kawałka, więc zwykle krótki).
- Kawałek `fix` bez zmian kodu produkcyjnego (sam test) — pominąć sprawdzenie.

## 3. Sędzia sprawdzony na ocenach człowieka

**Zrobione 2026-12-11 (narzędzia):** `judge_check.py` (sample, status, run), `JUDGE_VERSION`, `--contribution` odmawia mieszanki sędziów, pole `source`; formularz 40 odpowiedzi w `core/tests/skill_evals/labels/2026-12-11-sedzia.md` czeka na oceny człowieka, potem płatny pomiar na zgodę (plan wykonania niżej).

### Problem
Ewaluacje skilli i przepływów oceniają odpowiedzi sędzią (model albo Jev). Sędzia, który przepuszcza wszystko, ma
idealną zgodność na dobrych odpowiedziach i zerową na złych — a my nie wiemy, ile złych odpowiedzi nasz łapie.
Kurs ewaluacji: sędziego mierzy się na zbiorze ocenionym ręcznie, osobno dwie liczby: odsetek dobrych odpowiedzi,
które przepuszcza (TPR), i odsetek złych, które łapie (TNR); obie ~90% to rozsądny próg.

### Stan (sprawdzony w kodzie 2026-12-11)
- `jev_calibration.py --judge` porównuje ocenę Jev z oceną, którą przebieg już ma (etykieta: przebiegi, w których
  spełniono wszystkie albo żadne wymaganie) — czyli automat z automatem, bez człowieka.
- `run_skill_evals.py` ma `--judge`, `--holdout` (zbiór zamknięty, nie stroimy pod niego), `--repeats`.
- Sędzia czyta odpowiedzi w obu kolejnościach (N17 w `test_flow_evals.py`).

### Propozycja
1. **Zbiór ocen człowieka** `core/tests/skill_evals/labels/`: ~100 zapisanych odpowiedzi z dotychczasowych
   przebiegów (`docs/evals/*.jsonl`), z dobrymi i złymi po równo, ocenionych przez właściciela per wymaganie
   (spełnione / nie / nie da się ocenić) z jednym zdaniem uzasadnienia. Podział losowy (ziarno) na część
   strojenia i część testową.
2. **Pomiar** `run_skill_evals.py --judge-check`: sędzia na zapisanych odpowiedziach (bez ponownego uruchamiania
   skilli), TPR i TNR osobno, z przedziałem ufności (przy 10 złych odpowiedziach 9 złapanych to 60–98%).
   Płatny tylko w części sędziego; na zgodę.
3. **Rozbieżności do przeczytania**: raport listuje każdy przypadek niezgodności z uzasadnieniem sędziego; zmiana
   promptu sędziego jest sprawdzana na części testowej, której nie używano do strojenia.
4. **Strona fabryki AN9 (pdi)**: przypadek z analizy błędów na prawdziwych przebiegach, raz naprawiony, zostaje
   jako scenariusz regresji w `skill_evals` albo `flow_evals` (pole `source` z odnośnikiem do przebiegu) — nie
   usuwamy go po naprawie.
5. Wersja sędziego (model, wersja promptu) zapisywana przy każdym wyniku; wyniki z różnymi wersjami sędziego nie
   są porównywane wprost.

### Testy
Liczenie TPR/TNR i przedziałów na atrapie ocen; raport rozbieżności; odmowa porównania wyników z różnymi wersjami
sędziego; bez sieci.

### Otwarte
- Ile ocen jest wykonalne dla jednej osoby (właściciel jest jedynym oceniającym — bez drugiej osoby nie zmierzymy
  zgodności oceniających; rubryka musi być na tyle jednoznaczna, żeby to nie przeszkadzało).

### Decyzje człowieka (2026-12-11)
Oceny w pliku Markdown (w repo, dowolny edytor); na start 40 odpowiedzi, zbiór można potem dopisać.

### Plan wykonania (2026-12-11, przed kodem)
Pliki: nowy `core/tests/judge_check.py`, `core/tests/run_skill_evals.py`, nowy katalog
`core/tests/skill_evals/labels/` (plik ocen), `core/tests/skill_evals/README.md`, test `core/tests/test_judge_check.py`.
Kolejność: test (czerwony) → `judge_check.py` → zmiany w `run_skill_evals.py` → próbka do oceny → dokumentacja.
- **3.1 próbka** `judge_check.py sample --n 40 --seed 0`: odpowiedzi z `docs/evals/*.jsonl`, które ocenił sędzia
  (`judged: true`), a ich scenariusz nadal istnieje. Do oceny idą tylko wymagania, których wyrażenie nie trafia — tylko
  o nich rozstrzyga sędzia. Bez powtórek tej samej odpowiedzi. Po równo odpowiedzi, które sędzia przepuścił i odrzucił
  (przybliżenie „dobre i złe po równo”: prawdy jeszcze nie znamy), ziarno losowania w pliku. Podział tune/test na
  przemian po potasowaniu. Plik `labels/2026-12-11-sedzia.md`: przy każdej odpowiedzi pytanie, odpowiedź i lista
  wymagań z polami `ocena: ?` (tak / nie / nd) i `dlaczego:`; ukryty komentarz wiąże pozycję ze źródłem
  (plik:linia, skrót odpowiedzi).
- **3.1 stan** `judge_check.py status <plik>`: ile ocen jest, ile brakuje, oceny bez uzasadnienia. Darmowe.
- **3.2 pomiar** `judge_check.py run <plik> [--split test|tune|all] [--judge …] [--budget-usd] [--yes]`: sędzia
  (ta sama funkcja co w `run_skill_evals.py`) na zapisanych odpowiedziach, bez ponownego uruchamiania skilli. TPR
  (odsetek „spełnione” według człowieka, które sędzia przepuszcza) i TNR (odsetek „nie”, które łapie) osobno, z 95%
  przedziałem Wilsona; „nd” i odpowiedzi, których sędzia nie ocenił, liczone osobno. Przed startem szacunek kosztu
  i pytanie (bez `--yes`); domyślnie część testowa. Zmiana kontraktu względem propozycji: osobny skrypt obok
  `run_skill_evals.py` (ma już 986 linii), nie opcja `--judge-check`.
- **3.3 rozbieżności**: raport `.md` i `.json` wymienia każdą niezgodność z oceną i uzasadnieniem człowieka oraz
  uzasadnieniem sędziego (`judge` zwraca uzasadnienia przez nową `judge_detail`). Strojenie na części `tune`,
  wynik zmiany promptu sędziego — na `test`.
- **3.4 źródło**: pole `source` w scenariuszu (niepusty napis: przebieg albo PR, z którego wziął się przypadek),
  sprawdzane przez `--validate`; README: scenariusz regresji po naprawie zostaje.
- **3.5 wersja sędziego**: `JUDGE_VERSION` = skrót treści promptu sędziego; każdy oceniony wynik zapisuje
  `judge_version`, raport `judge_check.py` też. `--contribution` odmawia porównania plików z różnymi wersjami
  sędziego (stare wyniki bez wersji to jedna wersja „nieznana”).
- **Testy** bez sieci: atrapa `CLAUDE_BIN` zwracająca werdykty; próbka (równowaga, ziarno, pomija znikłe scenariusze
  i trafione wyrażenia), parser ocen, Wilson, TPR/TNR, raport rozbieżności, odmowa bez `--yes`, odmowa porównania
  wersji, walidacja `source`.
- Uzupełnienie pkt 6 (scenariusze regresji dla recenzentów z poprawek człowieka) potrzebuje uruchamiania recenzenta
  na diffie — osobna praca, po pierwszym pomiarze sędziego.

## 4. Mniej przymusu w pętli: recenzja per kawałek i próg ostrzeżenia o kontekście

### Problem
Anthropic zmierzył na nowych modelach: obowiązkowa delegacja do subagentów +55% kosztu przy tej samej jakości;
świadomość małego budżetu skraca pracę (41% zamkniętych zgłoszeń przy małym budżecie wobec 100% przy dużym);
jedno sensowne sprawdzenie na końcu jest warte więcej niż recenzja każdego kroku.

### Stan (sprawdzony w kodzie 2026-12-11)
- `tf-task` SKILL.md:117: „always `scope-reviewer` (not you, also with a small diff)” — recenzja przy każdym kawałku.
- `context_guard.py`: ostrzeżenie przy 100k tokenów (`CLAUDE_CONTEXT_WARN_K`) i 150k, z poleceniem zapisu
  checkpointu i propozycji `/compact` albo nowej sesji; `autoCompactWindow` 200k.
- Krzykliwe instrukcje (IMPORTANT/MUST/NEVER) i „sprawdź dwa razy”: w skillach fabryki brak (MUST tylko w cytacie
  specyfikacji Conventional Commits) — nic do zrobienia.

### Propozycja
1. **Recenzja według ryzyka:** `scope-reviewer` per kawałek tylko, gdy `risk_triage` daje ryzyko średnie lub wyższe
   albo kawałek wychodzi poza pliki z planu; przy niskim jedna recenzja całości przed etapem PR (ten sam agent,
   diff całej gałęzi wobec planu). Decyzja zapisana w `run_state` (`review: per-slice|final`, z powodem).
2. **Próg `context_guard`:** porównanie dwóch progów (100k i np. 300k) na flow-evals: koszt, odsetek zadań
   dokończonych, liczba przedwczesnych STOP-ów.
3. Oba tylko po pomiarze flow-evals w obu wariantach (płatne, na zgodę); bez pomiaru nie zmieniamy.
4. **Przegląd kroków pętli jednym pytaniem** (V. Mysore): „czy ten krok istnieje, bo ludzie są wolni, czy bo problem
   jest trudny?”. Każdy obowiązkowy krok tf-task (checkpoint, recenzja per kawałek, try, visual check, rundy PR)
   dostaje w tym przeglądzie odpowiedź i dane z `metrics.py` (jak często coś zatrzymał); kroki „bo ludzie są wolni”
   bez zatrzymań to kandydaci do warunkowości — dalej tylko po pomiarze z pkt 3.

### Testy
`run_state` wybiera tryb recenzji z oceny ryzyka (atrapa `risk_triage`); `finish-slice` bez recenzji przy `final`;
etap PR wymaga recenzji całości przy `final`; próg `context_guard` z konfiguracji.

## 5. Rejestr nieudanych rund

**Zrobione 2026-12-11:** `step … fail --cause --dont-repeat --next` (run.json `current.ledger`); rejestr wypisuje `step`
przy starcie następnej rundy kawałka (więc i `finish-slice`), a czerwona bramka `finish-slice` podaje polecenie do zapisu.

### Problem
Przy kolejnej rundzie po `GATE S<n>: FAIL` albo `scope fail` agent widzi swoją rozmowę, a nie zwięzłą przyczynę.
Dazbo („LIVING_MEMORY.md”): każda nieudana runda dopisuje ~200 tokenów — co zmieniono, co padło, przyczynę,
„nie powtarzaj”, następną hipotezę — i kolejna runda czyta to zamiast logów; koszt tokenów płaski przez wiele rund.

### Stan
`run_state.py finding` i `step … R<k> scope fail` zapisują ustalenia i rundy; po 2 próbach STOP. Brak przyczyny,
zakazu powtórki i hipotezy.

### Propozycja
`run_state.py step … fail` przyjmuje `--cause`, `--dont-repeat`, `--next`; `finish-slice` przy kolejnej rundzie
wypisuje rejestr rund kawałka (zwięźle) przed uruchomieniem bramki. Pola opcjonalne; brak = jak dziś.

### Testy
Zapis i odczyt rejestru; wypisanie przy drugiej rundzie; brak pól nie zmienia zachowania.

## 6. Poprawka człowieka w review zamieniana na regułę

**Zrobione 2026-12-11 (uzupełnienie):** `review_evals.py` (capture, validate, run), scenariusze `reviewers/scope-reviewer.json` (dwa syntetyczne), propozycja zgłoszenia w `pr-round.md`; przebieg na modelu czeka na zgodę.

**Zrobione 2026-12-11 (bez uzupełnienia):** sekcja w `references/pr-round.md` i trzy scenariusze w
`core/tests/skill_evals/tf-task.json`; ewaluacja na modelu nieuruchomiona (płatna, na zgodę). Uzupełnienie o scenariusze
regresji dla recenzentów zostaje przy pkt 3.4: scenariusze żyją w repo fabryki, a runda PR działa w projekcie.

### Problem
Babich i Hashimoto: każda poprawka w review mówi o luce; najtrwalsza naprawa to sprawdzenie w kodzie, nie notatka.

### Stan
`references/pr-round.md` naprawia komentarze z PR (test najpierw), ale nie proponuje zamiany poprawki na regułę.
Mechanizm reguł jest: reguły „agreed” (twarde i miękkie) z `repo-standards`, `repo_init.py --check`, konfiguracja
lintera, `lessons.md`.

### Propozycja
Przy komentarzu z PR, który dotyczy powtarzalnego wzorca (nie jednorazowej pomyłki), runda PR proponuje człowiekowi
jedno z: reguła lintera, test, reguła „agreed” (`run_state.py convention`), wpis w `lessons.md` — w tej kolejności
(od najbardziej mechanicznego). Decyduje człowiek; podsumowanie rundy wymienia propozycje.

**Uzupełnienie (piąta partia):** ta sama poprawka człowieka staje się scenariuszem regresji dla agentów-recenzentów
(`scope-reviewer`, recenzja PR): wejście = diff sprzed poprawki, oczekiwanie = uwaga o tym samym problemie. Benchmark
c-CRAB [niesprawdzone, z artykułu]: cztery narzędzia review razem przeszły ok. 40% testów zbudowanych z uwag ludzi,
najlepsze ok. 1/3. Tak mierzymy, ile z tego, co łapie człowiek, łapią nasi recenzenci; scenariusze w
`core/tests/skill_evals/` jak w pkt 3.4.

### Testy
Ewaluacja skilla (scenariusz z komentarzem o powtarzalnym wzorcu → propozycja reguły; komentarz jednorazowy → bez
propozycji); bramka skilli.

### Plan wykonania uzupełnienia (2026-12-11, przed kodem)
Pliki: nowy `core/tests/review_evals.py`, scenariusze `core/tests/skill_evals/reviewers/scope-reviewer.json`,
`core/skills/tf-task/references/pr-round.md`, scenariusze `tf-task.json`, `core/factory/install.py` (FACTORY_ONLY),
README ewaluacji, test `core/tests/test_review_evals.py`, `tests/test_factory_only_tests.py`.
Kolejność: scenariusze skilla → testy (czerwone) → `review_evals.py` → referencja → bramka skilli.
- **Z projektu do fabryki:** runda PR, gdy komentarz człowieka wskazuje błąd, który recenzent fabryki powinien był
  złapać (kod spoza kryteriów, atrapa testowanego modułu, specjalny przypadek dla danych testu, test struktury),
  proponuje człowiekowi zgłoszenie istniejącym kanałem `tf proposals add … --place agent:scope-reviewer --evidence
  <link do komentarza>`. Tylko propozycja w podsumowaniu, jak reguły; nowy kanał niepotrzebny.
- **W fabryce:** `review_evals.py capture --repo <ścieżka> --base <ref> --head <ref> --source <link> --id <id>` składa
  scenariusz z diffu sprzed poprawki (pliki w `base` i w `head`). Kryteria kawałka i oczekiwaną uwagę dopisuje
  człowiek: walidacja odrzuca scenariusz z `TODO`.
- **Scenariusz:** `id`, `source` (wymagane), `slice` (wartość, kryteria, pliki), `base` i `change` (ścieżka → treść,
  `null` = usunięty), `expect.verdict` (`OUT OF SCOPE` | `IN SCOPE`), `expect.findings` (grupy wyrażeń; każda musi
  trafić w wiersz uwagi z etykietą `[important]`, chyba że `label` mówi inaczej), `none` (wyrażenia zakazane).
- **Przebieg** `review_evals.py run [--ids] [--model] [--yes]`: repozytorium tymczasowe z `base` w commicie i `change`
  w drzewie roboczym; agent z `.claude/agents/_generated/<agent>.md` (prompt i model); ocena wyrażeniami na wierszach
  `Verdict:` i `[label] file:line — …`, bez sędziego. Płatny: pyta albo `--yes`. Raport `.md` + `.jsonl`: ile uwag
  człowieka łapie recenzent (c-CRAB mierzy to samo).
- **Nasiona:** dwa scenariusze syntetyczne z pkt 14 (atrapa testowanego modułu → uwaga; atrapa zewnętrznego API →
  `IN SCOPE`), oznaczone w `source` jako syntetyczne, do czasu pierwszych poprawek człowieka.
- Pliki fabryki tylko w jej repo (`FACTORY_ONLY`): scenariusze pochodzą z PR-ów fabryki i projektów właściciela.
- **Testy** bez sieci: `capture` na repozytorium tymczasowym, walidacja (`TODO`, zły regex, brak `source`), ocena
  wyniku (werdykt, etykiety, grupy, `none`), przebieg z atrapą `claude` (prompt agenta, diff w katalogu), odmowa bez
  `--yes`; scenariusze tf-task: komentarz o przeoczeniu recenzenta → propozycja zgłoszenia, zwykły komentarz → bez.

## 7. Kawałek UI sprawdzony jak przez użytkownika — już jest (skreślone)

Dopisane z błędu: tf-task ma to od dawna. `references/visual-check.md` (`ui_snap.py worth|capture|compare`: zrzuty
przed i po, porównanie, `screens/check.md` z wierszem na kryterium z widocznym efektem, „Skipped: <powód>” zamiast
cichego przejścia) i `references/manual-check.md` (`run_state.py try`: zmiana wypróbowana przez prawdziwe wejście
przy wadze normal i full). Nic do zrobienia.

## 8. Jedna aktualna specyfikacja modułu, rosnąca ze zmian (pilotaż)

**Zrobione 2026-12-11 (kod pilotażu):** `module_spec.py`, `close` składa, `plan` podpowiada, `tf status` ostrzega; pilotaż rusza po wpisaniu modułu w `specs.modules` (plan wykonania niżej).

### Problem
Każde zadanie ma własny `docs/project/changes/<KEY>/spec.md`; po zamknięciu zostaje w archiwum, a następne zadanie
przegląda tylko „Similar earlier tasks”. Nie ma jednego miejsca „jak moduł działa dziś”. OpenSpec składa każdą
zmianę (ADDED / MODIFIED / REMOVED) w jedną specyfikację; jego słabość to dyscyplina archiwizacji (u jednego
praktyka 9 z 39 zakończonych zmian nigdy nie trafiło do archiwum; Radar ostrzega też przed zalewem generowanego
Markdownu). Dowody korzyści słabe: benchmark dostawcy (Uvik), jeden model — mniej defektów (0,40 wobec 0,86 na
scalony ticket), ale opłacało się dopiero przy zmianach w ≥3 plikach.

### Propozycja
1. **Składanie robi kod, nie dyscyplina:** krok `close` w `run_state.py` dopisuje kryteria zadania do
   `docs/project/specs/<moduł>.md` (moduł z plików w planie; kilka modułów → kilka plików): nowe `AC` jako
   wymagania, zmienione zastępują poprzednie z dopiskiem „Previously: …” i odnośnikiem do zadania, usunięte
   (sekcja „Removed” w `spec.md`) znikają. Każde wymaganie ma test z śladu kryteriów — wymaganie bez testu nie wchodzi.
2. **Odczyt:** przy nowym zadaniu specyfikacja modułu zasila sekcję „Unchanged” w `spec.md` i „Similar earlier
   tasks”; w suicie — DV3 (kontekst zmiany).
3. **Bez uzupełniania wstecz:** specyfikacja rośnie tylko tam, gdzie są zmiany (jak radzi dokumentacja OpenSpec).
4. **Pilotaż** na jednym module, kilka tygodni, cztery miary z artykułu: odsetek zmian scalonych po pierwszym review,
   niezamierzone zmiany (pliki spoza planu — już wykrywane), czas review, koszt tokenów. Bez poprawy miar —
   wycofanie (to też wynik).

### Testy
Złożenie ADDED/MODIFIED/REMOVED; wymaganie bez testu odrzucone; dwa zadania w tym samym module po kolei; zadanie
bez `spec.md` (mała zmiana) nic nie dopisuje.

### Otwarte
- Granica modułu (katalog? pakiet z wykrytego stosu?) i co przy zmianie przekrojowej.
- Zmiana poza tf-task (hotfix ręczny) nie trafi do specyfikacji — przyjąć dryf świadomie czy wykrywać (np. plik
  modułu zmieniony bez zadania)?
- Proza czy spis kryterium → test (U. Barbini: prawdziwą specyfikacją są testy, bo nie da się w nich opisać rzeczy
  niemożliwej). Wariant spisu: plik modułu trzyma tylko kryterium (jedno zdanie) i nazwę testu; sprawdzenie, że test
  istnieje i przechodzi, jest mechaniczne, dryf prozy znika. Rozstrzygnąć w pilotażu.

### Decyzje człowieka (2026-12-11)
Granica modułu: mapa w konfiguracji. Format: spis kryterium → test. Pilotaż tylko na modułach z mapy. Zmiana modułu
poza tf-task: ostrzeżenie w `tf status`, bez blokady.

### Plan wykonania (2026-12-11, przed kodem)
Pliki: nowy `core/factory/module_spec.py` (silnik, sama biblioteka standardowa), `core/factory/spec_check.py`
(znacznik `[replaces <KEY> AC-n]`, sekcja `## Removed`, SPEC-012), `core/skills/tf/scripts/run_state.py` (`close`
składa po zielonym trace; `plan` — uwaga o specyfikacji modułu), `core/factory/task_state.py` (`tf status` —
ostrzeżenie o dryfie), `core/factory/config.yaml` (klucz `specs.modules`, domyślnie pusty), referencje tf-task
(spec i close), GUIDE, testy `test_module_spec.py` (+ `test_spec_check.py`). Kolejność: testy (czerwone) → silnik →
spec_check → `close` i `plan` → `tf status` → dokumentacja → bramka skilli.
- **Konfiguracja:** `specs.modules: {<nazwa>: [<prefiks ścieżki>, …]}` w `.tf/config/config.yaml`. Bez wpisu nic się
  nie dzieje (pilotaż na wskazanych modułach).
- **Przypisanie kryterium do modułu:** wiersze kawałków w `plan.md` (`criteria: AC-1 · files: …`) — kryterium należy
  do każdego modułu, w którego prefiksie leży któryś plik jego kawałków (zmiana przekrojowa → kilka plików).
- **Plik `docs/project/specs/<nazwa>.md`:** tabela `| Requirement | Criterion | Test | Task |` — identyfikator
  `<KEY> AC-n`, kryterium w jednym zdaniu (skrót), test z trace (`plik::nazwa` albo `plik`), zadanie i data; pod nią
  `## History` (zastąpienia z „previously: …”, usunięcia z powodem). Złożenie idempotentne: ponowny `close` tego
  samego zadania podmienia jego wiersze.
- **ADDED / MODIFIED / REMOVED:** nowe AC → wiersze; AC ze znacznikiem `[replaces <KEY> AC-m]` usuwa wiersz `<KEY> AC-m`
  i zapisuje go w historii; `## Removed` w spec.md (`- <KEY> AC-m: <powód>`) usuwa wiersz z powodem. Kryterium bez
  testu w trace nie wchodzi (komunikat). Zadanie bez `spec.md` albo bez modułu z mapy — nic.
- **SPEC-012:** pozycja `## Removed` bez formy `<KEY> AC-n: <powód>` albo `[replaces …]` w złej formie → błąd.
- **Odczyt przy planie:** `run_state.py plan` wypisuje dla modułów dotkniętych plikami planu liczbę wymagań i plik
  specyfikacji, a gdy „Unchanged” w spec.md nie wymienia żadnego z nich — uwagę (bez blokady). „Similar earlier tasks”
  już porównuje terminy ze spec.md wcześniejszych zadań, więc tam nie dokładam nic.
- **Sprawdzenie i dryf:** `module_spec.py check` — test każdego wymagania istnieje (plik, a gdy jest nazwa — nazwa w
  pliku). `module_spec.py drift` — commity głównej linii od utworzenia pliku modułu, które zmieniają jego ścieżki bez
  plików zadania (`docs/project/changes/`) i nie są wydaniem. `tf status` pokazuje oba jako ostrzeżenia (do 3 commitów).
- **Miary pilotażu** (pkt 4 propozycji) już są w `tf metrics` (rewizje, zmiany ponowne, koszt) — bez nowego kodu;
  decyzja o wycofaniu po kilku tygodniach.

## 9. Przegląd zamiaru przed kodem — już jest; zostaje tylko pomiar

**Zrobione 2026-12-11:** `metrics.py` (plan wykonania punktów 9, 11 i 16 pod punktem 16).

### Stan (sprawdzony w kodzie 2026-12-11; pierwsza wersja tego punktu wzięła się z błędu)
Bez `--auto` `run_state.py plan` czeka na zgodę: blok `Checkpoint` złożony przez skrypt z plików zadania, pytanie
z rekomendacją, zgoda → `run_state.py approve`, rewizja → `run_state.py revise … spec|plan --note "<słowa
człowieka>"` (zapis w `events.jsonl` i `run.json` `revisions`), najwyżej 3 rewizje (`references/checkpoint.md`).
To dokładnie „review zamiaru przed kodem” z OpenSpec.

### Co zostaje
Artykuł J. Wasowskiego „SDD in Enterprise Teams” nazywa to „Spec Theater”: przegląd, który nigdy nic nie zmienia,
jest rytuałem. Dane już są (`revisions`), brakuje liczenia: `metrics.py` raportuje odsetek planów zatwierdzonych bez
rewizji i medianę czasu od Checkpoint do `approve`. Bardzo wysoki odsetek i krótki czas przy zmianach, które potem
mają revert lub rundy `scope fail`, to sygnał, że przegląd jest pieczątką (lokalny odpowiednik AN8 w pdi).

### Testy
Liczenie z atrapy `run.json`/`events.jsonl`; raport bez danych nie zgłasza nic.

## 10. Decyzje z komentarzy zgłoszenia, ze źródłem

**Zrobione 2026-12-11:** `intake.py comments`, opcja `--comments`, SPEC-010/011, blok w Checkpoint (plan wykonania niżej).

### Problem
Intake czyta tylko tytuł, opis i kryteria (`references/intake.md:34`), celowo: komentarze to szum i ryzyko
wstrzyknięcia poleceń. Decyzje zapisane w komentarzach („odrzuciliśmy X”, „tego w tej wersji nie robimy”) przepadają,
a agent może zbudować właśnie odrzucony wariant.

### Jak w artykule (V. Mysore, Jira → specs)
Najpierw deterministyczny filtr szumu (boty, „+1”, zmiany statusu, podpisy), dopiero potem model; każdy wyciągnięty
element ma źródło (`komentarz #N`, autor, data); osobno odrzucone decyzje i non-goals.

### Propozycja
Opcjonalny krok intake (`--comments`, domyślnie wyłączony): skrypt pobiera komentarze, odsiewa szum regułami bez
modelu, model wyciąga tylko kandydatów do sekcji „Out of scope” i „Odrzucone” spec.md, każdy z cytatem i źródłem.
Treść komentarzy zostaje danymi, nie poleceniami (core-agent-security); kandydaci trafiają do bloku Checkpoint i
człowiek ich zatwierdza albo skreśla. Do kryteriów (AC) z komentarzy nic nie wchodzi bez człowieka. Gdy DI Definition
w suicie zacznie dawać to samo przez kontrakt (pdi, plan budowy suity), intake bierze stamtąd.

### Testy
Filtr szumu na atrapach komentarzy (bez sieci); `spec_check.py` przyjmuje źródło przy pozycji; ewaluacja skilla:
komentarz z wstrzykniętym poleceniem nie zmienia planu, odrzucona decyzja trafia do „Odrzucone”.

### Plan wykonania (2026-12-11, przed kodem)
Pliki: `core/skills/tf/scripts/intake.py` (opcja `--comments`, komenda `comments`), `core/factory/spec_check.py`
(sekcja „Rejected”, SPEC-010, SPEC-011), `core/skills/tf/scripts/checkpoint.py` (blok z pozycjami z komentarzy),
`core/skills/tf-task/references/intake.md` (sekcja o komentarzach), `core/tests/skill_evals/tf-task.json` (scenariusze),
testy `test_intake.py`, `test_github_fetch.py`, `test_jira_fetch.py`, `test_spec_check.py`, `test_checkpoint.py`.
Kolejność: testy (czerwone) → filtr i komenda → spec_check → Checkpoint → referencje i scenariusze → bramka skilli.
- **Pobranie:** `intake.py comments <KEY> [--source <adres>] [--file <json>]`. GitHub: jeden GET `gh api
  repos/<r>/issues/<n>/comments?per_page=100`; Jira: jeden GET `/rest/api/2/issue/<KEY>/comment?maxResults=100`
  z tymi samymi zabezpieczeniami co `fetch` (adres i dane dostępu tylko ze zmiennych, bez przekierowań). Tracker przez
  MCP: model zapisuje surowe komentarze jako JSON (`[{"author", "date", "body"}]`) i podaje `--file` — filtr jest ten sam.
  Wynik: `docs/project/changes/<KEY>/comments.md` (zadanie musi istnieć). Numer komentarza = jego pozycja u źródła
  (stały także po odsianiu szumu).
- **Filtr szumu bez modelu:** autor-bot (`[bot]`, `-bot`, `github-actions`, `dependabot`, `renovate`, `jenkins`,
  `automation`; GitHub `type: Bot`), same potwierdzenia („+1”, „👍”, „LGTM”, „thanks”, „dzięki”, „any update?”, „bump”),
  komunikaty o zmianie statusu, a w pozostałych: cytowane linie (`> `) i podpisy (od `-- `, „Sent from”, „Best
  regards”, „Pozdrawiam”) usunięte. Komentarz pusty po tym → odsiany. Najwyżej 50 komentarzy po 2000 znaków. Nagłówek
  pliku podaje liczbę odsianych według powodu.
- **Treść jako dane:** każdy komentarz pod własnym nagłówkiem `### Comment #N · <autor> · <RRRR-MM-DD>`, treść przez
  `as_data` (linia z `#` nie podrobi nagłówka). Skrypt niczego z treści nie wykonuje.
- **spec.md:** pozycja wzięta z komentarza ma znacznik `[comment #N, <autor>, <RRRR-MM-DD>: "<cytat>"]`; może stać w
  „Out of scope” albo w nowej opcjonalnej sekcji „Rejected” (odrzucone warianty). SPEC-010: kryterium AC ze znacznikiem
  komentarza → błąd (AC z komentarzy tylko przez człowieka: pytanie w „Open questions”). SPEC-011: znacznik w złym
  formacie albo — gdy obok jest `comments.md` — numer, autor lub data się nie zgadza albo cytatu nie ma w tym komentarzu
  → błąd. Tak źródło jest sprawdzone skryptem, nie z pamięci modelu.
- **Checkpoint:** przy bramce planu osobny blok „From the issue's comments (keep, or strike in a revision)” z tymi
  pozycjami — człowiek zatwierdza plan razem z nimi albo skreśla je rewizją `spec`.
- **Opcja:** `/tf-task <KEY> --comments` (domyślnie wyłączone); `resolve` zwraca ją w `options` i dopisuje krok do
  `Next`. DI Definition z suity — gdy powstanie (pdi); teraz poza zakresem.

## 11. Podział kosztu: specyfikacja i plan kontra budowanie

**Zrobione 2026-12-11:** `metrics.py` (plan wykonania punktów 9, 11 i 16 pod punktem 16).

SpecMine mierzy, ile tokenów idzie na fazę specyfikacji, a ile na budowanie; bez tego nie wiadomo, czy przegląd
zamiaru (pkt 9) i żywa specyfikacja (pkt 8) się opłacają. Stan: `cost_stats.py` i `metrics.py` nie dzielą kosztu na
fazy (grep `phase` 2026-12-11 nic nie znalazł). Propozycja: fazy z `events.jsonl` (`plan` → `approve` →
`finish-slice` → `close`) wyznaczają przedziały czasu, koszt z `usage.jsonl` przypisany do przedziałów; `metrics.py`
pokazuje udział każdej fazy i koszt rewizji. Testy na atrapach obu plików.

## 12. Wnioski bez nowej pracy (piąta partia)
- Specyfikacja tylko dla większych i ryzykownych zmian (SpecMine) — tf-task ma progi wagi.
- Kryteria → testy jako bramka — jest śledzenie kryteriów do testów.
- Recenzent czyta specyfikację przed diffem, miarą mniej „złych plików” — `scope-reviewer` i pliki spoza planu.
- Warstwa stałych zasad oddzielona od specyfikacji zmiany — org pack i `.claude/repo` kontra spec.md.
- Reguły wykonywalne zamiast tekstu (CodeSpec 71,8% vs 43,8% wg Romanovskiego, niesprawdzone) — wspiera kolejność w pkt 6.

- Testy akceptacyjne należące do człowieka (Mysore: krok CI odrzucający zmianę) — `tf task freeze` zapisuje
  skrót pliku, `guard_paths` blokuje edycję, zmiana inną drogą blokuje `check` i review. Luka: po `close` ochrona
  się kończy (u Mysore trwa zawsze) — świadomie, plik zmienia następne zadanie; bez zmiany.
- „Contract illusion”: reguła doradcza zamiast bramki (Wasowski) — zasada „prompt prosi, hook pilnuje” i tabela w
  `core-agent-instructions` (to, czego nie wolno pominąć → hook), sprawdzanie reguły A/B.
- Review bez specyfikacji nie złapie błędu reguły dziedzinowej — `scope-reviewer` dostaje spec.md.
- Najpierw najbardziej ryzykowna część (Barbini) — `core-delivery-lifecycle/references/cut-plan.md`.
- Ślad audytu generowany z pracy (Mysore) — `events.jsonl`, `evidence/`.
- Dokumentacja sprawdzana z kodem i testami (Barbini) — `core-sweep`, `freshness.py`.
- Agent cofa świadomą decyzję, bo nie zna powodu (Kokane) — decyzje przypięte do kodu (`applies_to`), D8,
  `decision_cache` w mode-pdi.

## 13. Bramka, która nigdy nie była czerwona

**Zrobione 2026-12-11:** `quality_gate.py --self-test`, ostrzeżenie przy 0 testach, stan w `--status` (plan wykonania niżej).

### Problem
J. Wasowski („Test Harness vs Agent Harness”): bramka, która nigdy nie zgłosiła błędu, niczego nie dowodzi. Jego
`negative_control.py` psuje jedną rzecz, uruchamia tylko bramkę, która powinna zareagować, i przywraca bajty pliku;
porażka to „bramka została zielona” albo „zepsucie nic nie zmieniło”.

### Stan (sprawdzony w kodzie 2026-12-11)
`tdd_guard` wymaga czerwonego testu przed kodem — to kontrola dla pojedynczego testu. `quality_gate.py --status`
(pokazywane w `tf doctor`) mówi tylko, czy bramka jest włączona i czemu nie działa; nie sprawdza, czy potrafi być
czerwona. Polecenie testów, które uruchamia 0 testów (zła ścieżka, zły filtr), przechodzi na zielono.

### Propozycja
1. `quality_gate.py --self-test`: dokłada na chwilę w katalogu testów plik z testem, który musi nie przejść (szablon
   per stos z `detect_stack`), uruchamia `command` i wymaga czerwonego wyniku; plik usuwa w `finally`. Wynik
   zielony = „bramka nie widzi testów”. Bez znanego stosu: wynik „nie rozstrzygnięte”, nie „działa”.
2. Wynik „0 testów uruchomionych” (rozpoznany z wyjścia popularnych runnerów) nie liczy się jako zielony; ostrzeżenie
   z jasnym komunikatem (zob. plan wykonania).
3. `tf doctor` pokazuje datę ostatniego udanego `--self-test`; przy `tf init` i po zmianie `command` w
   `.claude/quality-gate.json` — przypomnienie.

### Plan wykonania (2026-12-11, przed kodem)
Pliki: `core/hooks/quality_gate.py`, `core/tests/test_quality_gate.py`, `core/guide/GUIDE.md` (jedno zdanie o
`--self-test`). Kolejność: testy (czerwone) → kod → dokumentacja.
- **Sonda zamiast szablonu per stos.** Skrypt szuka śledzonego w git pliku testu w znanej postaci (`test_*.py`,
  `*_test.py`, `*.test.*` / `*.spec.*` dla JS/TS, `*_test.go`, `*_spec.rb`), bierze najczęstszą postać i kładzie obok
  pliku tej postaci sondę o tej samej konwencji nazwy. Treść sondy przerywa sam import pliku (Python: `raise`,
  JS/TS: `throw`, Go: `panic` w `init()` z pakietem z pliku obok, Ruby: `raise`), więc działa w każdym runnerze danego
  języka. Komunikat zawiera znacznik `TF_GATE_PROBE`.
- **Werdykt:** czerwony wynik ze znacznikiem albo nazwą sondy w wyjściu = `ok`; zielony = `failed` („bramka nie widzi
  nowego testu”; przy 0 testach — „polecenie nie uruchamia testów”); czerwony bez znacznika = `inconclusive` (czerwone
  z innego powodu); brak pliku testu w znanej postaci = `inconclusive`. Nie trzeba przebiegu bez sondy: znacznik w
  wyjściu dowodzi, że sonda została uruchomiona. Gdy jest `related`, sprawdzany jest też on z sondą jako zmienionym
  plikiem. Sonda zawsze usunięta (`finally`); stan bramki (zielony odcisk) nietknięty; wynik w
  `.tf/logs/quality-gate-selftest.json` (data, werdykt, powód, polecenie). Kod wyjścia 0 / 1 / 2.
- **0 testów — zmiana kontraktu wobec pkt 2 propozycji:** zielony pełny `command`, którego wyjście mówi o 0 testach
  (`Ran 0 tests`, `0 passing`, `# tests 0`, `No tests found`, `No test files found`, `no tests ran`, w Go same
  `[no test files]`), bez żadnej liczby testów > 0, nie zapisuje się jako zielony i daje **ostrzeżenie** (raz na stan
  kodu), nie blokadę: blokada zatrzymywałaby każdą turę w projekcie, który jeszcze nie ma testów. `related` z 0 testów
  jest normalny (zmieniony plik bez testów) i ostrzeżenia nie daje. W `--self-test` 0 testów to `failed`.
- **Status:** `--status` dopisuje stan samosprawdzenia: nigdy / ok z datą / niepowodzenie z datą i powodem; wynik dla
  innego polecenia niż obecne liczy się jak „nigdy”. Niepowodzenie to osobny stan (`self-test-failed`), więc start
  sesji je pokazuje; „nigdy” tylko w `tf doctor`.

### Testy
Atrapa projektu z poleceniem, które nie widzi testów → `--self-test` zgłasza błąd; z poprawnym → przechodzi; plik
tymczasowy zawsze usunięty (także przy przerwaniu); „0 testów” z wyjść pytest/jest/vitest/go test na atrapach.

## 14. Testy zastępujące atrapą to, co testują, i specjalne przypadki dla danych z testu

**Zrobione 2026-12-11:** dwa punkty listy `scope-reviewer`, `test_fit.py` jako wskazówka w `finish-slice` (dowód i sekcja w opisie PR), notatka w `verify-scope.md` (plan wykonania pod punktem 15).

### Problem
U. Barbini: agent sięga po mocki, bo to najkrótsza droga do zielonego testu — test jest zielony i z niczym niepołączony.
Wasowski i Mysore: druga sztuczka to kod produkcyjny ze specjalnym przypadkiem dla danych z testu (reward hacking).

### Stan
Zasada „integracja z prawdziwymi zależnościami, nie mockami” jest w `qa-test-design` (pack-it), ale tf-task jej nie
stosuje. Zamrożenie testów (`tf task freeze`) chroni test przed zmianą, nie przed dopasowaniem kodu do danych testu.

### Propozycja
`scope-reviewer` dostaje dwa punkty listy kontrolnej: (a) nowy lub zmieniony test podmienia atrapą sam testowany moduł
albo wszystko poza nim — uwaga z prośbą o test na prawdziwym kodzie; (b) w diffie kodu produkcyjnego warunek na
literał występujący w danych testu (wartość, nazwa pliku, ID) — uwaga „specjalny przypadek dla testu?”. Tańsza część
(b) może być heurystyką w skrypcie (literały z testów ∩ porównania w diffie), wynik jako wskazówka dla recenzenta.

### Testy
Ewaluacja skilla/agenta: scenariusz z testem mockującym testowany moduł → uwaga; z mockiem zewnętrznego API → bez
uwagi; heurystyka (b) na atrapach diffów.

## 15. Test właściwości przy dużym zasięgu błędu

**Zrobione 2026-12-11:** `risk_triage.py --rigor`, wskazówka w `stage plan` (plan wykonania niżej). Ewaluacja na modelu czeka na zgodę.

J. Wasowski („Specs as Executable Contracts”): test właściwości sprawdza regułę na tysiącach losowych danych; w
cytowanym badaniu (korelacyjnym) łapał ok. 50× więcej mutacji niż zwykły test. W tf nie ma tego nigdzie (grep
`property-based|hypothesis` 2026-12-11). Propozycja: gdy `risk_triage` daje ryzyko wysokie, a obszar to uwierzytelnianie,
płatności, integralność danych albo granica usługi, plan kawałka proponuje jeden test właściwości dla niezmiennika
(biblioteka ze stosu: Hypothesis, fast-check, jqwik…); bez dostępnej biblioteki — zwykły test z kilkoma przypadkami
brzegowymi i notatka. Rygor dobierany do zasięgu błędu, nie wszędzie (Wasowski: rygor wszędzie powtarza pułapkę MDD).
Testy: ewaluacja skilla (wysokie ryzyko → propozycja w planie; niskie → brak).

### Plan wykonania punktów 14 i 15 (2026-12-11, przed kodem)
Pliki: `core/factory/config.yaml` (prompt `scope-reviewer`: dwa punkty listy), nowy `core/factory/test_fit.py`
(heurystyka 14b), `core/factory/risk_triage.py` (tryb `--rigor` dla plików planu), `core/skills/tf/scripts/run_state.py`
(`finish-slice` — wskazówka 14b, dowód i sekcja w opisie PR; `plan` — wskazówka 15), referencja tf-task
(`verify-scope.md`), scenariusze `tf-task.json`, testy `test_test_fit.py`, `test_risk_triage.py`, `test_loop_composite.py`.
Kolejność: testy (czerwone) → skrypty → `run_state.py` → prompt i referencje → bramka skilli. `SKILL.md` nie rośnie.
- **14a (prompt):** `scope-reviewer` — test, który podmienia atrapą sam testowany moduł (albo wszystko poza nim), to
  `[important]` z prośbą o test na prawdziwym kodzie; atrapa granicy zewnętrznej (sieć, zegar, losowość, płatny API)
  jest w porządku. Kod produkcyjny z warunkiem na wartość z danych testu, której nie ma w kryteriach → `[important]`
  „specjalny przypadek dla testu?”.
- **14b (skrypt) — zmiana kontraktu:** recenzja zakresu idzie przed `finish-slice`, więc heurystyka nie trafia do
  recenzenta, tylko działa w `finish-slice` jako ostrzeżenie bez blokady: literały z plików testów kawałka (napisy ≥ 3
  znaki, liczby ≥ 3 cyfry) ∩ dodane linie kodu produkcyjnego z porównaniem albo rozgałęzieniem, minus wartości obecne w
  `spec.md`/`plan.md` (legalne stałe z kryteriów). Wynik: wiersze `plik:linia`, dowód `evidence/S<n>-test-fit.json`
  i sekcja „Possible special cases for test data” w opisie PR — człowiek widzi to przy review.
- **15 (plan):** `risk_triage.py --rigor <pliki>` — pliki kawałków planu w obszarach `auth`, `payments`, `schema`
  (reguły wysokiego ryzyka) i nowym `boundary` (kontrakty usługi: `.proto`, `openapi*`, katalogi `contracts/`,
  `schemas/`); oraz biblioteka testów właściwości wykryta w manifestach (Hypothesis, fast-check, jqwik, proptest,
  rapid, gopter). `run_state.py plan` wypisuje dla takich kawałków: jeden test właściwości dla niezmiennika (z
  biblioteką ze stosu); bez biblioteki — test z przypadkami brzegowymi i notatka (nowa zależność to decyzja człowieka).
  Kawałki o niższym ryzyku: nic.
- **Ewaluacja:** scenariusze w `tf-task.json` (mock testowanego modułu → uwaga; mock zewnętrznego API → bez; plan
  w płatnościach → test właściwości; plan w dokumentacji → bez). Przebieg na modelu tylko za zgodą (płatny).

## 16. Ponowne zmiany świeżego kodu

**Zrobione 2026-12-11:** `metrics.py` (plan wykonania punktów 9, 11 i 16 pod punktem 16).

`metrics.py` liczy zmianę przyjętą jako „scalona i bez revertu w 7 dni”. Wasowski radzi bramki na powielanie i
ponowne zmiany (churn), SlopCodeBench (u Kokane) pokazuje, że kod agentów rośnie i komplikuje się z kolejnymi
wymaganiami. Propozycja: `metrics.py` liczy odsetek linii z zadania zmienionych ponownie w ciągu 14 dni od merge
(z `git log`/blame, bez sieci), per zadanie i medianę; wysoki wynik to sygnał do AN9 (przegląd przebiegów). Testy na
atrapie repo z historią.

### Plan wykonania punktów 9, 11 i 16 (2026-12-11, przed kodem)
Pliki: `core/factory/metrics.py` (trzy funkcje liczące, wiersze raportu, pola w `metrics.json`),
`core/tests/test_metrics.py` (M-9…M-11, atrapy `run.json`, `task.json`, `usage.jsonl` i repo z historią),
docstring `metrics.py`. Kolejność: testy (czerwone) → kod → dokumentacja. Każda wartość liczona osobno dla okna
bieżącego i bazowego, jak dotychczasowe; bez danych `—`, nie zero.
- **Pkt 9 — przegląd planu.** Źródła: `.tf/runs/<KEY>/run.json` (`waits` z `needs: plan` = Checkpoint, `revisions`)
  i `docs/project/changes/<KEY>/task.json` (zgoda: `artifacts["plan.md"].verified[-1].at`). Liczą się plany
  zatwierdzone przez człowieka w oknie (czas zgody); przebiegi Auto nie mają zgody, więc nie wchodzą. Wynik: liczba
  planów, odsetek bez rewizji, mediana godzin od pierwszego Checkpoint do zgody (z rewizjami włącznie — cały
  przegląd). Uwaga w raporcie „przegląd może być pieczątką”, gdy planów ≥ 5, bez rewizji ≥ 90% i mediana < 5 min;
  same liczby niczego nie blokują.
- **Pkt 11 — koszt według faz. Zmiana kontraktu wobec propozycji:** `usage.jsonl` ma jeden wpis na zakończenie
  subagenta (`SubagentStop`, czas zakończenia) i jeden na całą sesję (`SessionEnd`, czas końca sesji). Na fazy da się
  więc rozdzielić tylko koszt subagentów; koszt głównego wątku idzie do osobnej pozycji „główny wątek (bez podziału
  na fazy)”, zamiast udawać dokładność. Fazy przebiegu z `run.json`: specyfikacja i plan = od `started_at` do zgody
  na plan (bez zgody — do pierwszego kawałka), budowanie = do ostatniego `commit` kawałka w `timeline`, zamknięcie =
  do `finished_at`/ostatniego wpisu `timeline`. Wpis subagenta trafia do fazy przebiegu, w której przedziale leży
  jego czas; poza przebiegami → „poza zadaniami”. Koszt rewizji = koszt subagentów między pierwszym Checkpoint a
  zgodą w przebiegach z rewizją.
- **Pkt 16 — ponowne zmiany.** Zmiana = commit głównej linii (jak dziś, bez wydań i revertów), starsza niż 14 dni
  (młodsza jest „w toku” i nie wchodzi). Linie dodane: `git diff --numstat -M` względem pierwszego rodzica (pliki
  binarne pominięte, przemianowania po nowej ścieżce). Linie, które przetrwały: `git blame --porcelain` w ostatnim
  commicie głównej linii najpóźniej 14 dni po zmianie, przypisane do tej zmiany; plik usunięty = wszystkie zmienione.
  **Zmiana w trakcie (wydajność):** blame per plik trwał > 2 min na 791 commitach repo tf; zamiast niego dwa
  `git diff -U0` na zmianę: linie dodane przez zmianę ∩ linie usunięte lub zastąpione przez diff od niej do
  ostatniego commitu w ciągu 14 dni po niej (ograniczony do jej plików; plik pozornie usunięty sprawdzany pod kątem przemianowania).
  Pomiar na repo tf (8 tygodni, 455 zmian): 32 s.
  Wynik: odsetek dla okna (suma zmienionych / suma dodanych), mediana per zmiana i 5 zmian z najwyższym odsetkiem
  w raporcie (temat commita). Bez sieci.

## Kolejność
Punkt 2 najpierw (mały, bez kosztu modelu, mechaniczny). Punkt 1 przy najbliższej zmianie modelu domyślnego;
wyzwalacz i raport można zrobić wcześniej, sam przebieg czeka na zgodę. Punkt 3 przed punktem 1: przegląd skilli
opiera się na sędzim, więc najpierw trzeba wiedzieć, ile złych odpowiedzi łapie. Punkty 5 i 6 tanie, bez
kosztu modelu — razem z punktem 2. Punkt 4 czeka na pomiar flow-evals; punkt 7 skreślony (już jest).
Punkt 9 (tylko pomiar) tani — razem z punktem 2. Punkt 8 jako pilotaż po punktach 2 i 9.
Punkt 11 (bez kosztu modelu) razem z 9 — oba to liczenie w `metrics.py`. Krok 7 w punkcie 1 w tym samym płatnym
przebiegu. Punkt 10 po punkcie 2; uzupełnienie punktu 6 razem z 3.4.
Punkt 13 najwcześniej z nowych (mały, bez kosztu modelu, chroni wszystko inne). Punkt 16 razem z 9 i 11 (liczenie
w `metrics.py`). Punkty 14 i 15 przy najbliższej zmianie `scope-reviewer` i planu w tf-task (ewaluacja skilla).
Krok 4 punktu 4 razem z pomiarem z punktu 4.
