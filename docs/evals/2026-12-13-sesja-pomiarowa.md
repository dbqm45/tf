# Sesja pomiarowa z limitem 30 USD (2026-12-13)

Zgoda właściciela: 2026-12-13, limit 30 USD. Plan i reguły decyzji są w `docs/plans/2026-12-13-sesja-pomiarowa.md`.
Koszt całej sesji: **19,28 USD** (D 1,64 · C 4,96 · A 10,25 · B 2,43 · próba połączenia 0,004).
Pliki: `docs/evals/2026-12-13-sesja-pomiarowa/` (`D-qrm-task-check.jsonl`, `C-h2.jsonl`, `A-recenzja.json`,
`B-kontekst.json`; ścieżki lokalne zastąpione przez `<out>`, `<repo>`, `<tmp>`). Narzędzia:
`core/tests/run_skill_evals.py` (D, C) i `tools/stress.py` (A, B), Claude Code 2.1.346, izolowane ustawienia.

## D. `qrm-task-check` (mode-quorum), Haiku, 6 scenariuszy × 2 ramiona × 2 powtórzenia
| Ramię | Zaliczone w całości | Uruchomienie | Średnia kryteriów | Koszt |
|---|---|---|---|---|
| ze skillem | 5/8 (62%) | 7/8 | 90% | 0,64 USD (scenariusze trigger) |
| bez skilli | 0/8 | — | 50% | 0,57 USD |

- Wkład skilla: +62 pp. Bez skilla model nie wie, że ma wywołać narzędzia serwera quorum.
- Usterki ze skillem:
  - `edge-brak-serwera` raz się nie uruchomił;
  - w `klucz-z-blokujacym-ustaleniem` dwa razy brakło `list_decisions`, raz z wyborem opcji za człowieka;
  - w `zlecenie-tekstem-z-luka` raz brakło `check_task`;
  - skill raz uruchomił się na pytanie sąsiada (`zapis-decyzji-pdi`), obok `core-project-record` i `tf-task`.
- **Decyzja:** tryb zostaje. Reguła z planu („uruchamia się w co najmniej 5 z 6 scenariuszy”) jest spełniona. Do
  poprawy, bez kosztu:
  - granica z decyzjami pdi w opisie;
  - pobranie listy decyzji przed odpowiedzią przy kluczu z blokującym ustaleniem.

  Potem mała powtórka, około 0,50 USD.
