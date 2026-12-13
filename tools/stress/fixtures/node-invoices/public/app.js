// Interfejs: proste widoki sterowane fragmentem adresu (#/faktury, #/faktura/5, ...). Bez bibliotek.
const view = document.getElementById("view");

const fmt = (v) => {
  const sign = v < 0 ? "-" : "";
  const [i, f] = Math.abs(v).toFixed(2).split(".");
  return `${sign}${i.replace(/\B(?=(\d{3})+(?!\d))/g, " ")},${f} zł`;
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const STATUS_PL = { issued: "wystawiona", sent: "wysłana", paid: "zapłacona", cancelled: "anulowana" };

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "content-type": "application/json" }, ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data.details || [data.error]).join("; "));
  return data;
}

async function invoicesView() {
  const list = await api("/api/invoices");
  view.innerHTML = `
    <h2>Faktury</h2>
    <table>
      <thead><tr><th>Numer</th><th>Nabywca</th><th>Data</th><th>Stan</th><th class="num">Brutto</th><th class="num">Do zapłaty</th></tr></thead>
      <tbody>${list.map((i) => `
        <tr>
          <td><a href="#/faktura/${i.id}">${esc(i.number)}</a></td>
          <td>${esc(i.buyer)}</td><td>${i.issueDate}</td>
          <td><span class="status ${i.status}">${STATUS_PL[i.status]}</span></td>
          <td class="num">${fmt(i.gross)}</td><td class="num">${fmt(i.outstanding)}</td>
        </tr>`).join("") || `<tr><td colspan="6">Brak faktur.</td></tr>`}
      </tbody>
    </table>`;
}

async function invoiceView(id) {
  const inv = await api(`/api/invoices/${id}`);
  view.innerHTML = `
    <h2>Faktura ${esc(inv.number)} <span class="status ${inv.status}">${STATUS_PL[inv.status]}</span></h2>
    <p>Nabywca: <strong>${esc(inv.buyer.name)}</strong>, NIP ${esc(inv.buyer.nip)}<br>
       Data wystawienia: ${inv.issueDate}, termin płatności: ${inv.dueDate}</p>
    <table>
      <thead><tr><th>Lp.</th><th>Nazwa</th><th class="num">Ilość</th><th>J.m.</th><th class="num">Cena netto</th><th class="num">Wartość netto</th><th>VAT</th></tr></thead>
      <tbody>${inv.lines.map((l) => `
        <tr><td>${l.no}</td><td>${esc(l.name)}</td><td class="num">${l.quantity}</td><td>${esc(l.unit)}</td>
            <td class="num">${fmt(l.unitPrice)}</td><td class="num">${fmt(l.net)}</td><td>${l.vatRate === "zw" ? "zw" : l.vatRate + "%"}</td></tr>`).join("")}
      </tbody>
    </table>
    <h3>Podsumowanie według stawek</h3>
    <table>
      <thead><tr><th>Stawka</th><th class="num">Netto</th><th class="num">VAT</th><th class="num">Brutto</th></tr></thead>
      <tbody>${inv.totalsByRate.map((r) => `<tr><td>${r.vatRate}</td><td class="num">${fmt(r.net)}</td><td class="num">${fmt(r.vat)}</td><td class="num">${fmt(r.gross)}</td></tr>`).join("")}
        <tr><th>Razem</th><th class="num">${fmt(inv.totals.net)}</th><th class="num">${fmt(inv.totals.vat)}</th><th class="num">${fmt(inv.totals.gross)}</th></tr>
      </tbody>
    </table>
    <p><a href="/api/invoices/${inv.id}/print" target="_blank">Drukuj</a></p>
    <p>Zapłacono: ${fmt(inv.paid)}, do zapłaty: <strong>${fmt(inv.outstanding)}</strong></p>
    <div id="actions">
      ${inv.status === "issued" ? `<button data-act="send">Oznacz jako wysłaną</button><button data-act="cancel">Anuluj</button>` : ""}
      ${["issued", "sent"].includes(inv.status) && inv.outstanding > 0 ? `<button data-act="pay">Dodaj wpłatę</button>` : ""}
    </div>
    <p id="msg" class="error"></p>`;
  view.querySelector("#actions").addEventListener("click", async (e) => {
    const act = e.target.dataset.act;
    if (!act) return;
    try {
      if (act === "send") await api(`/api/invoices/${id}/send`, { method: "POST" });
      if (act === "cancel") await api(`/api/invoices/${id}/cancel`, { method: "POST", body: JSON.stringify({ reason: prompt("Powód anulowania:") }) });
      if (act === "pay") await api(`/api/invoices/${id}/payments`, { method: "POST", body: JSON.stringify({ amount: Number(prompt("Kwota wpłaty:", inv.outstanding)) }) });
      invoiceView(id);
    } catch (err) {
      view.querySelector("#msg").textContent = err.message;
    }
  });
}

