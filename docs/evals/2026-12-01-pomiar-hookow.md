# Pomiar hooków: czy dyspozytor hooków ma sens — 2026-12-01

Pytanie z `docs/todo-archiwum.md` („Dyspozytor hooków — najpierw pomiar”): czy jeden proces-dyspozytor na zdarzenie zamiast
osobnych hooków skróci przebieg. Warunek z todo: budować tylko przy narzucie hooków powyżej ~3% czasu przebiegu.
Koszt pomiaru: 3 wywołania `claude -p` na Haiku, razem około 0,014 USD.

## 1. Czy Claude Code uruchamia hooki jednego zdarzenia równolegle — TAK
Claude Code 2.1.333, `claude -p` z `--settings`: trzy hooki `PreToolUse` na `Bash`, każdy śpi 1 s i zapisuje czas
startu i końca.

| Wariant | Starty hooków (rozrzut) | Koniec |
|---|---|---|
| jedna grupa, trzy hooki | < 1 ms | wszystkie po ~1,0 s |
| to samo, powtórzenie | 1,4 ms | wszystkie po ~1,0 s |
| trzy osobne grupy (`Bash`, `Read\|Bash`, `Bash\|WebFetch`) | 3,3 ms | wszystkie po ~1,0 s |

Czas czekania na zdarzenie to najwolniejszy hook, nie suma. Fabryka rejestruje hooki w osobnych grupach, a te też
biegną równolegle.

## 2. Ile kosztują prawdziwe hooki fabryki
Instalacja z wszystkimi nakładkami (`.work/all`, z mode-pdi), mediana z 7 uruchomień każdego hooka z realnym wejściem.

| Narzędzie | Przed (`PreToolUse`) | Po (`PostToolUse`) | Czas ściany (max + max) | CPU (suma) |
|---|---|---|---|---|
| Read | guard_paths 28, cleanroom 32, read_gate 46, agents_pause 47 | — | 47 ms | 153 ms |
| Edit | guard_paths 23, tdd_guard 37, agents_pause 38 | scan_secrets 22, project_record 35, skill_change_guard 22, tdd_guard 33 | 73 ms | 209 ms |
| Write | guard_paths 23, tdd_guard 34, agents_pause 44 | scan_secrets 23, project_record 36, skill_change_guard 22, tdd_guard 34 | 80 ms | 216 ms |
| Bash | guard_bash 31, cleanroom 21, read_gate 23, agents_pause 43 | tdd_guard 38 | 80 ms | 155 ms |
| Grep | guard_paths 22, cleanroom 21, agents_pause 38 | — | 38 ms | 82 ms |
| Agent | cleanroom 21, model_guard 20, agents_pause 38 | log_usage 23 | 61 ms | 103 ms |

Raz na polecenie: `UserPromptSubmit` 72 ms (skill_hint), `Stop` 33 ms.

## 3. Narzut na przebiegu
Przebiegi z pomiaru trybu fabryki (`docs/evals/2026-11-20-pomiar-tryb-fabryki.md`): S1 16,2 tury w 94 s, S2 24,8 tury
w 138 s. Założenie: jedno wywołanie narzędzia na turę, ~70 ms czasu ściany na wywołanie [założenie: przebieg nie
zapisuje wywołań narzędzi].

| Historyjka | Hooki (szacunek) | Czas przebiegu | Narzut |
|---|---|---|---|
| S1 | 16 × 70 ms + 0,1 s ≈ 1,2 s | 94 s | ~1,3% |
| S2 | 25 × 70 ms + 0,1 s ≈ 1,9 s | 138 s | ~1,4% |

Nawet przy dwóch wywołaniach na turę narzut wynosi ~2,5–2,8%, czyli nadal poniżej progu 3%.

## Wnioski
- **Dyspozytora nie budujemy.** Hooki już biegną równolegle, więc jeden proces wykonujący je po kolei byłby
  wolniejszy w czasie ściany. Wynik: suma pracy bez kosztu startów, ok. 100 ms dla Edit, wobec dzisiejszych 73 ms.
  Oszczędziłby tylko CPU.
- **Narzut hooków to ~1,3–1,4% czasu przebiegu.** Prawdziwy czas niosą tury modelu i testy projektu.
- **Tani krok został mały:** przyspieszenie najwolniejszych hooków (`read_gate`, `agents_pause`, ~45 ms do ~25 ms)
  dałoby ~10–20 ms na wywołanie, czyli ~0,3% przebiegu. Nie warto osobnej pracy. Do zrobienia przy okazji zmian
  w tych hookach.
