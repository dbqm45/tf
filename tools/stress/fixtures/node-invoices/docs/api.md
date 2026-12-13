# API

Wszystkie odpowiedzi to JSON. Błąd walidacji: `400 {"error":"walidacja","details":[...]}`; brak zasobu: `404`.

| Metoda i ścieżka | Opis |
|---|---|
| `GET /api/customers?q=` | lista klientów (filtr po nazwie lub NIP-ie) |
| `GET /api/customers/:id` | klient z listą jego faktur |
| `POST /api/customers` | nowy klient: `name`, `nip`, opcjonalnie `email`, `city`, `paymentDays` |
| `GET /api/products?active=true` | katalog |
| `POST /api/products` | nowy produkt: `sku`, `name`, `price`, `vatRate`, opcjonalnie `unit` |
| `POST /api/products/:id/deactivate` | wycofanie produktu |
| `GET /api/invoices?customerId=&status=` | lista faktur (skrót) |
| `POST /api/invoices` | wystawienie: `customerId`, `items: [{productId, quantity}]`, opcjonalnie `issueDate`, `notes` |
| `GET /api/invoices/:id` | faktura z pozycjami, sumami per stawka, saldem i płatnościami |
| `GET /api/invoices/:id/history` | zdarzenia z dziennika |
| `POST /api/invoices/:id/send` | oznaczenie jako wysłanej |
| `POST /api/invoices/:id/cancel` | anulowanie przed wysłaniem: `reason` |
| `POST /api/invoices/:id/payments` | wpłata: `amount`, opcjonalnie `date`, `method` |
| `GET /api/reports/sales?year=&month=&format=csv` | rejestr sprzedaży |
| `GET /api/reports/overdue?asOf=` | należności po terminie |
