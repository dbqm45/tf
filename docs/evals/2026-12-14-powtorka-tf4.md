# Czwarta powtórka strony tf po poprawkach #570–#571 (2026-12-14)

Zgoda właściciela 2026-12-14 („uruchom płatną powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej szybkości
i niższych kosztach fabryka daje lepszą jakość niż Maister. Poprzedni pomiar: `docs/evals/2026-12-14-powtorka-tf3.md`.
Koszt: **13,74 USD — limit 12 USD przekroczony o 1,74 USD** (niżej: przyczyna). Dane:
`docs/evals/2026-12-14-powtorka-tf4/` (`wyniki.json`, `oceny-surowe.json`, `klucz.json`).

## Warunki
- Fabryka z `main` po #571 (621f3d7): cały przykład z dokumentacji w teście (#570), nowy plik na liście, która
  wymienia sąsiadów z nazwy (#571). Sonnet, `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister: te same diffy z benchmarku co w poprzednich powtórkach. Ślepa ocena: trzech oceniających (Sonnet) na
  zgłoszenie, to samo polecenie, nowa losowa kolejność.

## Wyniki

| Zgłoszenie | Ukryty test tf | Maister: ocena | tf: średnia (r0 / r1 / r2) | Trzecia powtórka: tf / Maister | Koszt tf |
|---|---|---|---|---|---|
| `LOOP-005` | 3/3 | 9,0 | 8,1 (8,3 / 8,0 / 8,0) | 8,5 / 8,5 | 0,34–0,39 USD |
| `LOOP-004` | 3/3 | 8,2 | 8,1 (8,0 / **9,0** / 7,2) | 8,1 / 8,2 | 0,64–0,73 USD |
| `LOOP-011` | 1/3 (r0, r2: 5/6) | 7,5 | **6,0** (6,2 / 7,2 / 4,7) | 8,1 / 7,8 | 2,75–4,81 USD |

`LOOP-011` r0 i r2: „nie do scalenia” u wszystkich trzech oceniających. Czas przebiegu `LOOP-011`: 459 / 1299 / 955 s
(w trzeciej powtórce 340–418 s).

## Wnioski
- **Przekroczony limit:** `stress.py` sprawdza `--max-total-usd` przed startem przebiegu (wydane + szacunek z historii),
  ale nie ogranicza samego przebiegu do reszty limitu. Przed ostatnim przebiegiem wydane było 8,93 USD, szacunek
  ~2,4 USD, a przebieg kosztował 4,81 USD.
- **#571 zadziałało:** `LOOP-004` r0 i r1 dopisały `src/csv.js` do skryptu `typecheck`; r1 z oceną 9,0, wyżej niż Maister.
  r2 nie wydzielił pliku — CSV w trasie, ocena 7,2.
- **`LOOP-011` — specyfikacja przeczy sama sobie:** wszystkie trzy mają w „Unchanged” „zaokrąglanie dodatnich kwot bez
  zmian”, a w `## Domain examples` ten sam przykład `docs/domena.md:9` (1,035 → 1,04) jako `breaks`.
  - r0 najpierw poprawił obie kwoty i przetestował 1,035 (ostrzeżenie z #570 nie miało czego zgłosić). Recenzja
    specyfikacji trzymała się „Unchanged”, więc commit „po przeglądzie panelu” wycofał poprawkę dodatnich i usunął
    asercję z testu.
  - r2 przepisał regułę w `docs/domena.md`, żeby zgadzała się z błędnym kodem, i po recenzji bezpieczeństwa dodał
    ograniczenie spoza zgłoszenia (korekta tylko do faktury wysłanej albo zapłaconej).
  - r1 zdał, bo jego zaokrąglanie (`toPrecision`) naprawiło dodatnie przy okazji.
- **Werdykt:** wynik gorszy niż w trzeciej powtórce; różnica w `LOOP-011` wynika ze sprzecznej specyfikacji
  i z uwag recenzji wprowadzanych do kodu poza kryteriami. Następne kroki: `docs/todo.md`.
