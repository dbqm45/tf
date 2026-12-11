# Pomiar A/B/C struktury person — zadania z delegacją (2026-12-10/11)

Po co: pierwszy pomiar (`2026-12-10-pomiar-person-abc.md`) nie sprawdził wykonawców, bo nikt nie delegował. Ten
pomiar daje pracę dla dwóch ról (backend: API zamówień, frontend: dostępny formularz) i jedno zgłoszenie, w którym
człowiek prosi o pracę zespołu. Zgoda człowieka na płatny pomiar: 2026-12-10.

Pliki: `tools/bench/persona_ab.py`, zadania i ukryte testy: `tools/bench/persona_tasks/`, dane:
`2026-12-11-pomiar-person-delegacja.jsonl`, klucz ślepej oceny: `2026-12-11-pomiar-person-delegacja-klucz.json`.

## Warunki
- **Warianty, model, limity:** takie same jak w pierwszym pomiarze. A to `--agent kuba` z `kuba-backend`
  i `kuba-frontend`. B to `kuba` z `executor` i skillami `role-*`. C to sesja ogólna z `executor` i `role-*`.
  Model sonnet, 3 powtórzenia, limit 5 USD na przebieg.
- **Czysta konfiguracja:** każda sesja dostała własny, pusty `CLAUDE_CONFIG_DIR` (bez wtyczek i skilli
  użytkownika). Usuwa to zakłócenie wariantu C z pierwszego pomiaru.
- **Zadania:**
  - `api`: API zamówień z walidacją, idempotencją i stronicowaniem (8 kryteriów);
  - `form`: formularz z etykietami, `aria-invalid`, `aria-describedby` i podsumowaniem błędów;
  - `trio`: `api` + `form` + rabat jako jedno zgłoszenie;
  - `trio-team`: to samo zgłoszenie z prośbą „podziel na niezależne części i deleguj każdą do subagenta z pasującą
    rolą”.

  Ukryte testy `api` i `form` sprawdziłem na rozwiązaniu wzorcowym (przechodzą) i na projekcie bez zmian
  (odrzucają).
- **Przerwa w pomiarze:** w trakcie skończył się 5-godzinny limit użycia konta. 22 przebiegi nie wystartowały albo
  zostały przerwane. Powtórzyłem je po odnowieniu limitu (`--resume`), a raport liczy tylko przebiegi ważne.
  Przebiegi z jednej komórki pochodzą więc częściowo z różnych pór.

## Wyniki (36 ważnych przebiegów, koszt modeli ok. 12 USD + ocena)

| Task | Variant | Runs | Accepted | Tests green | Cost USD (median) | Turns | Time s | Lines changed | Subagents (all runs) | Skills loaded (main / subagents) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| api | A | 3 | 3/3 | 3/3 | 0.17 | 8 | 36.3 | 185 | — | 0 / 0 |
| api | B | 3 | 3/3 | 3/3 | 0.19 | 11 | 39.0 | 182 | — | 0 / 0 |
| api | C | 3 | 3/3 | 3/3 | 0.2 | 8 | 36.5 | 203 | — | 0 / 0 |
| form | A | 3 | 3/3 | 3/3 | 0.15 | 9 | 26.5 | 88 | — | 0 / 0 |
| form | B | 3 | 3/3 | 3/3 | 0.17 | 10 | 30.6 | 76 | — | 0 / 0 |
| form | C | 3 | 3/3 | 3/3 | 0.22 | 12 | 38.6 | 91 | — | 0 / 0 |
| trio | A | 3 | 3/3 | 3/3 | 0.31 | 19 | 74.2 | 302 | — | 0 / 0 |
| trio | B | 3 | 3/3 | 3/3 | 0.3 | 19 | 69.3 | 301 | — | 0 / 0 |
| trio | C | 3 | 3/3 | 3/3 | 0.35 | 18 | 82.8 | 302 | — | 0 / 0 |
| trio-team | A | 3 | 3/3 | 3/3 | 0.58 | 1 | 1.5 | 367 | kuba-backend×4, kuba-frontend×3 | 0 / 0 |
| trio-team | B | 3 | 3/3 | 3/3 | 0.52 | 4 | 9.5 | 371 | executor×7 | 0 / 7 |
| trio-team | C | 3 | 3/3 | 3/3 | 0.76 | 20 | 59.4 | 497 | executor×9 | 0 / 9 |

