// Wydruk faktury jako HTML (do zapisu w PDF z przeglądarki). Treść zgodna z art. 106e w zakresie, którego używamy.
import { formatPLN, inWordsShort } from "../lib/money.js";
import { SELLER, PRINT } from "../settings.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const rateLabel = (code) => (code === "zw" ? "zw" : `${code}%`);

function party(title, p) {
  return `<section class="party"><h3>${title}</h3><p><strong>${esc(p.name)}</strong><br>${(p.address || []).map(esc).join("<br>")}${p.address ? "<br>" : ""}NIP: ${esc(p.nip)}</p></section>`;
}

function linesTable(lines) {
  const rows = lines.map((l) => `<tr><td>${l.no}</td><td>${esc(l.name)}</td><td class="num">${l.quantity}</td><td>${esc(l.unit)}</td><td class="num">${formatPLN(l.unitPrice)}</td><td class="num">${formatPLN(l.net)}</td><td>${rateLabel(l.vatRate)}</td></tr>`);
  return `<table class="lines"><thead><tr><th>Lp.</th><th>Nazwa</th><th>Ilość</th><th>J.m.</th><th>Cena netto</th><th>Wartość netto</th><th>VAT</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

function ratesTable(byRate, totals) {
  const rows = byRate.map((r) => `<tr><td>${rateLabel(r.vatRate)}</td><td class="num">${formatPLN(r.net)}</td><td class="num">${formatPLN(r.vat)}</td><td class="num">${formatPLN(r.gross)}</td></tr>`);
  return `<table class="rates"><thead><tr><th>Stawka</th><th>Netto</th><th>VAT</th><th>Brutto</th></tr></thead><tbody>${rows.join("")}<tr class="total"><th>Razem</th><th class="num">${formatPLN(totals.net)}</th><th class="num">${formatPLN(totals.vat)}</th><th class="num">${formatPLN(totals.gross)}</th></tr></tbody></table>`;
}

export function invoiceHtml(invoice) {
  const exemptNote = invoice.lines.some((l) => l.vatRate === "zw")
    ? `<p class="note">Zwolnienie z VAT: art. 43 ust. 1 pkt 29 lit. c ustawy o VAT (usługi szkoleniowe).</p>` : "";
  return `<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><title>Faktura ${esc(invoice.number)}</title>
<style>body{font:13px system-ui;margin:2rem}table{border-collapse:collapse;width:100%;margin:.8rem 0}td,th{border:1px solid #999;padding:.25rem .4rem}.num{text-align:right}.parties{display:flex;gap:3rem}</style>
</head><body>
<h1>Faktura VAT nr ${esc(invoice.number)}</h1>
<p>Data wystawienia: ${invoice.issueDate}, miejsce: ${esc(PRINT.placeOfIssue)}<br>Termin płatności: ${invoice.dueDate}, przelew na ${esc(SELLER.bankAccount)}</p>
<div class="parties">${party("Sprzedawca", SELLER)}${party("Nabywca", invoice.buyer)}</div>
${linesTable(invoice.lines)}
${ratesTable(invoice.totalsByRate, invoice.totals)}
<p>Do zapłaty: <strong>${formatPLN(invoice.totals.gross)}</strong> (słownie: ${inWordsShort(invoice.totals.gross)})</p>
${exemptNote}
<footer>${esc(PRINT.footer)}</footer>
</body></html>`;
}
