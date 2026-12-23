// Multi-select chip facets for list.js and search.js, so the lists and search
// read the URL and match pages alike. A value is included, excluded or
// neither — as a facet's `states` allow; includes match `all` or `any`, as its
// `modes` allow, excludes match none.
//   ?tag=a&tag=b&tag-match=any&tag-not=c
// `-match` is written only off the facet's default, modes[0] — so a URL
// without it means whatever the config's default is now. Likewise a list's
// default filter (`filter:`, chipFacets().write).

export const STATES = ["include", "exclude"];
export const MODES = ["all", "any"];

// What config can't change, per key. `key` is the URL param and Pagefind filter
// (traps.md); `item` the index.json field; `limit` chips before "more" and find (chipPicker). Lists
// only: `shared` shows values every listed page has. From chip-facets.html,
// not here: `missing`, the value of a page with none (a source: this repo's
// own pages), and `group`, the section the facet sits in ("community").
// `copy` — "forked" or "mirrored" — has no `missing`: this repo's own pages
// are no copy, so they carry no value. In Pagefind they carry `unset`,
// "none" (a page lacking a filter drops out of searches on it), never a chip.
// Optional: `values`, for a facet that isn't one index.json field; `order`, its
// chips' (else by count, byChipOrder); `name`, a value as shown (else `prefix` + it);
// `status`, a word before it in the status line; `atLeast`, how many values make a choice worth showing.
//
// Ratings: a page has one, so includes are any-of. In the sort's order,
// unrated between 3 and 2 (UNRATED, sorts.js). A source's rating is a fork's or
// a mirror's; this repo's own pages have none, not even "unrated".
const UNRATED_VALUE = "unrated";   // = pagefind-keys.html's
const RATING = {
  prefix: "", atLeast: 2, order: ["5", "4", "3", UNRATED_VALUE, "2", "1"],
  name: (v) => v === UNRATED_VALUE ? "Unrated" : "★" + v,
};
const ratingValue = (r) => [r ? String(r) : UNRATED_VALUE];
const BUILTIN = {
  rating: { ...RATING, values: (it) => ratingValue(it.rating) },
  collection: { item: "collections", prefix: "", shared: true },
  category: { item: "categories", prefix: "" },
  tag: { item: "tags", prefix: "#", limit: 20 },
  source: { item: "source", prefix: "", atLeast: 2 },
  copy: { item: "copy", prefix: "" },
  "source-rating": { ...RATING, status: "source ", values: (it) => it.source ? ratingValue(it.sourceRating) : [] },
};

// A page's values for facet `d` (a def): index.json holds a list, one value
// or nothing — then `missing`, if the facet has one.
export const facetValues = (d, item) => d.values ? d.values(item)
  : [].concat(item[d.item] ?? d.missing ?? []).filter(Boolean);

// A value of facet `d` as its chip and the status line show it.
export const valueName = (d, v) => d.name ? d.name(v) : d.prefix + v;

// Compares [value, count] pairs into facet `d`'s chip order.
export const byChipOrder = (d) => d.order
  ? (a, b) => d.order.indexOf(a[0]) - d.order.indexOf(b[0])
  : (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]);

// The chip facets from config — @params' chipFacets (chip-facets.html: order,
// label, states, match → `modes`), passed in so this module stays Hugo-free. `defs` in display order;
// the rest handle every facet at once, keyed on a caller's state object.
export function chipFacets(config) {
  const allowed = (all, want) => { const ok = (want || []).filter((v) => all.includes(v)); return ok.length ? ok : all; };
  const defs = config.filter((c) => c.key in BUILTIN)
    .map((c) => ({ ...BUILTIN[c.key], ...c, states: allowed(STATES, c.states), modes: allowed(MODES, c.match) }));
  const keys = defs.map((d) => d.key);
  const read = (p = new URLSearchParams()) => Object.fromEntries(defs.map((d) => [d.key, readFacet(p, d.key, d.states, d.modes)]));
  const same = (a, b) => keys.every((k) => sameFacet(a[k], b[k]));
  const inURL = (p) => keys.some((k) => [k, k + "-not", k + "-match"].some((n) => p.has(n)));
  return {
    defs, keys, read, same,
    // A list's default filter `d` (list.js, data-filter) holds while the URL
    // has no chip-facet param; with one, the URL is the whole chip state. So
    // at `d`, write nothing; cleared off `d`, write an empty `<key>-not=`.
    readOr: (p, d) => inURL(p) ? read(p) : d,
    write: (p, s, d) => {
      if (d && same(s, d)) return;
      keys.forEach((k) => writeFacet(p, s[k]));
      if (d && !inURL(p)) p.set((keys.find((k) => isSet(d[k])) ?? keys[0]) + "-not", "");
    },
    clear: (s) => keys.forEach((k) => clearFacet(s[k])),
    anySet: (s) => keys.some((k) => isSet(s[k])),
    describe: (s) => defs.flatMap((d) => describe(s[d.key], (v) => valueName(d, v)).map((part) => (d.status || "") + part)),
  };
}

