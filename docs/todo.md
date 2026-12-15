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
Zasada właściciela: można inspirować się Maistrem (v3.1.0, MIT), gdy coś jest tego warte — własne rozwiązanie
w stylu fabryki, bez kopiowania jego tekstów ani kodu.
Źródło pozycji: `docs/evals/2026-12-15-powtorka-tf6.md` (9/9, ślepa ocena tf 8,2 wobec 7,6 Maistra;
`LOOP-005` 8,4 wobec 8,8; 10,16 USD przy limicie 12 USD).

1. **Test odrzucenia pokrywa klasy złych danych i warstwę poprawki** (`LOOP-005` r1: 7,3, jedyny wyraźnie słaby
   przebieg). Kryterium „odrzuca X” sprawdzono jedną wartością („urgent”), bez pustej i bez wartości innego typu, i tylko
   przez API, choć poprawka siedzi w `src/store.js`. Do zrobienia: podpowiedź w `run_state.py` (przy `verify`)
   i akapit w `references/test-depth.md`. Gdy kryterium odrzuca dane, test ma obejmować każdą klasę złych danych
   ze zgłoszenia. Gdy zmieniony plik nie jest kodem trasy, potrzebny jest też test tej warstwy. Wszystko w stylu
   fabryki: TDD, scenariusz w `tf-task.json` i bramka.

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
