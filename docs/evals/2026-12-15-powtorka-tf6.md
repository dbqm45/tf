# Szósta powtórka strony tf po poprawkach #579–#580 (2026-12-15)

Zgoda właściciela 2026-12-15 („uruchom szóstą powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej
szybkości i niższych kosztach fabryka daje lepszą jakość niż Maister. Poprzedni pomiar:
`docs/evals/2026-12-15-powtorka-tf5.md`. Koszt: **10,16 USD przy twardym limicie 12 USD**. Dane:
`docs/evals/2026-12-15-powtorka-tf6/` (`wyniki.json`, `oceny-surowe.json`, `klucz.json`).

## Warunki
- Fabryka z `main` 25.45.0 (342d66f2). Względem piątej powtórki zawiera:
  - identyfikator kryterium w komentarzu nad testem, nie w nazwie testu (#579);
  - test interfejsu uruchamia kod przez `node:vm` zamiast regexu po źródle i nie trafia do `parked.md` (#580).
- Model sonnet, `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister: te same diffy z benchmarku co w poprzednich powtórkach.
- Ślepa ocena: trzech oceniających (Sonnet) na zgłoszenie, to samo polecenie, nowa losowa kolejność.

## Wyniki

| Zgłoszenie | Ukryty test tf | Maister: ocena | tf: średnia (r0 / r1 / r2) | Piąta powtórka: tf / Maister | Czas tf | Koszt tf |
|---|---|---|---|---|---|---|
| `LOOP-005` | 3/3 | **8,8** | 8,4 (9,0 / 7,3 / 8,8) | 8,3 / 9,2 | 57–74 s | 0,35–0,42 USD |
| `LOOP-004` | 3/3 | 7,0 | **8,3** (8,2 / 7,8 / 9,0) | 8,1 / 7,7 | 105–167 s | 0,51–0,78 USD |
| `LOOP-011` | 3/3 | 7,0 | **7,9** (8,2 / 7,7 / 8,0) | 8,5 / 6,5 | 326–513 s | 1,87–3,05 USD |

- Wszystkie 12 rozwiązań (9 tf, 3 Maistra) dostały „gotowe do scalenia” od wszystkich oceniających.
- W `LOOP-011` każdy przebieg tf wypadł lepiej od Maistra. W `LOOP-004` dwa przebiegi tf były na pierwszym miejscu.

## Wnioski
- **Oba poprawione błędy zniknęły z ocen:**
  - żaden oceniający nie wytknął identyfikatora kryterium w nazwie testu;
  - każdy test interfejsu tf uruchamia `app.js` przez `node:vm` ze stubem DOM i podglądem `fetch`.
  - Zarzut „test grepuje źródło” dotyczył teraz tylko Maistra (`LOOP-011`) i jednego testu w `LOOP-004`, też Maistra.
- **Identyfikator w nazwie wciąż się zdarza:** w `LOOP-011` każdy przebieg ma jeden test z „(AC-2)” w nazwie, choć
  podpowiedź `ac_name_hints` pokazała się dwa razy w każdym przebiegu. Oceniający tego nie karali, więc to sprawa
  drugorzędna.
- **`LOOP-005` r1 (7,3) to jedyny wyraźnie słaby przebieg.** Testy sprawdzają tylko odpowiedź API, nie warstwę zapisu, w której
  jest poprawka. Odrzucenie jest sprawdzone jedną wartością („urgent”), bez pustej i bez wartości innego typu.
  Przez ten przebieg tf wciąż przegrywa `LOOP-005`.
- **Drobne zarzuty wobec tf:**
  - funkcje CSV w kodzie obsługi żądania (`LOOP-004` r0, r1);
  - powtórzona lista priorytetów;
  - komentarz `AC-5` przy kryterium ze specyfikacji, którego nie ma w zgłoszeniu (`LOOP-011` r0);
  - formularz korekty w jednym długim wierszu (`LOOP-011` r1).
- **Czas i koszt:**
  - `LOOP-011` trwał 326–513 s wobec 370–405 s w piątej powtórce, a kosztował 1,87–3,05 USD wobec 2,00–2,28 USD;
  - przebieg r1 był najdłuższy.
- **Werdykt:**
  - średnia tf ze wszystkich zgłoszeń wynosi 8,2, Maistra 7,6 (w piątej powtórce 8,3 wobec 7,8);
  - tf wygrywa `LOOP-004` i `LOOP-011`, przegrywa `LOOP-005` o 0,4;
  - przy trzech przebiegach na zgłoszenie różnica poniżej ~1 punktu w jednym zgłoszeniu nie jest pewna.

  Następne kroki: `docs/todo.md`.
