// Offline frontend regression for GBP electricity rates. Runs with Node built-ins only:
// node tests/test_frontend_gbp.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const registrations = new Map();
const customElements = {
  get: name => registrations.get(name),
  define: (name, cls) => registrations.set(name, cls),
};
const sourcePath = "custom_components/drive_energy_doc/frontend/drive-energy-doc-panel.js";
const source = fs.readFileSync(sourcePath, "utf8");
const en = JSON.parse(fs.readFileSync("custom_components/drive_energy_doc/frontend/i18n/en.json", "utf8"));
assert.equal(en["Aktueller Strompreis"], "Current electricity rate", "English locale has the requested current-rate label");
vm.runInNewContext(source, {
  HTMLElement: class {}, customElements, URL, location: { origin: "https://example.invalid" },
}, { filename: sourcePath });
const Panel = customElements.get("drive-energy-doc-panel");
assert.ok(Panel, "panel custom element was registered");

function panel(currency = "GBP") {
  const p = Object.create(Panel.prototype);
  p._hass = { config: { currency } };
  p._locale = "en-GB";
  p._dict = en;
  p._menu = () => {};
  p._pvHide = () => {};
  p._loadCols = id => {
    p._colVeh = id;
    p._hide = [];
    p._co = null;
    p._cw = {};
  };
  p._loadCols("synthetic");
  return p;
}

const gbp = panel("GBP");
assert.equal(gbp._priceValue(0.075, "kWh"), 7.5, "GBP electricity price is displayed in pence");
assert.equal(gbp._priceValue(0, "kWh"), 0, "zero GBP price is not treated as missing");
assert.equal(gbp._priceValue(-0.05, "kWh"), -5, "negative GBP rate keeps its sign");
assert.equal(gbp._priceValue(1.25, "l"), 1.25, "fuel price remains in pounds per litre");
assert.equal(gbp._priceValue(1.25, "item"), 1.25, "extras remain in home currency");
assert.equal(gbp._priceLabel("kWh"), "p/kWh");

const eur = panel("EUR");
assert.equal(eur._priceValue(0.075, "kWh"), 0.075, "non-GBP electricity rates are not rescaled");
assert.equal(eur._priceLabel("kWh"), "€/kWh");

const MISSING = Symbol("missing");
function renderSummary(value, currency = "GBP", entries = [], opts = {}) {
  const p = panel(currency);
  p.shadowRoot = { querySelector: () => null, innerHTML: "" };
  p.setAttribute = () => {};
  const vehicle = {
    id: "synthetic", name: "Synthetic EV", type: "", energy: opts.energy || "electric", unit: opts.unit || "kWh", phev: !!opts.phev,
    units: opts.units || { sys: "metric", dist: "km", vol: "l" },
    entries,
    summary: { avg_consumption: 0, cost_12m: 0, count: 0, status: "idle", correction: {} },
  };
  if (value !== MISSING) vehicle.current_electric_price = value;
  p._data = [vehicle];
  p._colVeh = "synthetic";
  p._hide = [];
  p._co = null;
  p._cw = {};
  p._render0();
  return { panel: p, vehicle, markup: p.shadowRoot.innerHTML };
}

const charge = { id: "charge-1", kind: "charge", energy: "electric", ts: 1795900000, ts_start: 1795899100,
  quantity: 20, unit_price: 0.075, total: 1.50, quantity_source: "calculated", station: "Home" };
const { panel: chargePanel, markup: currentMarkup } = renderSummary(0.075, "GBP", [charge]);
assert.match(currentMarkup, /7\.50\s+p\/kWh/, "current rate markup shows 7.50 p/kWh");
assert.match(currentMarkup, /Current electricity rate/, "English current-rate label is present");
assert.match(currentMarkup, /data-punit="p\/kWh"/, "historical EV price cell is labelled in p/kWh");
assert.match(currentMarkup, /data-c="price"[^>]*>7\.50/, "historical EV price displays 7.50 p/kWh");
assert.match(currentMarkup, /data-c="total"[^>]*>£1\.50/, "historical total remains £1.50");
const changedTariff = renderSummary(0.365099, "GBP", [charge]).markup;
assert.match(changedTariff, /36\.51\s+p\/kWh/);
assert.match(changedTariff, /data-c="price"[^>]*>7\.50/);
assert.match(changedTariff, /data-c="total"[^>]*>£1\.50/);
assert.match(renderSummary(0).markup, /0\.00\s+p\/kWh/, "zero current rate is shown");
assert.match(renderSummary(-0.05).markup, /-5\.00\s+p\/kWh/, "negative current rate is signed");
assert.match(renderSummary(null).markup, /<b>–<\/b><span>Current electricity rate<\/span>/, "unavailable rate renders a dash");

const missingMarkup = renderSummary(MISSING).markup;
assert.doesNotMatch(missingMarkup, /Current electricity rate/, "missing current rate field is omitted");

