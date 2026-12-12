# Partia 2 z przeglądu bezpieczeństwa SA3 i filtra autorów (2026-12-12)

Źródło: przegląd w `docs/plans/2026-12-01-audyt-bezpieczenstwa-skilli.md` (A1–A9, B1–B6). Partia 1 weszła w #512.
Zasada: każdą lukę najpierw odtworzyć albo potwierdzić w kodzie, naprawiać tylko potwierdzone, test najpierw czerwony.

| Luka | Stan | Poprawka | Test |
|---|---|---|---|
| A5 (średnia): pliki w `skills/` nakładki poza katalogiem skilla | odtworzona (`skills/shared/lib.sh` z `curl … \| sh` i skill na głębokości 4 przeszły audyt z 0 ustaleń) | `skill_audit.stray_files`; `install.audit_external` daje wysokie `outside-skill` dla każdego takiego pliku, instalacja staje | SS-9d |
| A7 (niska): `tf doctor` w układzie pluginu | odtworzona (`✓ foreign skills: 0`, zmiana kopii skryptów w `.claude/skills` niewykryta) | `--verify-all` powtarzalne; katalogi obcego skilla łączone po nazwie; weryfikowany ten z `SKILL.md`, każdy plik kopii musi być równy; doctor podaje oba katalogi | SS-8b–SS-8f |
| B2 (średnia): pola `task.json` z gita | potwierdzona w kodzie (agent może zapisać cudzy `task.json` kodem testu i zacommitować; `plan_drift` pomija `docs/project/changes/`) | `run_state.py close`: gałąź zmieniająca pliki innego zadania niż własne → STOP `permissions`, kod 2 | C-14 |
| B5 (niska): runda PR bez ponownego sprawdzenia autora | potwierdzona w kodzie (`pr_tasks` nie wołał `untrusted_author`) | `pr_tasks` pomija zadanie z niezaufanym autorem | P-18 |
| B4 (średnia): sygnały zaufania z Jiry | nieodtwarzalna (zależy od schematu uprawnień Jiry) | dokumentacja w `PUBLIC_API.md` (`work.trusted_labels`); decyzja dla właściciela: czy etykiety Jiry domyślnie nie liczą się jako zaufane | — |

Poza zakresem: PR od osoby z zewnątrz, który zmienia `task.json`, wymaga przeglądu człowieka przed scaleniem (to nie
jest pętla, więc `close` go nie widzi). `tf update` nie dostał sprawdzenia `outside-skill`: aktualizuje nakładki samego
tf, nie zewnętrzne.
