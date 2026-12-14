# TODO

Tylko otwarte pozycje. Zrobione i historia decyzji do 2026-12-12: `docs/todo-archiwum.md` (pozycje niżej podają nagłówek
sekcji archiwum, w którym jest pełny opis).

Zasady (porządki 2026-12-12):
- **Limit:** najwyżej 25 pozycji w „Do zrobienia”. Nowa pozycja ponad limit wymaga skreślenia albo odłożenia innej.
- **Zrobione znika:** odhaczoną pozycję przenosi się do archiwum (z datą i PR), nie zostawia tu.
- **Pomysł z artykułu, filmu albo cudzego narzędzia** trafia tu tylko z konkretnym brakiem w fabryce (plik albo
  polecenie) i oceną „robimy teraz / odkładamy (z warunkiem powrotu) / skreślamy”. Bez tego zostaje w notatkach.
- **Przegląd:** przy każdym „Co dalej w planie fabryki?” sprawdzić limit i odłożone z warunkiem, który już zaszedł.

## Do zrobienia (bezpłatne, kolejność = priorytet)

Cel właściciela (2026-12-14): przy obecnej szybkości i niższych kosztach fabryka daje lepszą jakość niż Maister.
Źródło pozycji 1–4: `docs/evals/2026-12-14-powtorka-tf.md`.

1. **Przykłady z dokumentacji domeny sprawdzane na obecnym kodzie przed „Unchanged”**: w `LOOP-011` żaden przebieg
   nie sprawdził, że `docs/domena.md` (1,035 → 1,04) nie działa dziś dla dodatnich kwot; zasada w SKILL.md (#559)
   dała 1 z 3. Mechaniczne sprawdzenie zamiast zdania w skillu (np. przykłady z dokumentacji dotyczące zmienianej
   funkcji uruchomione jako test charakteryzujący przed spisaniem „Unchanged”). Do tego: sprzeczność z dokumentacją
   znaleziona w trakcie pracy cofa do specyfikacji, a nie trafia do `parked.md` (r1).
2. **Podział historyjki bez człowieka**: `LOOP-004` 3 z 3 razy STOP `split` bez kodu, Maister dostarczył. Dla małej
   historyjki w `--auto` podział jako **[assumption]** i obie części jako osobne kawałki w jednym PR zamiast STOP.
3. **Mocniejsze testy kryterium**: przy `LOOP-005` tf testuje tylko przez HTTP i jedną złą wartość; Maister także
   w warstwie z logiką (magazyn) i kilka klas złych wartości. Reguła w pętli kawałka: test w warstwie, gdzie jest
   logika, i po jednej wartości z każdej klasy niepoprawnych.
4. **Wiarygodniejsza ślepa ocena**: ten sam diff dostał 8 i 6,5; trzech oceniających na zgłoszenie i średnia,
   dokumentacja domeny w kryteriach oceny (`docs/evals/protokol-porownania-przeplywow.md`).

## Czeka na właściciela (płatne albo praca człowieka)

- **Próg `context_guard` 100 tys. czy 300 tys. na `LOOP-011`** (`docs/evals/2026-12-13-loop011.md`): każdy przebieg
  przekracza 100 tys. (110–149 tys.), a 6 z 6 dowiozło 5/5 mimo ostrzeżenia. Porównanie: około 15 USD (3 × 2
  przebiegi po około 2,5 USD). Ze zgody z 2026-12-13 zostało około 10 USD. Jakość kodu w czasie (SlopCodeBench) zostaje
  dalszym krokiem.
- **Oceny sędziego** w `core/tests/skill_evals/labels/2026-12-11-sedzia.md` (40 odpowiedzi), potem płatny pomiar
  sędziego (razem z nim: prompty sędziego po angielsku, te same scenariusze przed i po); po nim przegląd skilli
  na nowym modelu i scenariusze recenzenta (`docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md`).
  Dane wejściowe do przeglądu z sesji 2026-12-13 (blok C): na pytaniach `h2-*` Sonnet bez skilli 95%, ze skillami
  92% przy 2,5 razy wyższym koszcie; `core-grounding` nie uruchomił się ani razu.
- **Ponowny benchmark z Maister 3.0** (od zgłoszenia do PR, protokół `docs/evals/protokol-porownania-przeplywow.md`,
  szacunek 8–15 USD) — osobna zgoda; wymaga hosta Maister w ustawieniach sieci środowiska.
- **Bezpieczeństwo skilli SA4–SA6** (dynamic, semantic, zakres włączania na modelu) — płatne.
- **Pomiary zależne od danych lub kluczy:** generator ustawień firmy na prawdziwych dokumentach firmy; ocena
  klasyfikatora decyzji (`jev_calibration.py`, potrzebny `TYPESAFE_API_KEY`); ocena zapisów przebiegów sędzią na próbce.
- **I9: pomiar izolacji na macOS** (`scripts/sandbox_check.py`).
- **Przepisanie historii repo i usunięcie atrybucji** (archiwum: pierwsza sekcja; kopia `--mirror`, `git filter-repo`,
  odtworzenie tagów, zgłoszenie do GitHub Support, force-push) — tylko za wyraźną zgodą, po konsultacji prawnej.

## Odłożone (z warunkiem powrotu)

| Pozycja | Wraca, gdy |
|---|---|
| Ustawienia firmy z DI Suite zamiast nakładki; SA7 klasy zaufania z warstwy firmy | w pdi są organizacje i usługa tożsamości |
| Pola opisu modelu (`provider`, `regions`, …) | powstanie rejestr AI w pdi |
| Inne środowiska agenta (Codex, Gemini, Copilot CLI; `build.py` `TARGETS`) | jest użytkownik takiego środowiska |
| `skills_off` | pomiar pokaże zysk trafności albo kosztu |
| Monorepo: kilka zespołów w jednym repo | pierwszy taki projekt |
| Interfejs „control tower” (`tf status --html`, `tf ui`, konsola pdi) | decyzja po wywiadzie i blueprincie usługi |
| Adaptery decyzji (Teams, Confluence, Miro) | powrót do tematu w pdi (to pozycja TODO pdi) |
| Rekonstrukcja: F6, F7, konektory; rekonstrukcja bez kodu źródłowego | projekt bez źródeł albo prośba o konektor |
| OpenSpec: scalanie specyfikacji zmiany do głównej przy zamknięciu CHG | decyzja o kontrakcie dziennika zmiany w mode-pdi |
| Recenzent innego dostawcy przy wysokim ryzyku | projekt ma model innego dostawcy |
| Usterka, która wraca po naprawie | decyzja: fabryka czy suita (zgłoszenia w pdi) |

## Skreślone 2026-12-12 (rekomendacja; do przywrócenia słowem właściciela)

- Migracja `mode_by` w starych zadaniach — decyzja właściciela 2026-12-12: fabryka była używana w jednym projekcie,
  starych zadań do migracji nie ma.
- Leniwe importy w hookach — sama pozycja mówiła „bez osobnej pracy” (zysk ~0,3% przebiegu).
- Odrzucone uwagi recenzenta AI jako sygnał dla jego skilla — pokryte przez #508 (poprawki z przeglądu człowieka →
  scenariusze regresji recenzenta).
- Powtarzalna ręczna praca jako kandydat na skill — płatne i bez konkretnego braku; retro (`feedback_report.py`)
  zbiera już propozycje.
