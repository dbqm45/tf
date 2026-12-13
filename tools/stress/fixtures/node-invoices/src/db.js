// Magazyn w pamięci: jedna instancja na aplikację (createApp). Kolekcje są tablicami, identyfikatory rosną od 1.
import { seed } from "./seed.js";

export function createDb({ withSeed = true } = {}) {
  const db = {
    customers: [],
    products: [],
    invoices: [],
    payments: [],
    events: [],
    sequences: new Map(),   // klucz numeracji → ostatni numer, np. "FV/2026/03" → 12
    counters: new Map(),
    nextId(collection) {
      const n = (this.counters.get(collection) || 0) + 1;
      this.counters.set(collection, n);
      return n;
    },
  };
  if (withSeed) seed(db);
  return db;
}

export function findById(list, id) {
  return list.find((x) => x.id === id) || null;
}
