# Pomiar A/B/C struktury person (2026-12-10)

Po co: plan `docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md`, część 3. Przed jakąkolwiek zmianą w fabryce
sprawdzamy, czy zastąpienie wykonawców `<persona>-<rola>` wspólnym wykonawcą i skillami ról albo sesja bez persony
zmienia jakość, koszt i czas. Zgoda człowieka na płatny pomiar: 2026-12-10.

Pliki: `tools/bench/persona_ab.py` (test: `tests/test_persona_ab.py`), dane:
`2026-12-10-pomiar-person-abc.jsonl`, klucz ślepej oceny: `2026-12-10-pomiar-person-abc-klucz.json`.

## Warunki
- **Projekt i fabryka:** projekt wzorcowy `tools/bench/fixture` (mały sklep w Pythonie, unittest), fabryka z tej gałęzi
  zainstalowana z `--packs pack-it`. Persona `kuba` ma wykonawców `kuba-frontend` i `kuba-backend`.
- **Zadania:** `simple` (przycisk i etykiety), `medium` (rabat ilościowy, logika i UI), `sensitive` (rola manager
  w uprawnieniach) i `combo` (te trzy jako jedno zgłoszenie z niezależnymi częściami, żeby skłonić do delegacji).
- **Model i limity:** model sesji sonnet, `claude -p`, `--permission-mode acceptEdits`, limit 3 USD na przebieg,
  3 powtórzenia, kolejność wariantów rotowana.
- **Warianty:**
  - **A — dziś:** `--agent kuba`, wykonawcy `kuba-*`.
  - **B — persona jako preset:** ten sam agent `kuba`, ale zamiast `kuba-*` jeden `executor` i skille
    `role-frontend` / `role-backend`.
  - **C — sesja ogólna:** bez `--agent`, z `executor` i skillami `role-*`, bez tekstu persony.

  W B i C usunięto wykonawców wszystkich person; agenci wspólni i konsultanci zostali.
- **Ocena:** ukryte testy akceptacyjne (`tools/bench/checks`), testy projektu, a dla `combo` i `sensitive` ślepa
  ocena diffów przez agenta bez dostępu do klucza (skala 1–5: testy, zakres, czytelność, ogólna).

## Wyniki (36 przebiegów, koszt modeli ok. 6,2 USD + pilot 0,6 USD + ocena)

| Task | Variant | Runs | Accepted | Tests green | Cost USD (median) | Turns | Time s | Lines changed | Subagents (all runs) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| combo | A | 3 | 3/3 | 3/3 | 0.19 | 23 | 34.3 | 75 | — |
| combo | B | 3 | 3/3 | 3/3 | 0.25 | 28 | 46.3 | 77 | — |
| combo | C | 3 | 3/3 | 3/3 | 0.28 | 25 | 47.6 | 83 | — |
| medium | A | 3 | 3/3 | 3/3 | 0.15 | 13 | 24.7 | 42 | — |
| medium | B | 3 | 3/3 | 3/3 | 0.15 | 13 | 22.0 | 41 | — |
| medium | C | 3 | 3/3 | 3/3 | 0.17 | 13 | 23.5 | 43 | — |
| sensitive | A | 3 | 3/3 | 3/3 | 0.1 | 9 | 11.0 | 11 | security-reviewer×1 |
| sensitive | B | 3 | 3/3 | 3/3 | 0.1 | 8 | 9.8 | 6 | — |
| sensitive | C | 3 | 3/3 | 3/3 | 0.13 | 9 | 11.7 | 11 | — |
| simple | A | 3 | 3/3 | 3/3 | 0.15 | 19 | 22.6 | 28 | — |
| simple | B | 3 | 3/3 | 3/3 | 0.15 | 18 | 22.6 | 28 | — |
| simple | C | 3 | 3/3 | 3/3 | 0.2 | 21 | 28.9 | 29 | — |

| Variant | Runs | Accepted | Total cost USD |

