# Piąta powtórka strony tf po poprawkach #573–#577 (2026-12-15)

Zgoda właściciela 2026-12-15 („uruchom piątą płatną powtórkę tf z limitem 12 USD”). Cel właściciela: przy obecnej
szybkości i niższych kosztach fabryka daje lepszą jakość niż Maister. Poprzedni pomiar:
`docs/evals/2026-12-14-powtorka-tf4.md`. Koszt: **9,45 USD przy twardym limicie 12 USD** (#573). Dane:
`docs/evals/2026-12-15-powtorka-tf5/` (`wyniki.json`, `oceny-surowe.json`, `klucz.json`).

## Warunki
- Fabryka z `main` 25.44.1 (f28c8409). Względem czwartej powtórki zawiera:
  - SPEC-016: „Unchanged” nie przeczy przykładowi `breaks` (#574);
  - uwaga z recenzji spoza kryteriów idzie do `parked.md` (#576);
  - zawieszony dowód regresji nie zostawia drzewa bez poprawki, a recenzenci pracują na pierwszym planie (#577).
- Model sonnet, `tools/stress.py run --scenario LOOP-005 LOOP-004 LOOP-011 --repeat 3`.
- Maister: te same diffy z benchmarku co w poprzednich powtórkach.
- Ślepa ocena: trzech oceniających (Sonnet) na zgłoszenie, to samo polecenie, nowa losowa kolejność.

## Wyniki

| Zgłoszenie | Ukryty test tf | Maister: ocena | tf: średnia (r0 / r1 / r2) | Czwarta powtórka: tf / Maister | Czas tf | Koszt tf |
|---|---|---|---|---|---|---|
| `LOOP-005` | 3/3 | **9,2** | 8,3 (8,2 / 8,3 / 8,5) | 8,1 / 9,0 | 61–70 s | 0,35–0,37 USD |
| `LOOP-004` | 3/3 | 7,7 | **8,1** (8,3 / 7,3 / 8,7) | 8,1 / 8,2 | 116–145 s | 0,58–0,66 USD |
| `LOOP-011` | **3/3** | 6,5 | **8,5** (8,0 / 8,5 / 9,0) | 6,0 / 7,5 | 370–405 s | 2,00–2,28 USD |

- Wszystkie 9 rozwiązań tf dostały „gotowe do scalenia” od wszystkich oceniających.
- Maister w `LOOP-011` dostał „nie do scalenia” od 2 z 3 oceniających. Powód: zakaz korekty anulowanej faktury, którego zgłoszenie nie zawiera.

## Wnioski
- **`LOOP-011` wrócił do pełnej jakości:**
  - Ukryty test 3/3 (w czwartej powtórce 1/3).
  - Czas 370–405 s wobec 459–1299 s, czyli poziom trzeciej powtórki (340–418 s).
  - Koszt 2,00–2,28 USD wobec 2,75–4,81 USD.
  - SPEC-016 zadziałał w każdym przebiegu. Żaden przebieg nie cofnął poprawki zaokrąglania i żaden nie dodał ograniczenia statusu.
  - Pętla nie użyła ani jednego `ScheduleWakeup`.
- **Twardy limit działa:** 9,45 USD przy limicie 12 USD, bez pominiętych przebiegów.
- **Szum oceny:** te same diffy Maistra dostały w `LOOP-011` kolejno 7,8, 7,5 i 6,5 punktu w trzech powtórkach. Różnica poniżej ~1 punktu w jednym zgłoszeniu nie jest pewna.
- **`LOOP-005` (8,3 wobec 9,2):** oceniający za każdym razem karzą przedrostki `AC-1:`/`AC-2:` w nazwach testów jako żargon zgłoszenia. Maister ich nie ma. Fabryka wymaga, by test niósł identyfikator kryterium, ale nie musi to być nazwa testu.
- **Test interfejsu jako regex po źródle:** w `LOOP-011` r0 i `LOOP-004` r1 test kryterium UI tylko dopasowuje tekst `app.js`, choć `references/test-depth.md` (#567) każe uruchamiać kod. To typowy zarzut oceniających w obu zgłoszeniach.
- **Werdykt:** średnia tf ze wszystkich zgłoszeń wynosi 8,3, Maistra 7,8. tf wygrywa `LOOP-011` i `LOOP-004`, przegrywa `LOOP-005`. Koszt tf to 0,35–2,28 USD na zgłoszenie. Następne kroki: `docs/todo.md`.
