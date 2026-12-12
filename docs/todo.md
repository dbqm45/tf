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

1. **Wnioski z przebiegu dogfood 2026-12-12** (`tf work --once` na prawdziwym zadaniu w projekcie testowym):
   - `tf work`: sprawdzenie przed startem agenta (bez modelu), czy skaner bezpieczeństwa jest albo jest decyzja
     `security.scanner off`; dziś przebieg płaci za start i staje na §0 (0,35 USD).
   - `tf init`: projekt Pythona z `tests/test_*.py` na `unittest`, bez `pyproject.toml`, kończy się „brak polecenia
     testów” i wyłączoną bramką jakości; rozpoznać `python3 -m unittest discover -s tests`.
2. **Partia 2 z przeglądu bezpieczeństwa SA3 i filtra autorów** (`docs/plans/2026-12-01-audyt-bezpieczenstwa-skilli.md`):
   A5 pliki poza skillami, B2 pola `task.json` z gita, B4 sygnały z Jiry, B5 odświeżanie listy zaufanych w rundach PR,
   A7 `doctor` w układzie pluginu.
3. **Migracja `mode_by` w starych zadaniach:** zadania z `--mode auto` sprzed filtra zaufanych autorów nie mają
   `mode_by`, więc `tf work` traktuje je jak tryb ze stylu; migracja w `migrations.py` albo jednorazowa informacja.
4. **`tf-task`: przegląd planu po każdym kawałku** (archiwum: „Walidacja ustaleń audytu…”, WorkOS): pytanie na końcu
   pętli kawałka o brakujący kawałek albo kryterium; w zakresie → nowy wiersz `plan.md`, poza → Odchylenia.
5. **`tf-task`: odnośnik do drabinki „czy ten kod trzeba pisać”** (drabinka jest w `eng-design-principles`, brakuje
   odnośnika w `tf-task` i kroku w pętli wycinka).
6. **`sec-llm-security`: reguła granicy przy ocenie ustaleń** — samo wstrzyknięcie promptu to nie ustalenie; prompt
   ochronny nie jest granicą.
7. **`eng-testing`: wroga atrapa i dane jak z produkcji** (dwie pozycje z archiwum połączone): atrapa usługi
   zewnętrznej zachowuje się jak prawdziwa (wyścigi, opóźnienia); dane testowe nie „foo/test”.
8. **`eng-code-audit`: niezależna walidacja ustaleń** — świeży subagent próbuje obalić ustalenie; trzy werdykty.
9. **`spec-review.md`: krok „rozstrzygnij” po panelu** — ustalenia sprawdzone z kodem przed człowiekiem; poprawka
   osłabiająca kryterium idzie do człowieka.
10. **`tf risk`: bramka według rodzaju zmiany** — migracja schematu albo zmiana uprawnień wymaga zgody właściciela
    obszaru niezależnie od tego, kto zleca.
11. **`metrics.py`: interwencje człowieka na zadanie** — liczba STOP i odpowiedzi, przejęcia, komentarze ludzi w PR,
    odsetek PR bez udziału człowieka.
12. **Zawieszona praca w `tf status`** — wiek i bezczynność zadania (znaczniki czasu już są), raport zawieszonych.
13. **Powiadomienie o STOP z treścią** przy `--drain` (klucz, powód, czego potrzeba od człowieka).
14. **Wznowienie kolejki po resecie limitu** (`tf work`: zapis godziny resetu, `--resume-after-reset`).
15. **`tf work --drain`: nakładanie się zakresów** zadań z kolejki i otwartych PR przed startem; razem z listą „czy
    zadanie się nadaje” z `core-async-delegation` dla każdego zadania partii.
16. **Przewodnik czytania PR** — sekcja „Jak czytać” (kolejność plików, 2–3 miejsca do uważnego przejrzenia) obok
    wyniku `risk_triage.py`.
17. **Pętla zewnętrzna dla drogich sprawdzeń** — opis w `tf-task`, które sprawdzenie raz na PR, które w każdej iteracji.
18. **Tłumaczenie, etap 4: domknięcie** — opisy skilli są już po angielsku wszędzie; sprawdzić listę 4b (rdzeń) i
    pack-editorial-pl w archiwum („Tłumaczenie treści fabryki na angielski”) i odhaczyć albo dokończyć.

## Czeka na właściciela (płatne albo praca człowieka)

- **Oceny sędziego** w `core/tests/skill_evals/labels/2026-12-11-sedzia.md` (40 odpowiedzi), potem płatny pomiar
  sędziego; po nim przegląd skilli na nowym modelu i scenariusze recenzenta
  (`docs/plans/2026-12-11-przeglad-skilli-i-reprodukcja-bledu.md`).
- **Sesja pomiarowa z budżetem** (propozycja: 20–30 USD, jedna lista): flow-evals w dwóch wariantach (punkt 4 planu
  z 2026-12-11; razem ze zmienionymi promptami recenzentów), „wynik czy koszt” na pytaniach `h2-*`, ewaluacja
  mode-quorum (`qrm-task-check`), ponowny benchmark z Maister 3.0.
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
| `tf stress` ze scenariuszem z prawdziwego zadania; jakość kodu w czasie (SlopCodeBench) | po sesji pomiarowej |
| Wzorce bazowe projektu i tryb kodu w `core-sweep`; granice architektury przy `tf onboard` | po pozycjach 1–18 |
| Usterka, która wraca po naprawie | decyzja: fabryka czy suita (zgłoszenia w pdi) |

## Skreślone 2026-12-12 (rekomendacja; do przywrócenia słowem właściciela)

- Leniwe importy w hookach — sama pozycja mówiła „bez osobnej pracy” (zysk ~0,3% przebiegu).
- Odrzucone uwagi recenzenta AI jako sygnał dla jego skilla — pokryte przez #508 (poprawki z przeglądu człowieka →
  scenariusze regresji recenzenta).
- Powtarzalna ręczna praca jako kandydat na skill — płatne i bez konkretnego braku; retro (`feedback_report.py`)
  zbiera już propozycje.
