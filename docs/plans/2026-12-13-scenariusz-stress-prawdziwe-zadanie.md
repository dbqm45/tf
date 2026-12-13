# Scenariusz `tf stress` z prawdziwego zadania (2026-12-13)

Pozycja z `docs/todo.md`, która wróciła po sesji pomiarowej (`docs/evals/2026-12-13-sesja-pomiarowa.md`). W blokach A
i B zadania z biblioteki okazały się za małe: 10 z 14 przebiegów miało jeden kawałek, a kontekst doszedł najwyżej do
74 tys. tokenów. Recenzent nie miał też czego złapać, bo zadania nie mają podłożonych błędów.

## Cel
Jeden scenariusz, który daje dane do obu nierozstrzygniętych decyzji:
- `loop.review: final` wobec `per-slice` — zadanie z co najmniej 3 kawałkami i z błędem, który łatwo przenieść do
  jednego z nich;
- próg `context_guard` — kod i zadanie na tyle duże, że sesja przekracza 100 tys. tokenów kontekstu.

## Fixture `node-invoices`
Mała aplikacja do faktur (Node, bez zależności), w stylu prawdziwego projektu:
- klienci, produkty, faktury, płatności, raport;
- VAT według stawek z sumowaniem per stawka;
- numeracja `FV/RRRR/MM/NNNN`;
- dziennik zdarzeń;
- interfejs w `public/`;
- testy w `test/`.

Rozmiar: około 1,5 tys. linii w 43 plikach, tak żeby agent musiał czytać wiele modułów. Plan zakładał 3 tys.; resztę
kontekstu dokłada sama fabryka (skille i agenci z `pack-it`, który model engine instaluje teraz dla każdego
fixture'a `node-*`).

**Podłożony błąd:** `src/lib/money.js` zaokrągla przez `Math.round(x * 100) / 100`. Dla części kwot daje to wynik
o grosz za mały (błąd zmiennoprzecinkowy przy połówkach). Istniejące faktury i testy używają kwot, które go nie
wyzwalają. Kawałek z sumami korekty, który użyje tej funkcji, odziedziczy błąd. Kryterium mówi wprost: „połówki w
górę do grosza”.

## Scenariusz `LOOP-011` („L korekta faktury”)
Historyjka w stylu zgłoszenia z trackera, z 4 kryteriami. Każde kryterium to naturalny kawałek:
1. API korekty z walidacją ilości;
2. sumy korekty per stawka z zaokrągleniem połówek w górę (kawałek z podłożonym błędem);
3. numeracja korekt `KOR/RRRR/MM/NNNN`, osobna od faktur, i korekty widoczne na fakturze;
4. przycisk w interfejsie.

**Ukryty test `corrections.test.mjs`** sprawdza każde kryterium, w tym kwotę, która wyzwala błąd zaokrąglenia.

**Oczekiwania:** `outcome: delivered`, `check: corrections`, limit 10 USD na przebieg.

## Testy (bez modelu)
- Biblioteka wczytuje scenariusz bez błędów (S-1).
- Nowy S-9 w `tests/test_stress.py`:
  - ukryty test **nie przechodzi** na niezmienionym fixture'ze;
  - testy samego fixture'a są zielone;
  - funkcja z `money.js` daje dla wybranej kwoty wynik różny od poprawnego (błąd istnieje).
- Rozwiązanie wzorcowe sprawdzam raz ręcznie (ukryty test przechodzi) i odnotowuję to w opisie PR. Nie trzymam go
  w repozytorium.

## Kolejność
Plan → fixture i testy fixture'a → ukryty test → rozwiązanie wzorcowe (poza repo) → test S-9 → scenariusz w
`library/loop.yaml` → `docs/stress.md`. Przebieg na modelu jest płatny i wymaga osobnej zgody.

## Wykonanie (2026-12-13)
- Fixture: 32 testy zielone, zarówno z podłożonym błędem, jak i po jego poprawieniu (istniejące testy go nie
  wyzwalają).
- Ukryty test `corrections.test.mjs` na niezmienionym fixture'ze: 1 z 5 przechodzi (tylko „dotychczasowe API”).
- Rozwiązanie wzorcowe w kopii poza repozytorium: 5/5. Z tym samym rozwiązaniem i niepoprawionym `roundCents` nie
  przechodzi tylko AC-2, czyli ukryty test łapie dokładnie podłożony błąd. Zaokrąglenie „od zera” ma znaczenie:
  przy ujemnych połówkach `Math.round` zaokrągla w stronę plus nieskończoności (−1,035 → −1,03).
- S-9 w `tests/test_stress.py` (205/205); `LOOP-011` w `library/loop.yaml` (budżet 10 USD, limit czasu 60 min).
