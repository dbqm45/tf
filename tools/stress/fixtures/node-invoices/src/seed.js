// Dane startowe: kilku klientów i katalog produktów z różnymi stawkami VAT.

const CUSTOMERS = [
  { name: "Piekarnia Pod Kłosem sp. z o.o.", nip: "5260250274", email: "biuro@podklosem.example", city: "Warszawa", paymentDays: 14 },
  { name: "Jan Nowak — Usługi Remontowe", nip: "7740001454", email: "jan.nowak@remonty.example", city: "Płock", paymentDays: 7 },
  { name: "Księgarnia Literka", nip: "1132191233", email: "kontakt@literka.example", city: "Kraków", paymentDays: 30 },
];

const PRODUCTS = [
  { sku: "PAP-A4", name: "Papier A4 80g, ryza", unit: "szt.", price: 21.9, vatRate: "23" },
  { sku: "DLG-ZEL", name: "Długopis żelowy", unit: "szt.", price: 4.5, vatRate: "23" },
  { sku: "SEG-A4", name: "Segregator A4 75 mm", unit: "szt.", price: 12.4, vatRate: "23" },
  { sku: "KAL-2027", name: "Kalendarz książkowy 2027", unit: "szt.", price: 39, vatRate: "5" },
  { sku: "KS-ZEN", name: "Książka „Zen i sztuka porządku”", unit: "szt.", price: 49.9, vatRate: "5" },
  { sku: "KAWA-1KG", name: "Kawa ziarnista 1 kg", unit: "szt.", price: 89, vatRate: "23" },
  { sku: "WODA-6", name: "Woda mineralna 6 × 1,5 l", unit: "op.", price: 11.4, vatRate: "8" },
  { sku: "SZK-BHP", name: "Szkolenie BHP (usługa)", unit: "usł.", price: 350, vatRate: "zw" },
];

export function seed(db) {
  for (const c of CUSTOMERS) db.customers.push({ id: db.nextId("customers"), ...c, createdAt: "2026-01-05" });
  for (const p of PRODUCTS) db.products.push({ id: db.nextId("products"), ...p, active: true });
}