const mixed = renderSummary(MISSING, "GBP", [
  { ...charge, id: "fuel-1", energy: "fuel", quantity: 40, unit_price: 1.5, total: 60 },
  { ...charge, id: "phev-ev-1", quantity: 20, unit_price: 0.075, total: 1.5 },
  { ...charge, id: "extra-1", kind: "extra", unit: "item", item: "Wiper", quantity: 1, unit_price: 2.5, total: 2.5 },
  { ...charge, id: "extra-blank-1", kind: "extra", unit: "", item: "Misc", quantity: 1, unit_price: 3, total: 3 },
], { phev: true, energy: "fuel", unit: "l" }).markup;
assert.match(mixed, /p\/kWh · £\/l/, "mixed fuel/electric PHEV header distinguishes both rates");
assert.match(mixed, /data-punit="p\/kWh"[^>]*>7\.50/, "PHEV electric history uses p/kWh");
assert.match(mixed, /data-punit="£\/l"[^>]*>1\.500/, "PHEV fuel price stays in pounds per litre");
assert.match(mixed, /data-punit="£\/item"[^>]*>2\.500/, "accessory price stays in pounds per item");
const blankExtraRow = mixed.match(/<tr data-id="extra-blank-1"[\s\S]*?<\/tr>/)?.[0] || "";
assert.ok(blankExtraRow, "blank-unit accessory remains rendered");
assert.match(blankExtraRow, /data-punit="£"/, "blank-unit accessory keeps its home-currency label");
assert.match(blankExtraRow, /data-c="price"[^>]*>3\.000<span class="rate-unit"> £/, "blank-unit accessory amount is not electricity-scaled");

const warningMarkup = renderSummary(MISSING, "GBP", [
  { ...charge, warn: { price: { k: "calc", q: 20, p: 0.075, calc: 1.5, t: 1.4 } } },
]).markup;
assert.match(warningMarkup, /20\.00 × 0\.075 £\/kWh = 1\.50 £ ≠ 1\.40 £/, "price warning arithmetic keeps major-unit rate and currency totals dimensionally consistent");

const usFuelView = renderSummary(MISSING, "GBP", [
  { ...charge, id: "us-fuel", kind: "charge", energy: "fuel", quantity: 40, unit_price: 1.5, total: 60 },
], { energy: "fuel", unit: "l", units: { sys: "us", dist: "mi", vol: "gal", cons: "mpg", mpg_l: 2.352145833 } });
assert.match(usFuelView.markup, /data-punit="£\/gal"[^>]*>5\.678/, "US-gallon price is converted from GBP per litre to GBP per gallon");
usFuelView.panel._printOnlyHtml = true;
const printedFuel = usFuelView.panel._print(usFuelView.vehicle);
assert.match(printedFuel, /<th class="n">£\/gal<\/th>/);
assert.match(printedFuel, /<td class="n">5\.678<\/td>/);
chargePanel._printOnlyHtml = true;
const printedCharge = chargePanel._print(chargePanel._data[0]);
assert.match(printedCharge, /<th class="n">p\/kWh<\/th>/);
assert.match(printedCharge, /<td class="n">7\.50<\/td><td class="n">£1\.50<\/td>/);

const aggregate = chargePanel._aggHtml(chargePanel._data[0], [charge], "month");
assert.match(aggregate, /p\/kWh/, "aggregate rate header uses p/kWh");
assert.match(aggregate, />7\.50<\/td>/, "aggregate EV rate is 7.50 p/kWh");
assert.match(aggregate, />£1\.50<\/td>/, "aggregate total remains £1.50");
const live = chargePanel._liveRowHtml({ ts_start: 1795899100, unit_price: 0.075, total: 1.5,
  est_quantity: 20, level_from: 20, level_to: 40, provisional: true }, chargePanel._data[0], "kWh", ["price", "total", "qty"]);
assert.match(live, /data-c="price"[^>]*>7\.50/, "live charging rate displays 7.50 p/kWh");
assert.match(live, /data-c="total"[^>]*>£1\.50/, "live charging total remains £1.50");
assert.match(renderSummary(MISSING, "GBP", [{ ...charge, id: "free", total: 0 }]).markup, /data-c="total"[^>]*>£0\.00/, "free charging total remains visible as £0.00");
assert.match(renderSummary(MISSING, "GBP", [{ ...charge, id: "credit", unit_price: -0.05, total: -1 }]).markup, /data-c="total"[^>]*>-£1\.00/, "negative charging amount remains visible as a signed credit");
assert.equal(gbp._editPriceLabel("kWh"), "£/kWh", "editing keeps major-unit price and £/kWh label");
assert.match(renderSummary(0.075, "EUR").markup, /0\.075\s+€\/kWh/, "non-GBP current rate stays in its major unit");

console.log("PASS: GBP p/kWh current, historical, live, mixed fuel/PHEV, aggregate, and editing labels");
console.log("PASS: zero, negative, missing, unavailable, accessory, and non-GBP formatting");