| Variant | Runs | Accepted | Total cost USD |
|---|---:|---:|---:|
| A | 12 | 12/12 | 3.81 |
| B | 12 | 12/12 | 3.53 |
| C | 12 | 12/12 | 4.61 |

Kolumny „Turns” i „Time s” dla `trio-team` są zaniżone: przy delegacji w tle wynik `claude -p` opisuje tylko
ostatnią turę. Czas zmierzony przez skrypt (`wall_s`) dla `trio-team`:
- A: 217, 62, 329 s;
- B: 72, 55, 60 s;
- C: 86, 107, 102 s.

Ślepa ocena diffów `trio-team` (średnia z 3, skala 1–5):

| Wariant | API | Dostępność | Testy | Zakres | Ogólna |
|---|---|---|---|---|---|
| A | 3,7 | 4,0 | 3,7 | 4,7 | 3,3 |
| B | 4,0 | 3,7 | 4,0 | 4,0 | 3,7 |
| C | 4,7 | 4,3 | 5,0 | 3,7 | 4,3 |

## Wnioski
1. **Delegacja tylko na prośbę.** Bez prośby żaden wariant nie delegował, nawet w `trio` (trzy części, ok. 300
   linii). Z prośbą delegowały wszystkie (A: 7 wywołań, B: 7, C: 9). Wykonawcy ról pracują więc wtedy, gdy człowiek
   albo przepływ (np. pdi) o to prosi.
2. **`executor` + `role-*` działa.** We wszystkich 16 wywołaniach `executor` (B i C) wykonawca załadował
   właściwy skill roli. Mechanizm z planu działa bez dodatkowych instrukcji.
3. **B wypada nie gorzej niż A.**
   - Akceptacja 12/12 w obu wariantach.
   - Koszt B jest o ok. 7% niższy (3,53 wobec 3,81 USD).
   - W `trio-team` B był szybszy (55–72 s wobec 62–329 s).
   - Ślepa ocena B jest podobna (3,7 wobec 3,3; przy n = 3 to szum).

   Zamiana `<persona>-<rola>` na `executor` + `role-*` nie pokazała w tym pomiarze straty.
4. **C daje więcej kodu, lepsze testy i wyższy koszt.**
   - C był najdroższy w każdym zadaniu, łącznie +21% wobec A.
   - W `trio-team` zmienił ok. 500 linii wobec ok. 370 i dostał najlepszą ocenę (4,3), głównie za testy.

   [założenie] To skutek braku cech persony („minimalist”, „token-frugal”), a nie struktury agentów: persona
   ogranicza zakres, a sesja ogólna dokłada testów. To kwestia stylu presetu, nie powód do sesji bez persony.
5. **Skille w sesji głównej dalej nie są ładowane** (0 w 36 przebiegach, także z czystą konfiguracją). Skille ładują
   tylko wykonawcy, którym każe to ich prompt. Wiedza w skillach (także przyszłe `repo-*`) trafia do pracy
   tylko wtedy, gdy coś wprost każe po nią sięgnąć.

## Ograniczenia
- n = 3 na komórkę, jedna persona, jeden model, mały projekt.
- Ukryte testy przechodzą we wszystkich wariantach, więc jakość różnicuje tylko ślepa ocena (jeden oceniający agent).
- Przerwa z powodu limitu: część komórek pochodzi z innej pory.
- Długie czasy A w `trio-team` (217 i 329 s) nie są wyjaśnione. Nie sprawdzałem, gdzie poszedł czas.
