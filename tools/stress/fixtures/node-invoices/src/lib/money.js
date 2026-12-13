// Kwoty w złotych jako liczby (dwa miejsca po przecinku). Moduł używany przez faktury, płatności i raporty.

/** Zaokrąglenie do grosza. */
export function roundCents(value) {
  return Math.round(value * 100) / 100;
}

/** Suma kwot z zaokrągleniem wyniku do grosza. */
export function sum(values) {
  return roundCents(values.reduce((acc, v) => acc + v, 0));
}

/** Iloczyn ceny i ilości, zaokrąglony do grosza. */
export function multiply(price, quantity) {
  return roundCents(price * quantity);
}

/** Procent z kwoty (np. stawka VAT), zaokrąglony do grosza. */
export function percentOf(amount, percent) {
  return roundCents((amount * percent) / 100);
}

const NBSP = "\u00a0"; // twarda spacja: kwota nie łamie się między wierszami

/** Kwota w formacie polskim: 1 234,56 zł. */
export function formatPLN(value) {
  const sign = value < 0 ? "-" : "";
  const [int, frac] = Math.abs(value).toFixed(2).split(".");
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  return `${sign}${grouped},${frac}${NBSP}zł`;
}

/** Czy wartość jest poprawną kwotą: liczba skończona, najwyżej dwa miejsca po przecinku. */
export function isAmount(value) {
  return typeof value === "number" && Number.isFinite(value) && Math.abs(value * 100 - Math.round(value * 100)) < 1e-6;
}

/** Słownie (uproszczone, do wydruku): same złote i grosze cyframi. */
export function inWordsShort(value) {
  const zl = Math.trunc(value);
  const gr = Math.round(Math.abs(value - zl) * 100);
  return `${zl} zł ${String(gr).padStart(2, "0")}/100`;
}
