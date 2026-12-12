# Granice architektury przy `tf init`

Pozycja 1 z `docs/todo.md` (2026-12-12, połowa pozycji „Wzorce bazowe… / granice architektury”). W archiwum nazwana
„przy `tf onboard`” — w kodzie wykrywanie przejął `tf init` (`core/factory/knowledge/project.py`, raport
`readiness.md`); `tf onboard` usunięty (R-8). Deterministycznie, z plików, bez sieci i bez uruchamiania czegokolwiek.

## Zakres
- `detect_boundaries(root)` → `{"enforced": bool, "tool", "source", "proposal"}`; wynik w `detect()` pod `boundaries`
  (więc też w `tf init --json`). Rozpoznaje:
  - Nx `enforce-module-boundaries` (w konfiguracji ESLint), `eslint-plugin-boundaries`, dependency-cruiser
    (`.dependency-cruiser.*` albo zależność), Sheriff (`@softarc/sheriff-core`);
  - import-linter (`.importlinter`, `[importlinter]` w `setup.cfg`, `[tool.importlinter]` w `pyproject.toml`);
  - ArchUnit (`archunit` w `pom.xml`/`build.gradle*`), NetArchTest/ArchUnitNET (`*.csproj`), deptrac
    (`deptrac.yaml`, `depfile.yaml`, zależność w `composer.json`), go-arch-lint (`.go-arch-lint.yml`).
- Bez narzędzia: propozycja dla wykrytej rodziny (Node → dependency-cruiser, w Nx `@nx/enforce-module-boundaries`;
  Python → import-linter; Java → ArchUnit; .NET → NetArchTest; Go → go-arch-lint; PHP → deptrac) — decyzja
  człowieka (nowa zależność), fabryka niczego nie instaluje. Rodzina bez propozycji (np. sam Makefile, Rust) → brak
  sekcji o propozycji.
- `readiness.md`: sekcja `## Module boundaries` — „enforced: yes — <narzędzie> (from: <plik>)” albo „enforced: no” z
  propozycją i powodem (agent poprawia skrót przez cudzy moduł z błędu lintera, nie z uwagi w przeglądzie). Werdykt
  gotowości bez zmian (to nie luka blokująca).

## Testy (najpierw czerwone)
- `test_project_setup.py` O-44..47: dependency-cruiser w Node → tak; import-linter w `pyproject.toml` → tak; Node bez
  narzędzia → nie z propozycją dependency-cruiser i sekcja w raporcie; Nx z regułą w `eslint.config.*` → tak, werdykt
  bez zmian.

## Dokumentacja
- Docstring `project.py`, `PUBLIC_API.md` (pole `boundaries` w `tf init --json`), `docs/todo.md`, archiwum.
