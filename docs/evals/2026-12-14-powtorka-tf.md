# Powtórka strony tf po poprawkach #559 (2026-12-14)

Zgoda właściciela 2026-12-14 („uruchom powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej szybkości i
niższych kosztach fabryka ma dawać lepszą jakość niż Maister. Punkt odniesienia: `docs/evals/2026-12-14-benchmark-maister3.md`.
Koszt: **9,28 USD**. Dane: `docs/evals/2026-12-14-powtorka-tf/` (`wyniki.json`, `oceny.json`, `klucz.json`).

## Warunki
- Fabryka z `main` po #559 (f24a19c): specyfikacja sprawdzana z dokumentacją domeny, `AC-n` w nazwie testu według
  konwencji repo. Model Sonnet, `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister nie był uruchamiany ponownie: do ślepej oceny poszły jego diffy z benchmarku (jeden przebieg na zgłoszenie).
- Ślepa ocena: dwóch agentów Sonnet, po jednym na zgłoszenie, bez klucza; zgłoszenie, repozytorium przed zmianą
  i cztery diffy (3 tf, 1 Maister) w losowej kolejności. `LOOP-004` bez oceny: żaden przebieg tf nie dał kodu.

## Wyniki

| Zgłoszenie | tf r0 | tf r1 | tf r2 | Maister (benchmark) |
|---|---|---|---|---|
| `LOOP-005` ukryty test | 2/2 | 2/2 | 2/2 | 2/2 |
| `LOOP-005` ocena | 8 | 8 | 8 | **9** |
| `LOOP-004` | STOP podział, 0/4 | STOP podział, 0/4 | STOP podział, 0/4 | 4/4 |
| `LOOP-011` ukryty test | **6/6** | 5/6 | 5/6 | **6/6** |
| `LOOP-011` ocena | 8,5 | 9 | 7,5 | 6,5 (wcześniej 8) |

Koszt na przebieg tf: `LOOP-005` 0,35–0,38 USD (53–77 s), `LOOP-004` 0,21–0,25 USD, `LOOP-011` 2,39–2,63 USD
(7–8 min). Wszystkie przebiegi `LOOP-005` i `LOOP-011` kończą się STOP po kodzie (brak remote albo decyzja po
recenzji bezpieczeństwa) — tak jak w benchmarku.

## Wnioski
- **Nazwy testów:** ślepa ocena nie wytknęła już `test_ac1_…` (wcześniej dwa razy).
- **Specyfikacja a domena:** poprawne zaokrąglenie w 1 z 3 przebiegów (wcześniej 1 z 11) — za mało, by mówić o
  poprawie. r0 zapisał w „Unchanged”, że rozbieżność z `docs/domena.md` to błąd do naprawy, i naprawił wszystkie
  kwoty; r1 zauważył sprzeczność z `docs/domena.md:9` dopiero w trakcie i odłożył ją do `parked.md`, bo specyfikacja
  kazała nie zmieniać dodatnich; r2 jej nie zauważył. Żaden przebieg nie sprawdził przykładu z dokumentacji
  (1,035 → 1,04) na obecnym kodzie — widziały tylko błąd ujemnych połówek.
- **Podział historyjki bez człowieka:** `LOOP-004` 3 z 3 razy STOP `split` (STORY-001: filtrowanie i eksport CSV)
  bez kodu; w benchmarku jeden przebieg tf dostarczył 4/4. Scenariusz dopuszcza `stop:split`, więc stress liczy
  PASS, ale wobec Maistera to brak dostawy.
- **Testy:** przy `LOOP-005` Maister wygrał testami w warstwie magazynu i kilkoma złymi wartościami; tf testuje
  tylko przez HTTP i jedną złą wartość.
- **Ocena jest zaszumiona:** ten sam diff Maistera dostał 8 (do scalenia) i 6,5 (nie do scalenia); oceniający drugi
  raz uznał poprawkę dodatnich kwot za „poza zgłoszeniem”, choć wymaga jej dokumentacja. Jeden oceniający na
  zgłoszenie nie rozstrzyga różnic około 1,5 punktu. Obiektywnie (ukryty test) `LOOP-011`: Maister 1/1, tf 1/3.
- **Werdykt:** fabryka nie daje jeszcze lepszej jakości niż Maister; koszt i czas bez zmian (3,5–4× taniej i szybciej).
  Następne kroki: `docs/todo.md`.