// Collections hidden by default (params.hiddenCollections): excluded in
// chip state `s`, a list's or search's default — so Reset returns to it and
// the excluded chip brings them back. Not one the default includes; nothing
// where the collection facet can't exclude. Returns `s`.
export function hideByDefault(s, hidden) {
  const f = s.collection;
  if (f?.states.includes("exclude")) for (const h of hidden) if (!f.inc.has(h)) f.exc.add(h);
  return s;
}

const sameSet = (a, b) => a.size === b.size && [...a].every((v) => b.has(v));
const sameFacet = (a, b) => a.match === b.match && sameSet(a.inc, b.inc) && sameSet(a.exc, b.exc);

// Config beats the URL: a part the facet's `states` or `modes` don't allow is
// dropped, not left filtering where no chip can clear it.
export function readFacet(p, key, states = STATES, modes = MODES) {
  const match = p.get(key + "-match");
  const values = (k, s) => new Set(states.includes(s) ? p.getAll(k).filter(Boolean) : []);
  return {
    key, states, modes,
    inc: values(key, "include"),
    exc: values(key + "-not", "exclude"),
    match: modes.includes(match) ? match : modes[0],
  };
}

export function writeFacet(p, f) {
  for (const v of f.inc) p.append(f.key, v);
  for (const v of f.exc) p.append(f.key + "-not", v);
  if (f.match !== f.modes[0]) p.set(f.key + "-match", f.match);
}

export const isSet = (f) => f.inc.size > 0 || f.exc.size > 0;
export function clearFacet(f) {
  f.inc.clear(); f.exc.clear(); f.match = f.modes[0];
}

// Facet chip press. Body: set → off, off → the facet's first state. ✕ (both
// states allowed): excluded → off, else excluded. Never passes through the
// opposite filter on the way to off.
export function press(f, v, x = false) {
  const was = chipState(f, v);
  const next = x ? (was === "exclude" ? "" : "exclude") : (was ? "" : f.states[0]);
  f.inc.delete(v); f.exc.delete(v);
  if (next) (next === "include" ? f.inc : f.exc).add(v);
}
// Card tag click: include or not, never exclude. Only where `include` is allowed.
export function toggleInclude(f, v) {
  f.exc.delete(v);
  if (f.inc.has(v)) f.inc.delete(v); else f.inc.add(v);
}

// An `any` facet's chips count without its own includes: picking one adds
// pages. An `all` facet's narrow, so the result set counts them.
export const addsPages = (f) => f.match === "any" && f.inc.size > 0;

// A page's values against the facet; `ownIncludes` false for addsPages counts.
export function matches(f, values, ownIncludes = true) {
  if (values.some((v) => f.exc.has(v))) return false;
  if (!ownIncludes || !f.inc.size) return true;
  return f.match === "any" ? values.some((v) => f.inc.has(v)) : [...f.inc].every((v) => values.includes(v));
}

// The same as Pagefind conditions, for its compound `all: [...]`.
export function pagefindConditions(f, ownIncludes = true) {
  const out = [];
  if (ownIncludes && f.inc.size) out.push({ [f.key]: f.match === "any" ? { any: [...f.inc] } : [...f.inc] });
  if (f.exc.size) out.push({ [f.key]: { none: [...f.exc] } });
  return out;
}

// Status line parts: "#a or #b", "not #c".
export function describe(f, name = (v) => v) {
  const inc = [...f.inc].map(name).join(f.match === "any" ? " or " : " · ");
  return [inc, ...[...f.exc].map((v) => "not " + name(v))].filter(Boolean);
}

