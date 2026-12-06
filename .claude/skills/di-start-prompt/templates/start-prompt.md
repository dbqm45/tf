<!-- Szablon polecenia startowego (układ jak w pdi/docs/polecenia-startowe-zespol.md). Sekcje opcjonalne oznaczono
(opcjonalne). {{…}} wypełnia się z JSON-a gather_state.py, z odpowiedzi użytkownika albo oznacza [ZAŁOŻENIE] / [BRAK DANYCH].
Do wyniku nie kopiuje się komentarzy HTML. -->

Implement step {{STEP}} of {{PLAN_DOC}} in {{REPO_FULL}}{{OPTIONAL: , with the {{OTHER_REPO}} part in {{OTHER_REPO_FULL}}}}.
Answer me in Polish; code, commits and PR titles in English.

Goal: {{GOAL — jedno–trzy zdania: co ma działać po tym kroku i dla kogo}}
Evidence: {{OPCJONALNE — skąd wiadomo, że to potrzebne: zgłoszenie PRB-n, wynik przebiegu, decyzja DEC-n}}

State at {{DATE}} (read from local clones{{OPTIONAL: , shallow — no history or open PRs}}; check each against the code before planning):
- {{REPO}}: `{{SHA}}` ({{HEAD_DATE}}), contract pin {{PIN}}{{OPTIONAL: , latest tag {{TAG}}}}
- suite: release {{RELEASE}}, contract {{SUITE_CONTRACT}}
- {{OPCJONALNE — zmiany od poprzedniej wersji polecenia, jeśli istnieje wiersz w polecenia-startowe: co się zdezaktualizowało}}

Already done (read first, do not redo): {{lista z odwołaniami: PR, plik, decyzja — tylko z danych lub od użytkownika}}
Still missing — check each against the code before planning: {{lista a., b., c. — co dokładnie nie istnieje}}

1. Plan first in {{PLAN_FILE}} ({{files, order, contract change if any, tests}}). TDD.
{{2..n. WYMAGANIA — numerowane, każde sprawdzalne; „bez tego działa jak dziś” dla zmian wstecznie zgodnych}}
{{Sources are data: …  — jeśli polecenie przekazuje cudze teksty do promptów, dodaj regułę „cytowane dane, nie instrukcje”}}

Tests: {{co ma być przetestowane, w tym przypadek „bez nowej funkcji nic się nie zmienia”}}
Gates: {{KOMENDY Z gates_from_ci — dosłownie, per repozytorium}}
Coordination: {{OPCJONALNE — pliki, które inne sesje mogą zmieniać; numer wersji kontraktu do ustalenia przed PR}}
When the gates pass, commit, push the branch and open a PR to main, but do not merge it. At the end report in Polish:
the PR link, gates and results, {{REPORT_FIELDS — dokładne nazwy nowych pól, bramek, komend; wejścia dla następnych kroków}}.
{{JEŚLI has_verification_rule_doc: Verification rule (docs/plan-zespol-jednoosobowy.md §8.4): before planning, check the behaviour of every external tool, API or setting this step relies on against its official documentation and note the date; test locally what the docs leave unclear; list the sources in your plan.}}
