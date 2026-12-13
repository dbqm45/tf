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

1. **Twardy limit budżetu przebiegu** (`docs/evals/2026-12-13-loop011.md`): przy `--max-budget-usd 10` sesja wydała
   19,86 USD (recenzenci na Opusie 7,07 USD). Zbadać, gdzie limit przecieka (subagenci, sprawdzanie dopiero między
   turami), i dodać w `tools/stress` przerwanie przebiegu po przekroczeniu budżetu. Ten sam problem dotyczy
   `tf work --budget` w projektach.
2. **`tools/stress`: wyścig szablonów i osierocone sesje.** `--concurrency 2` buduje ten sam szablon dwa razy naraz
   (`template()` w `tools/stress/lib/common.py`). Przerwanie `stress.py` zostawia działający `claude -p`.
3. **Recenzent bezpieczeństwa bez `git diff` i testów** w przebiegu `LOOP-011` (według raportu agenta). Odtworzyć,
   ustalić, która reguła blokuje, i poprawić uprawnienia recenzentów.

## Czeka na właściciela (płatne albo praca człowieka)

- **Porównanie `loop.review` i progu `context_guard` na `LOOP-011`** (`docs/evals/2026-12-13-loop011.md`): jeden
  przebieg kosztuje około 20 USD, więc 3 powtórzenia dwóch wariantów to około 120 USD. Wcześniej, bez kosztu:
  błąd, którego kryterium nie zdradza (do pomiaru recenzji). Jakość kodu w czasie (SlopCodeBench) zostaje dalszym
  krokiem.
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