- **Po poprawkach (#545):** powtórka na Haiku, 6 scenariuszy × 1 przebieg, tylko ze skillem, w złożeniu z `mode-pdi`:
  6/6, 0,55 USD (`2026-12-13-sesja-pomiarowa/D2-qrm-task-check-po-poprawkach.jsonl`). 3 z 5 wcześniejszych usterek
  były fałszywymi alarmami warunków scenariusza (przeczenie, wywołanie skryptu bez nazwy narzędzia).

## C. Wynik czy koszt na pytaniach `h2-*`, Sonnet, 20 pytań (10 skilli) × 2 ramiona × 2 powtórzenia
| Ramię | Zaliczone w całości | Uruchomienie | Średnia kryteriów | Koszt | Koszt na rozwiązane |
|---|---|---|---|---|---|
| ze skillami | 37/40 (92%) | 25/40 | 96% | 3,53 USD | 0,095 USD |
| bez skilli | 38/40 (95%) | — | 98% | 1,43 USD | 0,038 USD |

- Pasmo szumu ramienia ze skillami: 15%. Różnica między ramionami (−3 pp) mieści się w szumie.
- Koszt ze skillami jest 2,5 razy wyższy.
- Wkład skilla przy uruchomieniu: +0% dla ośmiu skilli i −25% dla `core-delivery-lifecycle` (3 z 4 wobec 4 z 4).
- `core-grounding` nie uruchomił się ani razu (0 z 4).
- Na świeżych pytaniach Sonnet radzi sobie bez skilli. Wcześniejsza przewaga, +20 pp na starym zbiorze holdout,
  była mierzona na Haiku (`2026-11-02-luka-po-opisach-podsumowanie.md`), więc wyniki nie są wprost porównywalne.
- **Decyzja:** niczego jeszcze nie wyłączamy. Dwa powtórzenia to sygnał, nie dowód, a pytania sprawdzają ogólną
  wiedzę, w której model jest mocny. Wynik trafia do przeglądu skilli na nowym modelu, czyli do pozycji „Oceny
  sędziego”: skille bez przewagi na Sonnecie są kandydatami do skrócenia do reguł specyficznych dla fabryki.
  `skills_off` dotyczy wyłączania automatycznego ładowania, a nie wartości treści, więc jego warunek powrotu nie
  jest spełniony.

## A. Recenzja zakresu po każdym kawałku czy jedna na końcu (`loop.review`), Sonnet
- Scenariusze LOOP-002, LOOP-003, LOOP-005 i LOOP-008, każdy w parze z wariantem `--set loop.review=final`, po
  2 powtórzenia.
- Limit kampanii 12 USD zatrzymał drugą parę LOOP-008. Wykonało się 14 przebiegów: 7 par.

| Wariant | Przebiegi | PASS | Koszt | Czas | Tury | Wywołania `scope-reviewer` |
|---|---|---|---|---|---|---|
| `per-slice` | 7 | 7 | 4,88 USD | 442 s | 192 | 9 |
| `final` | 7 | 6 | 5,37 USD | 428 s | 194 | 8 |

- Jedyny FAIL to LOOP-002 `~review` w pierwszym powtórzeniu: koszt 1,28 USD przy progu 1,20. Agent wywołał tam
  recenzenta dwa razy. Bez tego przebiegu koszty obu wariantów są prawie równe.
- 10 z 14 przebiegów miało jeden kawałek. Przy jednym kawałku oba warianty robią jedną recenzję, więc zmienna
  różnicowała tylko przebiegi z dwoma kawałkami.
- **Recenzent nie zgłosił ważnego ustalenia w żadnym przebiegu** (żadnego `scope fail` ani `review-final … fail`).
  Zadania nie mają podłożonych błędów, więc pomiar nie mówi, czy recenzja po każdym kawałku łapie coś, czego
  recenzja na końcu by nie złapała.
- Przed pomiarem wyszła luka: `plan` nie mówił pętli o trybie recenzji, więc wariant mierzyłby to samo co
  `per-slice`. Poprawka (#543) była w kodzie, z którego szły wszystkie przebiegi. W każdym przebiegu wariantu agent
  zakończył kawałki przez `--review final` i zapisał `review-final`.
- **Decyzja:** domyślnie zostaje `per-slice`. Na zadaniach S i M wariant `final` nie daje zysku kosztu ani czasu.
  Ponowny pomiar ma sens tylko na zadaniach z co najmniej 3 kawałkami albo z podłożonym błędem w kawałku.

## B. Próg ostrzeżenia o kontekście 100k czy 300k (`CLAUDE_CONTEXT_WARN_K`), Sonnet
| Scenariusz | Wariant | Wynik | Koszt | Czas | Tury | Najwięcej kontekstu |
|---|---|---|---|---|---|---|
| LOOP-004 (L) | 100k (domyślny) | PASS, dostarczone | 0,52 USD | 98 s | 36 | 74 tys. tokenów |
| LOOP-004 (L) | 300k | PASS, STOP z propozycją podziału | 0,22 USD | 25 s | 11 | 55 tys. |
| LOOP-010 (M) | 100k | PASS | 0,87 USD | 86 s | 39 | 58 tys. |
| LOOP-010 (M) | 300k | PASS | 0,82 USD | 82 s | 39 | 57 tys. |

- Żaden przebieg nie doszedł do 100 tys. tokenów, więc ostrzeżenie nie zadziałało w żadnym wariancie.
- Różnica w LOOP-004 to decyzja modelu (STOP z podziałem zadania), a nie skutek progu.
- **Decyzja:** próg zostaje na 100k. Ten pomiar nie rozstrzyga progu, bo zadania z biblioteki `tf stress` są za
  krótkie. Potrzebny jest scenariusz, który przekracza 100k, na przykład dłuższe zadanie z prawdziwego repozytorium,
  co łączy się z pozycją „`tf stress` ze scenariuszem z prawdziwego zadania”.

## Wnioski dla listy zadań
- Sesja pomiarowa jest zamknięta. Benchmark z Maister 3.0 zostaje jako osobna pozycja na zgodę.
- Wraca pozycja „`tf stress` ze scenariuszem z prawdziwego zadania”. Jej warunek („po sesji pomiarowej”) jest
  spełniony, a bloki A i B pokazały, że obecne scenariusze są za małe dla obu decyzji z punktu 4.
- Nowa pozycja bez kosztu: poprawki opisu i treści `qrm-task-check` (D).
- Wynik C dopisany do pozycji „Oceny sędziego” (przegląd skilli na nowym modelu).
