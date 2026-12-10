# Inwentaryzacja agentów (2026-12-10)

Po co: plan `docs/plans/2026-12-09-wiszenie-wiedza-repo-persony.md`, część 3. Sprawdzamy, którzy wygenerowani agenci
mają powód, żeby zostać osobnym subagentem, a którzy różnią się od innych tylko tekstem promptu.

Narzędzie: `python3 tools/agent_inventory.py` (test: `tests/test_agent_inventory.py`). Czyta frontmatter agentów
z przestrzeni roboczej `--packs all` (`python3 tools/workspace.py assemble --packs all`). Pełna tabela:
`2026-12-10-inwentaryzacja-agentow-dane.md` (wygenerowana, nie edytować ręcznie).

## Kryteria (osobny subagent ma sens, gdy…)
1. **Delegacja z osobnym kontekstem:** praca, której wynik wraca jako krótkie podsumowanie (scout, mcp-runner, researcher).
2. **Izolacja / niezależna ocena:** recenzent nie widzi rozumowania autora (reviewers, blind-analyst, sources-critic, konsultanci).
3. **Inny poziom modelu:** haiku dla taniej pracy, opus dla architektury i bezpieczeństwa.
4. **Inne narzędzia lub uprawnienia:** tylko do odczytu, bez Bash, z dostępem do sieci.

Agent, który nie spełnia żadnego kryterium, to w praktyce skill z osobnym kontekstem: tę samą wiedzę da skill
w sesji albo wspólny wykonawca.

## Wynik (96 agentów, `--packs all`)

| Grupa | Liczba | Co z nią |
|---|---:|---|
| Persony (agent sesji `<persona>/<persona>.md`) | 23 | → **presety** (styl, cechy, preferowane skille), nie agenci |
| Wspólni i konsultanci (`shared/`, `consult/`) | 27 | **zostają**: każdy spełnia ≥1 kryterium (odczyt, haiku/opus, izolacja, delegacja) |
| Wykonawcy ról z własnym powodem | 13 | **zostają**, ale jeden na rolę, nie na personę → **8** |
| Wykonawcy ról różniący się tylko promptem | 33 | → **1 wspólny wykonawca** (sonnet, pełne narzędzia) + skill roli |
| **Razem po zmianie** | **≈36** | z 96 |

Powtórzenia ról między personami: `backend` ×6, `frontend` ×5, `ddd-analyst` ×4, `devops` ×3, `tech-writer` ×3.
Około **2200 linii** promptów to ten sam tekst roli powtórzony pod różnymi personami.

Wykonawcy ról z własnym powodem (zostają, jeden na rolę):
- **opus:** `cloud-architect`, `security-architect`, `security-leader`, `solution-architect` (+ WebSearch/WebFetch);
- **opus bez Bash:** `ddd-analyst` (×4 → 1), `product-compliance`;
- **bez Bash:** `qa-analyst`;
- **haiku bez Bash:** `tech-writer` (×3 → 1).

## Zastrzeżenia
- Klasyfikacja jest mechaniczna (frontmatter). Nie mówi, czy prompt persony zmienia jakość pracy; to rozstrzyga
  dopiero pomiar A/B (płatny, tylko za zgodą człowieka).
- `isolation` dla agentów wspólnych pochodzi z nazwy (reviewer, critic, scout…), nie z analizy promptu.
- `es-*` (Event Storming) i `tf-task` zostają jako agenci z delegacją; ich wartość mierzą istniejące scenariusze ES
  i pętla zadań.
