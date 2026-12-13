# Faktury

Aplikacja do wystawiania faktur sprzedaży dla małej firmy: klienci, katalog produktów, faktury VAT, płatności,
rejestr sprzedaży dla księgowej i lista należności po terminie. Node 20+, bez zależności, dane w pamięci.

## Uruchomienie
- `npm start` — serwer na porcie 3000 (`PORT` zmienia port), interfejs pod `/`.
- `npm test` — testy (`node --test`).
- `npm run lint` i `npm run typecheck` — lint i kontrola składni.

## Układ
| Katalog | Zawartość |
|---|---|
| `src/lib/` | kwoty (`money.js`), daty, walidacja, CSV — bez wiedzy o domenie |
| `src/domain/` | reguły: klienci, produkty, faktury, płatności, VAT, numeracja, dziennik zdarzeń, raporty |
| `src/routes/` | endpointy HTTP, jeden plik na obszar |
| `src/http.js`, `src/router.js` | JSON, błędy (walidacja → 400), pliki statyczne, dopasowanie ścieżek |
| `public/` | interfejs (widoki sterowane `#/…`) |
| `test/` | testy jednostkowe i API |
| `docs/` | opis domeny i API |

## Zasady
- Kwoty to liczby w złotych z dwoma miejscami po przecinku; każde działanie na kwotach idzie przez `src/lib/money.js`.
- Wystawionej faktury się nie zmienia. Niewysłaną można anulować; wysłaną poprawia się dokumentem korygującym
  (zob. `docs/domena.md`).
- Każda zmiana stanu dokumentu trafia do dziennika (`src/domain/audit.js`).
