# Domena: faktury VAT

## Faktura
- Pozycja: produkt z katalogu, ilość (dodatnia liczba całkowita), cena netto z chwili wystawienia, stawka VAT.
  Zmiana ceny w katalogu nie zmienia wystawionych faktur.
- Wartość netto pozycji = cena × ilość, zaokrąglona do grosza.
- **VAT liczy się od sumy netto pozycji w danej stawce** (nie od każdej pozycji osobno). Brutto stawki = netto + VAT.
- Sumy faktury to sumy wartości ze stawek. Stawki w kolejności: 23, 8, 5, 0, zw.
- Zaokrąglenie do grosza: połówki grosza w górę (od zera), czyli 1,035 → 1,04 i −1,035 → −1,04.

## Numeracja
- `PREFIKS/RRRR/MM/NNNN`: rok i miesiąc z daty wystawienia, licznik od 0001 w każdym miesiącu.
- Każdy rodzaj dokumentu ma własny prefiks i własny licznik: faktury `FV`. Prefiksy innych dokumentów dodaje się w
  `numbering.js` (wywołanie `nextNumber(db, prefiks, data)`).

## Stany faktury
`issued` (wystawiona) → `sent` (wysłana) → `paid` (zapłacona); `issued` → `cancelled` (anulowana, tylko przed wysłaniem,
z powodem). Wysłanej faktury nie anuluje się — wystawia się do niej korektę.

## Korekta (dokument korygujący)
Jeszcze nie zaimplementowana. Według przepisów korekta wskazuje fakturę korygowaną, ma własny numer i datę, a jej
pozycje to różnice względem faktury (zwrot towaru = ujemna ilość i ujemne kwoty).

## Płatności
Wpłata nie może przekroczyć salda. Pełna zapłata zmienia stan na `paid`. Anulowanej faktury się nie opłaca.

## Raporty
- Rejestr sprzedaży za miesiąc (`/api/reports/sales?year=RRRR&month=MM`, także `&format=csv`): faktura na wiersz,
  netto i VAT dla każdej stawki, bez anulowanych.
- Należności po terminie (`/api/reports/overdue?asOf=RRRR-MM-DD`).