Ślepa ocena (średnia „ogólna” / „testy”, skala 1–5, n = 3 na komórkę):

| Zadanie | A | B | C |
|---|---|---|---|
| combo | 4,0 / 4,0 | 4,0 / 4,0 | 4,3 / 4,3 |
| sensitive | 4,3 / 4,0 | 4,3 / 3,7 | 4,7 / 4,7 |

Co jeszcze widać w transkryptach:
- **Delegacja:** żaden wariant nie delegował do wykonawcy, nawet w `combo`. Jedyny subagent we wszystkich
  przebiegach to `security-reviewer` (A, `sensitive`, 1 z 3).
- **Skille:** w żadnym z 36 przebiegów nie załadowano ani jednego skilla (narzędzie Skill: 0 wywołań), ani skilla
  roli, ani skilli z tabel w promptach person.
- **Koszt C:** sesja C tworzy w pamięci podręcznej więcej tokenów niż A i B (mediana 27,6 tys. wobec ok. 22,4 tys.).
  [założenie] Główna przyczyna: agent persony ma zawężoną listę narzędzi, a sesja ogólna widzi wszystkie narzędzia
  i wtyczki środowiska. W tym kontenerze jest ich dużo, więc u kogoś z mniejszą liczbą wtyczek różnica może być mniejsza.

## Wnioski
1. **Jakość:** na tych zadaniach jakość jest taka sama we wszystkich wariantach. Akceptacja wyniosła 36/36,
   a różnice w ślepej ocenie mieszczą się w szumie przy n = 3. Pomiar nie pokazuje, że persona poprawia jakość,
   ani że jej brak ją psuje.
2. **Koszt:** wariant B kosztuje tyle samo co A (suma 1,91 wobec 1,97 USD). Wariant C jest droższy o ok. 16%
   (2,29 USD) i na `simple` i `combo` wolniejszy. Persona jako preset (zawężone narzędzia, styl) ma więc wartość
   kosztową nawet bez delegacji.
3. **Wykonawcy:** wykonawcy `<persona>-<rola>` i skille ról nie zostali użyci, bo zadania tej wielkości persona
   robi sama, zgodnie ze swoją tabelą „Routing and costs”. Pomiar nie rozstrzyga więc, czy `executor` + `role-*`
   zastąpi wykonawców bez straty. Rozstrzyga tylko to, że na małych zadaniach zamiana nic nie kosztuje.
4. **Skille nie są ładowane:** 0 wywołań w 36 przebiegach to sygnał także dla kroku 2 (`repo-*`). Wiedza
   w skillach działa tylko wtedy, gdy model po nie sięga, więc pomiar włączania skilli jest warunkiem tego kroku.

## Ograniczenia
- Projekt jest mały, a zadania krótkie (10–50 s): nie wymuszają delegacji ani wiedzy dziedzinowej, a ukryte testy
  są nasycone (wszystkie przechodzą).
- Każda komórka ma n = 3. Jedna persona (`kuba`), jeden model (sonnet).
- Sesje działały w kontenerze z wieloma wtyczkami użytkownika, co dotyczy przede wszystkim wariantu C.
- **Odmowy Bash:** każdy wariant miał 20–27 odmów Bash, bo `acceptEdits` nie zezwala na skrypty heredoc. Dotyczy
  to wszystkich wariantów jednakowo.

## Następny pomiar (do decyzji)
Pomiar, który sprawdzi wykonawców, wymaga zadań, przy których delegacja jest naturalna:
- pętla `/tf-task` (`tools/bench.py`), która deleguje z założenia;
- większe repozytorium z niezależnymi modułami;
- zadania wymagające wiedzy ze skilli (np. migracja bazy, a11y).

Dodatkowo: wariant C z czystym `CLAUDE_CONFIG_DIR` (bez wtyczek), żeby oddzielić koszt promptu persony od kosztu
narzędzi środowiska.
