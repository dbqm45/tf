# Druga powtórka strony tf po poprawkach #561–#563 (2026-12-14)

Zgoda właściciela 2026-12-14 („uruchom płatną powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej szybkości
i niższych kosztach fabryka daje lepszą jakość niż Maister. Poprzednie pomiary: `docs/evals/2026-12-14-benchmark-maister3.md`,
`docs/evals/2026-12-14-powtorka-tf.md`. Koszt: **9,61 USD**. Dane: `docs/evals/2026-12-14-powtorka-tf2/`
(`wyniki.json`, `oceny-surowe.json` — oceny każdego oceniającego po literach, `klucz.json` — litera → przepływ).

## Warunki
- Fabryka z `main` po #563 (487f538): przykłady z dokumentacji domeny w specyfikacji (#561), STORY-001 bez
  człowieka jako kawałki w jednym PR (#562), głębokość testu kryterium (#563). Sonnet,
  `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister nie był uruchamiany ponownie: jego diffy z benchmarku (jeden przebieg na zgłoszenie).
- **Ślepa ocena z trzema oceniającymi na zgłoszenie** (Sonnet, bez klucza, niezależnie): zgłoszenie, repozytorium
  przed zmianą z dokumentacją i cztery diffy (3 tf, 1 Maister) w losowej kolejności. Wynik to średnia trzech ocen.

## Wyniki

| Zgłoszenie | Ukryty test tf | Maister: ocena | tf: średnia (r0 / r1 / r2) | Koszt tf / Maister |
|---|---|---|---|---|
| `LOOP-005` | 3/3 (2/2) | **9,0** | 7,7 (8,0 / 7,7 / 7,3) | 0,37–0,39 / 2,80 USD |
| `LOOP-004` | 3/3 (4/4), wcześniej 0/3 | **8,6** | 7,8 (7,2 / 8,0 / 8,2) | 0,55–0,63 / 4,02 USD |
| `LOOP-011` | 3/3 (6/6), wcześniej 1/3 | 7,8 | 7,5 (7,8 / 6,5 / **8,3**) | 2,03–2,63 / 5,89 USD |

Rozrzut trzech ocen jednego diffu: do 1,5 punktu (wcześniej ten sam diff Maistera dostał 8 i 6,5 od dwóch
pojedynczych oceniających). `LOOP-011` r1: 6,5 od wszystkich trzech, „nie do scalenia”.

## Wnioski
- **Poprawność:** tf 9 z 9 przebiegów przechodzi ukryte testy (Maister 3 z 3). Każda specyfikacja `LOOP-011` miała
  `## Domain examples` z `docs/domena.md:9` jako `breaks` i poprawką w AC-2; ocenę `breaks` modele wydały z
  czytania kodu, bo `node -e` jest zablokowane bez człowieka — potwierdził ją czerwony test w S1. `LOOP-004`
  podzielony na kawałki w jednym PR zamiast STOP.
- **Jakość (ślepa ocena):** tf średnio 0,3–1,3 punktu za Maistrem; na `LOOP-011` najlepszy przebieg tf (8,3) wyżej
  niż Maister (7,8). Fabryka jest na poziomie Maistera w poprawności, 2,5–7 razy tańsza, ale jeszcze nie lepsza
  w jakości kodu.
- **Co dalej różni (z uwag oceniających):**
  - `LOOP-005`: testy dalej cienkie (jedna zła wartość, bez testu magazynu). Zadanie dostało wagę `quick`, a reguły
    testów szybkiego trybu (`references/weight.md`: „jeden test, najtańsza obserwacja”) nie odsyłają do
    `references/test-depth.md`; recenzja zakresu w tym trybie idzie na Haiku.
  - `LOOP-011` r1: brak zapisu audytu (`record(db, …)`), choć każda inna zmiana stanu w repo go zapisuje.
  - Testy interfejsu sprawdzają tekst `public/app.js` wyrażeniem regularnym zamiast kliknąć przycisk.
  - `LOOP-004`: logika filtra i CSV wpisana w trasę; Maister wydzielił moduł.