export const chipState = (f, v) => f.inc.has(v) ? "include" : f.exc.has(v) ? "exclude" : "";

// A filter chip for facet `f`: a body button and, with both states allowed,
// a ✕ that excludes (main.css shows it on set chips, else on hover / focus).
// `onPress(x)` after press(). Excluded chips drop the count — always 0.
export function filterChip(f, v, label, count, onPress) {
  const on = chipState(f, v);
  const withX = f.states.length > 1;
  const wrap = document.createElement("span");
  wrap.className = "chip filter-chip" + (on === "include" ? " active" : on === "exclude" ? " excluded" : "")
    + (count === 0 && on !== "exclude" ? " empty" : "");
  const button = (cls, x) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.addEventListener("click", () => { press(f, v, x); onPress(); });
    wrap.append(b);
    return b;
  };
  const body = button("chip-body", false);
  body.append(label);
  body.setAttribute("aria-pressed", String(withX ? on === "include" : on !== ""));
  if (on === "exclude") body.setAttribute("aria-label", "not " + label);
  else {
    const n = document.createElement("span");
    n.className = "count";
    n.textContent = count;
    body.append(n);
  }
  body.title = on ? "Click to clear" : "Click to " + f.states[0] + (withX ? "; ✕ to exclude" : "");
  if (withX) {
    const x = button("chip-x", true);
    x.textContent = "✕";
    x.setAttribute("aria-pressed", String(on === "exclude"));
    x.setAttribute("aria-label", (on === "exclude" ? "Stop excluding " : "Exclude ") + label);
    x.title = on === "exclude" ? "Stop excluding" : "Exclude";
  }
  return wrap;
}

// "match all" / "match any" beside a facet's heading, once two values are
// included — before then the mode changes nothing — and both modes allowed.
// Else null.
export function matchToggle(f, onChange) {
  if (f.inc.size < 2 || f.modes.length < 2) return null;
  const other = f.modes.find((m) => m !== f.match);
  const b = document.createElement("button");
  b.type = "button";
  b.className = "match-toggle";
  b.textContent = "match " + f.match;
  b.title = `Pages with ${f.match} of the selected; click for ${other}`;
  b.addEventListener("click", () => { f.match = other; onChange(); });
  return b;
}

