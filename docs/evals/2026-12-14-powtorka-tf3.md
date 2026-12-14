# Trzecia powtórka strony tf po poprawkach #565–#568 (2026-12-14)

Zgoda właściciela 2026-12-14 („uruchom płatną powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej szybkości
i niższych kosztach fabryka daje lepszą jakość niż Maister. Poprzednie pomiary: `docs/evals/2026-12-14-powtorka-tf.md`,
`docs/evals/2026-12-14-powtorka-tf2.md`. Koszt: **10,23 USD**. Dane: `docs/evals/2026-12-14-powtorka-tf3/`
(`wyniki.json`, `oceny-surowe.json` — oceny każdego oceniającego po literach, `klucz.json` — litera → przepływ).

## Warunki
- Fabryka z `main` po #568 (9b28a1d): głębokość testu także w szybkim trybie (#565), nowa operacja robi to, co jej
  sąsiedzi (#566), test interfejsu uruchamia kod (#567), reguła w module obok trasy (#568). Sonnet,
  `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister nie był uruchamiany ponownie: jego diffy z benchmarku (jeden przebieg na zgłoszenie), te same co w drugiej
  powtórce.
- Ślepa ocena z trzema oceniającymi na zgłoszenie (Sonnet, bez klucza, niezależnie), z tym samym poleceniem co
  w drugiej powtórce; cztery diffy (3 tf, 1 Maister) w nowej losowej kolejności. Wynik to średnia trzech ocen.

## Wyniki

| Zgłoszenie | Ukryty test tf | Maister: ocena | tf: średnia (r0 / r1 / r2) | Druga powtórka: tf / Maister | Koszt tf / Maister |
|---|---|---|---|---|---|
| `LOOP-005` | 3/3 (2/2) | 8,5 | **8,5** (8,8 / 8,8 / 7,8) | 7,7 / 9,0 | 0,35–0,39 / 2,80 USD |
| `LOOP-004` | 3/3 (4/4) | 8,2 | 8,1 (**8,8** / 7,7 / 7,7) | 7,8 / 8,6 | 0,58–0,66 / 4,02 USD |
| `LOOP-011` | 1/3 (r1, r2: 5/6) | 7,8 | **8,1** (**9,0** / 7,5 / 7,7) | 7,5 / 7,8 | 2,25–2,60 / 5,89 USD |

Ten sam diff Maistra dostał teraz 8,5 / 8,2 / 7,8, a w drugiej powtórce 9,0 / 8,6 / 7,8 — rozrzut ocen między
sesjami do 0,5 punktu. `LOOP-004`: dwóch oceniających uznało diff Maistra za niegotowy przez brak `src/csv.js`
w skrypcie `typecheck` — błędnie, Maister go dopisał; ten zarzut trafnie dotyczy tf r1 i r2.

## Wnioski
- **Jakość (ślepa ocena):** tf średnio na poziomie Maistra (`LOOP-005` równo, `LOOP-004` −0,1, `LOOP-011` +0,3);
  najlepszy przebieg tf wyżej niż Maister we wszystkich trzech zgłoszeniach. W drugiej powtórce tf był średnio
  0,3–1,3 punktu z tyłu. Koszt 2,3–7 razy niższy.
- **Co zadziałało:**
  - `LOOP-005`: testy z kilkoma złymi wartościami, w r0 i r1 także test magazynu (#565).
  - `LOOP-011`: zapis audytu we wszystkich trzech przebiegach (#566; w drugiej powtórce brak w r1).
  - Testy interfejsu tf w `LOOP-011` klikają przycisk na zastępczym DOM (#567); tekst źródła sprawdza test Maistra
    i jeden test tf w `LOOP-004`.
  - `LOOP-004`: r0 przeniósł filtr do `store.js`, r1 i r2 wydzieliły CSV do `src/csv.js` (#568).
- **Poprawność `LOOP-011` spadła do 1/3 (w drugiej powtórce 3/3):** specyfikacje wszystkich trzech przebiegów
  wymieniają przykład `docs/domena.md:9` (1,035 → 1,04 i −1,035 → −1,04) jako `breaks`, ale r1 i r2 przetestowały
  i poprawiły tylko kwotę ujemną, a dodatnią zostawiły świadomie („kwoty nieujemne: bez zmian”); 1,035 · 100 w JS
  to 103,4999…, więc 1,035 dalej daje 1,03. r0 przetestował obie wartości i zdał. Wcześniej wynik zależał od tego
  samego losu — nic w pętli nie sprawdza, że test pokrywa cały przykład.
- **Nowy plik poza listą sąsiadów:** `LOOP-004` r1 i r2 dodały `src/csv.js` bez dopisania go do skryptu `typecheck`
  w `package.json`, który wymienia każdy plik `src` z nazwy — oceniający uznali je za niegotowe do scalenia.
- **Werdykt:** fabryka dorównuje Maistrowi w ślepej ocenie przy 2,3–7 razy niższym koszcie, ale nie jest jeszcze
  wyraźnie lepsza; `LOOP-011` 1/3 w ukrytych testach. Następne kroki: `docs/todo.md`.
