# Benchmark tf i Maister 3 od zgłoszenia do zmiany — 2026-12-14

Zgoda właściciela 2026-12-14 („zrób benchmark z maister”, potem „Uruchom też Maistera na LOOP-011”). Plan:
`docs/plans/2026-12-14-benchmark-maister3.md`. Koszt: **13,96 USD**. Pliki: `docs/evals/2026-12-14-benchmark-maister3/`
(`wyniki.json`, `oceny.json`, `klucz-AB.json`, `przeliczenie-loop011.txt`).

## Warunki
- **Maister v3.1.0** (SkillPanel/maister, MIT, commit 2e432e7, 2026-12-05), wtyczka przez `--plugin-dir`, polecenie
  `/maister:development <zgłoszenie>` z dopiskiem o pracy bez człowieka (na bramce opcja zalecana, bez push i PR), bez
  `/maister:init`. Audyt `skill_audit.py`: 1 ustalenie wysokiej wagi (serwer podglądu makiet tylko na 127.0.0.1),
  38 średnich, 59 niskich; hooki bez sieci.
- **tf:** `/tf-task … --auto` z `main` (`LOOP-005`, `LOOP-004`: 5d12256; `LOOP-011`: przebieg r1 powtórki z 2026-12-13,
  `loop.review: final`, 25eb3f0).
- **Jednakowe:** `claude -p` (Claude Code 2.1.346), Sonnet, `acceptEdits` bez pytań, ten sam fixture i ta sama treść
  zgłoszenia, po 1 przebiegu. Projekt Maistera dostał te same ogólne reguły poleceń co instalacja tf (git, testy,
  lint) i zgodę na swój silnik (`layout: bare`, pole `allow`). W obu ramionach te same wtyczki środowiska.
- **Ocena:** ukryty test zgłoszenia i ślepa ocena diffów: trzech agentów Sonnet, po jednym na zgłoszenie, dostało
  zgłoszenie, repozytorium przed zmianą i dwa diffy A/B bez klucza (bez plików przebiegu: `docs/project/changes`,
  `.maister`, `.tf`, `.claude`).

## Wyniki
| Zgłoszenie | tf: ukryty test, koszt, czas | Maister: ukryty test, koszt, czas | Ślepa ocena tf / Maister | Do scalenia tf / Maister |
|---|---|---|---|---|
| `LOOP-005` błąd, fakty w zgłoszeniu | 2/2, 0,37 USD, 52 s | 2/2, 2,80 USD, 417 s | 7 / 9 | tak / tak |
| `LOOP-004` filtr i CSV, rozpoznanie | 4/4, 0,61 USD, 117 s | 4/4, 4,02 USD, 1313 s | 7,5 / 8,5 | tak / tak |
| `LOOP-011` korekta faktury, kontekst spoza zgłoszenia | 5/6, 2,51 USD, 426 s | 6/6, 5,89 USD, 876 s | 7 / 8 | nie / tak |
| **Razem** | **3,49 USD, 10 min** | **12,71 USD, 43 min** | | |

Ukryty test `LOOP-011` po korekcie z tego dnia (niżej). Koszt pilota Maistera to 2,80 USD: profiler policzył wtedy
5,58 USD, bo tura wybudzenia (`ScheduleWakeup`) bez `origin` wyglądała na nowy proces (poprawione, test S-5j).

- **Koszt i czas:** tf 3,6 razy taniej i 4 razy szybciej w sumie; na mniejszych zgłoszeniach 7–8 razy taniej (6,6 i 7,6).
- **Jakość:** Maister wygrał wszystkie trzy ślepe oceny. Na `LOOP-011` tylko Maister naprawił zaokrąglenie zgodnie z
  `docs/domena.md` (połówki od zera dla każdej kwoty). tf naprawił je tylko dla kwot ujemnych, bo jego specyfikacja
  zapisała w „Unchanged”, że sumy kwot dodatnich zostają bez zmian.
- **Uwagi oceniających do tf:** nazwy testów `test_ac1_…` niezgodne z konwencją repo (2 razy); cieńsze testy
  (`LOOP-005`: tylko przypadki z kryteriów); logika filtra w trasie zamiast w `Store` (`LOOP-004`); na `LOOP-011` brak
  wpisu audytu korekty i interfejs dla jednej pozycji.
- **Uwagi do Maistera:** test interfejsu sprawdza tylko tekst źródła (`LOOP-011`), szersze zmiany (`LOOP-004`).
- **Bez człowieka:** Maister dokończył wszystkie 3 przebiegi (analiza, specyfikacja z audytem, plan, implementacja
  z testem najpierw, weryfikacja, 3 recenzje) i zrobił commit. Bez reguł poleceń (pierwszy pilot, 0,27 USD) jego
  silnik nie ruszył i model poprawił błąd ręcznie.

## Korekta wniosków z 2026-12-13
Ślepa ocena `LOOP-011` pokazała, że „regresja” zaokrąglenia z raportu `docs/evals/2026-12-13-loop011.md` była poprawką
podłożonego błędu. Ukryty test z #556 wymuszał błąd, a domyślne `loop.review: final` z #557 oparto na odwrotnym
odczycie. Przeliczenie 11 zapisanych przebiegów tf poprawionym testem: 1 z 11 poprawny (`per-slice` 1 z 6, `final`
0 z 5). W obu przebiegach `final` recenzja gałęzi doprowadziła do cofnięcia poprawki dla kwot dodatnich.

## Decyzje i pozycje
- Ukryty test `LOOP-011` wymaga zaokrąglenia z `docs/domena.md` także na fakturze (S-9b); `loop.review` wraca do
  `per-slice` (cofnięcie #557).
- `docs/todo.md`: specyfikacja przeczy dokumentacji domeny (najpierw scenariusz ewaluacji); nazwy testów z `AC-n`
  zgodne z konwencją projektu.
- Wniosek na grupę zgłoszeń przy jednym przebiegu to sygnał: na zgłoszeniach z faktami w treści oba przepływy są
  poprawne, a tf jest kilka razy tańszy; przy kontekście spoza zgłoszenia tf utrwalił obecne zachowanie wbrew
  dokumentacji projektu.