// Which of a facet's values get a chip. `names` in chip order, `picked` the set
// ones: always shown, last if they'd otherwise be cut. `text` finds in every name
// (any part, any case, a leading # ignored); without it, the first `limit`
// unless `all`. `hits`: how many `names` gave, before `picked`.
export function shownValues(names, picked, { limit, all = false, text = "" } = {}) {
  const want = text.trim().replace(/^#/, "").toLowerCase();
  const cut = want ? names.filter((n) => n.toLowerCase().includes(want))
    : all || !limit ? names : names.slice(0, limit);
  return { shown: [...cut, ...picked.filter((v) => !cut.includes(v))], hits: cut.length, finding: want !== "" };
}

// Facet `d`'s chips, for lists and search alike: past `d.limit` they fold behind
// "+N more", and a magnifier button opens a box that finds among them all.
// Place `button` in the section's heading, `box` and `row` in its body, then
// draw() on each render. Typing and "more" redraw only the chips, so the box
// keeps focus; its text is no filter, so it isn't in the URL.
export function chipPicker(d) {
  const label = d.label.toLowerCase();
  const row = document.createElement("div");
  row.className = "chip-row";
  const box = document.createElement("input");
  box.type = "search";
  box.className = "facet-find";
  box.placeholder = `Find ${label}…`;
  box.autocomplete = "off";
  box.setAttribute("aria-label", "Find " + label);
  box.hidden = true;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "facet-find-toggle";
  button.title = "Find " + label;
  button.setAttribute("aria-label", "Find " + label);
  button.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="6.5" cy="6.5" r="4.5"/><path d="M10 10l4.5 4.5"/></svg>`;
  let all = false;
  let names = [], picked = [], chip;

  function redraw() {
    const { shown, hits, finding } = shownValues(names, picked, { limit: d.limit, all, text: box.value });
    row.replaceChildren(...shown.map(chip));
    if (finding && !hits) {
      const none = document.createElement("span");
      none.className = "muted facet-none";
      none.textContent = `No ${label} match`;
      row.prepend(none);
    }
    if (finding || !d.limit || names.length <= d.limit) return;
    const more = document.createElement("button");
    more.type = "button";
    more.className = "chip filter-chip more";
    more.textContent = all ? "fewer " + label : `+${names.length - d.limit} more`;
    more.addEventListener("click", () => { all = !all; redraw(); });
    row.append(more);
  }
  function show(open) {
    box.hidden = !open;
    box.value = "";
    button.setAttribute("aria-expanded", String(open));
  }
  show(false);
  button.addEventListener("click", (e) => {
    e.preventDefault();   // in a <summary>: don't shut the section
    show(box.hidden);
    redraw();
    if (!box.hidden) box.focus();
  });
  box.addEventListener("input", redraw);
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    show(false); redraw(); button.focus();
  });

  return {
    row, box, button,
    // `values` in chip order, `f` the facet's state, `makeChip(value)` its chip.
    draw(values, f, makeChip) {
      names = values; chip = makeChip;
      picked = [...f.inc, ...f.exc].filter((v) => v !== d.unset);
      button.hidden = !d.limit || names.length <= d.limit;
      redraw();
    },
    // Reset: shut and empty the box; the next draw() shows it.
    reset: () => show(false),
  };
}

// ---- name ---------------------------------------------------------------
// Lists only (Pagefind filters match whole values). Is each word of `text` part
// of the page's title or file name, in any case and order? NFC: a name from
// macOS can spell é as two characters.
export function matchesName(item, text) {
  const fold = (s) => s.normalize("NFC").toLowerCase();
  const name = fold(`${item.title || ""}\n${item.file || ""}`);
  return fold(text).split(/\s+/).filter(Boolean).every((w) => name.includes(w));
}

// The Name filter's text box. `onChange(text)` once typing pauses, and at once
// when Esc clears it. set(text) fills it without onChange.
const NAME_TYPING_MS = 150;
export function nameFilter(onChange) {
  const box = document.createElement("input");
  box.type = "search";
  box.className = "facet-find name-filter";
  box.placeholder = "Name contains…";
  box.title = "Part of a title or file name";
  box.autocomplete = "off";
  box.setAttribute("aria-label", "Filter by title or file name");
  let timer;
  const set = (text) => { clearTimeout(timer); box.value = text; };
  box.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => onChange(box.value.trim()), NAME_TYPING_MS);
  });
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !box.value) return;
    e.preventDefault();
    set(""); onChange("");
  });
  return { box, set };
}

// ---- filter sections --------------------------------------------------
// Each filter section (rating, tag, …) is a <details> the reader can shut,
// remembered per browser for lists and search alike. Storage can throw or be
// empty; then every section starts open. Read lazily: tests have no storage.
const SHUT_KEY = "facets-shut";
let shutKeys;
function shut() {
  if (!shutKeys) {
    try { shutKeys = new Set(JSON.parse(localStorage.getItem(SHUT_KEY)) || []); } catch { shutKeys = new Set(); }
  }
  return shutKeys;
}

// Opens or shuts `details` as remembered for `key`, and remembers its toggles.
export function rememberFold(details, key) {
  details.open = !shut().has(key);
  details.addEventListener("toggle", () => {
    if (details.open) shut().delete(key); else shut().add(key);
    try { localStorage.setItem(SHUT_KEY, JSON.stringify([...shut()])); } catch { /* this page only, then */ }
  });
}

// Reset, for the Filters box's title line (lists and search). The caller shows
// it while a filter is off its default; `onReset` clears them all.
export function resetButton(onReset) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn-ghost list-reset";
  b.textContent = "Reset";
  b.hidden = true;
  b.addEventListener("click", (e) => { e.preventDefault(); onReset(); });   // in a <summary>: don't shut the box
  return b;
}

// What goes after a section's label: a badge of how many values are picked
// (main.css shows it only while shut), then the match toggle. In a <summary>,
// a button's click would also shut the section, so the toggle's doesn't.
export function foldHint(picked, toggle) {
  const out = [];
  if (picked) {
    const badge = document.createElement("span");
    badge.className = "facet-badge";
    badge.textContent = picked;
    badge.title = `${picked} selected`;
    out.push(badge);
  }
  if (toggle) {
    toggle.addEventListener("click", (e) => e.preventDefault());
    out.push(toggle);
  }
  return out;
}