async function newInvoiceView() {
  const [customers, products] = await Promise.all([api("/api/customers"), api("/api/products?active=true")]);
  const productOptions = products.map((p) => `<option value="${p.id}">${esc(p.name)} (${fmt(p.price)}, ${p.vatRate})</option>`).join("");
  view.innerHTML = `
    <h2>Nowa faktura</h2>
    <form id="f">
      <label>Nabywca <select name="customerId">${customers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></label>
      <label>Data wystawienia <input type="date" name="issueDate"></label>
      <div id="lines"></div>
      <button type="button" id="add">Dodaj pozycję</button>
      <button type="submit">Wystaw</button>
      <p id="msg" class="error"></p>
    </form>`;
  const lines = view.querySelector("#lines");
  const addLine = () => lines.insertAdjacentHTML("beforeend", `<p class="line"><select name="productId">${productOptions}</select> × <input name="quantity" type="number" min="1" value="1"></p>`);
  addLine();
  view.querySelector("#add").onclick = addLine;
  view.querySelector("#f").onsubmit = async (e) => {
    e.preventDefault();
    const form = e.target;
    const items = [...lines.querySelectorAll(".line")].map((p) => ({ productId: Number(p.querySelector("select").value), quantity: Number(p.querySelector("input").value) }));
    const body = { customerId: Number(form.customerId.value), items };
    if (form.issueDate.value) body.issueDate = form.issueDate.value;
    try {
      const inv = await api("/api/invoices", { method: "POST", body: JSON.stringify(body) });
      location.hash = `#/faktura/${inv.id}`;
    } catch (err) {
      view.querySelector("#msg").textContent = err.message;
    }
  };
}

async function customersView() {
  const list = await api("/api/customers");
  view.innerHTML = `<h2>Klienci</h2><table><thead><tr><th>Nazwa</th><th>NIP</th><th>Miasto</th><th class="num">Termin</th></tr></thead>
    <tbody>${list.map((c) => `<tr><td>${esc(c.name)}</td><td>${c.nip}</td><td>${esc(c.city)}</td><td class="num">${c.paymentDays} dni</td></tr>`).join("")}</tbody></table>`;
}

async function productsView() {
  const list = await api("/api/products");
  view.innerHTML = `<h2>Produkty</h2><table><thead><tr><th>SKU</th><th>Nazwa</th><th class="num">Cena netto</th><th>VAT</th><th>Aktywny</th></tr></thead>
    <tbody>${list.map((p) => `<tr><td>${esc(p.sku)}</td><td>${esc(p.name)}</td><td class="num">${fmt(p.price)}</td><td>${p.vatRate}</td><td>${p.active ? "tak" : "nie"}</td></tr>`).join("")}</tbody></table>`;
}

async function reportsView() {
  const now = new Date();
  const year = String(now.getUTCFullYear());
  const month = String(now.getUTCMonth() + 1).padStart(2, "0");
  const [sales, late] = await Promise.all([api(`/api/reports/sales?year=${year}&month=${month}`), api("/api/reports/overdue")]);
  view.innerHTML = `
    <h2>Rejestr sprzedaży ${month}/${year}</h2>
    <p>Faktur: ${sales.rows.length}, brutto razem: ${fmt(sales.totals.gross)} — <a href="/api/reports/sales?year=${year}&month=${month}&format=csv">pobierz CSV</a></p>
    <h2>Po terminie</h2>
    <table><thead><tr><th>Numer</th><th>Nabywca</th><th>Termin</th><th class="num">Dni</th><th class="num">Saldo</th></tr></thead>
    <tbody>${late.map((r) => `<tr><td>${esc(r.number)}</td><td>${esc(r.buyer)}</td><td>${r.dueDate}</td><td class="num">${r.daysLate}</td><td class="num">${fmt(r.outstanding)}</td></tr>`).join("") || `<tr><td colspan="5">Brak.</td></tr>`}</tbody></table>`;
}

const ROUTES = [
  [/^#\/faktura\/(\d+)$/, (m) => invoiceView(Number(m[1]))],
  [/^#\/nowa$/, newInvoiceView],
  [/^#\/klienci$/, customersView],
  [/^#\/produkty$/, productsView],
  [/^#\/raporty$/, reportsView],
  [/.*/, invoicesView],
];

async function render() {
  const hash = location.hash || "#/faktury";
  for (const [re, fn] of ROUTES) {
    const m = re.exec(hash);
    if (m) {
      try {
        await fn(m);
      } catch (err) {
        view.innerHTML = `<p class="error">${esc(err.message)}</p>`;
      }
      return;
    }
  }
}

window.addEventListener("hashchange", render);
render();
