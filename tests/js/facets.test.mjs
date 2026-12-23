// facets.js and sorts.js: the URL spelling shared links depend on, chip
// presses, lists (matches) agreeing with search (pagefindConditions), ratings.
// Run: node --test "tests/js/*.test.mjs"   (Node 22+, which reads these .js files as ES
// modules without a package.json; no packages)
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addsPages, byChipOrder, chipFacets, describe, facetValues, hideByDefault, matches, matchesName, pagefindConditions, press, readFacet, shownValues, toggleInclude,
  writeFacet,
} from "../../assets/js/facets.js";
import { normaliseSort, parseSort, sortLabel, pinsUnder, sortsFor, stickyFirst, SORTS } from "../../assets/js/sorts.js";

const qs = (s) => new URLSearchParams(s);
const url = (f) => { const p = new URLSearchParams(); writeFacet(p, f); return p.toString(); };
const facet = (s = "", states, modes) => readFacet(qs(s), "tag", states, modes);

// ---- URL ----------------------------------------------------------------

test("URL round trip: includes, excludes, match", () => {
  const s = "tag=a&tag=b&tag-not=c&tag-match=any";
  const f = facet(s);
  assert.deepEqual([...f.inc], ["a", "b"]);
  assert.deepEqual([...f.exc], ["c"]);
  assert.equal(f.match, "any");
  assert.equal(url(f), s);
});

test("-match is left out at the facet's default, modes[0]", () => {
  assert.equal(url(facet("tag=a&tag-match=all")), "tag=a");
  assert.equal(url(facet("tag=a", undefined, ["any", "all"])), "tag=a");
  assert.equal(url(facet("tag=a&tag-match=all", undefined, ["any", "all"])), "tag=a&tag-match=all");
});

test("config beats the URL: disallowed states and modes are dropped", () => {
  const f = facet("tag=a&tag-not=b&tag-match=all", ["include"], ["any"]);
  assert.deepEqual([...f.exc], []);   // no ✕ to clear it, so never set
  assert.equal(f.match, "any");
  assert.equal(facet("tag=a&tag-match=nonsense").match, "all");
  assert.deepEqual([...facet("tag=&tag=a").inc], ["a"]);
});

test("chipFacets: config order, unknown keys dropped, defaults filled", () => {
  const c = chipFacets([
    { key: "tag", label: "Tags" },
    { key: "bogus" },
    { key: "collection", label: "Collection", states: ["include", "nope"], match: ["any"] },
  ]);
  assert.deepEqual(c.keys, ["tag", "collection"]);
  const [tag, col] = c.defs;
  assert.deepEqual([tag.states, tag.modes, tag.prefix, tag.item], [["include", "exclude"], ["all", "any"], "#", "tags"]);
  assert.deepEqual([col.states, col.modes, col.shared], [["include"], ["any"], true]);

  const s = c.read(qs("tag=a&collection=blog&collection-not=wiki"));
  assert.deepEqual([...s.collection.exc], []);   // collection can't exclude here
  assert.ok(c.anySet(s));
  assert.deepEqual(c.describe(s), ["#a", "blog"]);
  const p = new URLSearchParams(); c.write(p, s);
  assert.equal(p.toString(), "tag=a&collection=blog");
  c.clear(s);
  assert.ok(!c.anySet(s));
});

test("source: one value a page, `missing` for this repo's own; grouped apart", () => {
  // As chip-facets.html appends it.
  const c = chipFacets([{ key: "tag" }, { key: "source", label: "Source", match: ["any"], group: "community", missing: "this repo" }]);
  const [tag, source] = c.defs;
  assert.deepEqual([source.item, source.group, source.modes], ["source", "community", ["any"]]);
  assert.deepEqual(facetValues(source, { source: "ann" }), ["ann"]);
  assert.deepEqual(facetValues(source, {}), ["this repo"]);
  assert.deepEqual(facetValues(tag, {}), []);
  assert.deepEqual(facetValues(tag, { tags: ["a", "", "b"] }), ["a", "b"]);

  const s = c.read(qs("source=ann&source=bob&source-not=this+repo"));
  assert.ok(matches(s.source, facetValues(source, { source: "bob" })));
  assert.ok(!matches(s.source, facetValues(source, {})));
  assert.deepEqual(pagefindConditions(s.source), [{ source: { any: ["ann", "bob"] } }, { source: { none: ["this repo"] } }]);
  assert.deepEqual(c.describe(s), ["ann or bob", "not this repo"]);
});

test("copy: forked or mirrored, nothing for this repo's own pages", () => {
  // As chip-facets.html appends it: no `missing`.
  const c = chipFacets([{ key: "copy", label: "Copy", match: ["any"], group: "community" }]);
  const [copy] = c.defs;
  assert.deepEqual([copy.item, copy.group, copy.modes], ["copy", "community", ["any"]]);
  assert.deepEqual(facetValues(copy, { copy: "mirrored" }), ["mirrored"]);
  assert.deepEqual(facetValues(copy, {}), []);

  const inc = c.read(qs("copy=forked"));
  assert.ok(matches(inc.copy, facetValues(copy, { copy: "forked" })));
  assert.ok(!matches(inc.copy, facetValues(copy, { copy: "mirrored" })));
  assert.ok(!matches(inc.copy, facetValues(copy, {})), "own pages are no copy");
  const exc = c.read(qs("copy-not=mirrored"));
  assert.ok(matches(exc.copy, facetValues(copy, {})), "own pages stay");
  assert.ok(!matches(exc.copy, facetValues(copy, { copy: "mirrored" })));
  assert.deepEqual(pagefindConditions(exc.copy), [{ copy: { none: ["mirrored"] } }]);
});

test("hidden collections: excluded in the default, so shown as a chip and reset to", () => {
  const c = chipFacets([{ key: "tag" }, { key: "collection", match: ["any"] }]);
  const d = () => hideByDefault(c.read(qs("tag-not=journal")), ["community"]);
  assert.deepEqual([...d().collection.exc], ["community"]);
  const write = (s) => { const p = qs(""); c.write(p, s, d()); return p.toString(); };
  assert.equal(write(d()), "", "the default: a bare URL");
  // Another filter on top: the URL carries the exclude too.
  const s = d(); s.tag.inc.add("a");
  assert.equal(write(s), "tag=a&tag-not=journal&collection-not=community");
  // Brought back: the URL says the default no longer holds.
  const shown = d(); shown.collection.exc.clear();
  assert.deepEqual([...c.readOr(qs(write(shown)), d()).collection.exc], []);
  // A default that includes it keeps it; a facet that can't exclude, or isn't there, hides nothing.
  assert.deepEqual([...hideByDefault(c.read(qs("collection=community")), ["community"]).collection.exc], []);
  const noX = chipFacets([{ key: "collection", states: ["include"] }]);
  assert.deepEqual([...hideByDefault(noX.read(), ["community"]).collection.exc], []);
  assert.deepEqual(hideByDefault(chipFacets([{ key: "tag" }]).read(), ["community"]).collection, undefined);
});

test("a list's default filter: holds without chip params, URL replaces it whole", () => {
  const c = chipFacets([{ key: "tag", label: "Tags" }, { key: "collection", label: "Collection" }]);
  const d = () => c.read(qs("tag-not=journal"));
  const write = (s) => { const p = qs(""); c.write(p, s, d()); return p.toString(); };
  // No chip param (others don't count): the default.
  assert.deepEqual([...c.readOr(qs("year=2026"), d()).tag.exc], ["journal"]);
  assert.equal(write(d()), "");
  // Any chip param: exactly the URL's, default dropped.
  const s = c.readOr(qs("collection=blog"), d());
  assert.deepEqual([[...s.tag.exc], [...s.collection.inc]], [[], ["blog"]]);
  assert.equal(write(s), "collection=blog");
  // Cleared off the default: an empty param says so, and reads back clear.
  const cleared = d(); c.clear(cleared);
  assert.equal(write(cleared), "tag-not=");
  assert.ok(!c.anySet(c.readOr(qs(write(cleared)), d())));
  // Added to: written whole.
  const more = d(); more.tag.inc.add("a");
  assert.equal(write(more), "tag=a&tag-not=journal");
  assert.ok(c.same(c.readOr(qs(write(more)), d()), more));
});

// ---- chips --------------------------------------------------------------

test("press: body toggles the first state; ✕ toggles exclude; never via the opposite", () => {
  const f = facet();
  press(f, "a");        assert.ok(f.inc.has("a"));
  press(f, "a");        assert.ok(!f.inc.has("a") && !f.exc.has("a"));
  press(f, "a", true);  assert.ok(f.exc.has("a"));
  press(f, "a");        assert.ok(!f.inc.has("a") && !f.exc.has("a"));   // body clears, doesn't include
  press(f, "a");        press(f, "a", true);
  assert.ok(f.exc.has("a") && !f.inc.has("a"));                          // included -> ✕ -> excluded
  const exOnly = facet("", ["exclude"]);
  press(exOnly, "b");   assert.ok(exOnly.exc.has("b"));
});

test("toggleInclude (card tags) never excludes, and lifts an exclude", () => {
  const f = facet("tag-not=a");
  toggleInclude(f, "a");
  assert.ok(f.inc.has("a") && !f.exc.has("a"));
  toggleInclude(f, "a");
  assert.equal(f.inc.size + f.exc.size, 0);
});

test("shownValues: the first `limit`, or all; picked ones always, once", () => {
  const names = ["blog", "dev/app", "Apple", "zoo"];
  const show = (picked, opts) => shownValues(names, picked, { limit: 2, ...opts }).shown;
  assert.deepEqual(show([]), ["blog", "dev/app"]);
  assert.deepEqual(show(["blog", "zoo"]), ["blog", "dev/app", "zoo"]);
  assert.deepEqual(show(["zoo"], { all: true }), names);
  assert.deepEqual(show([], { limit: undefined }), names);
  assert.deepEqual(show(["gone"]), ["blog", "dev/app", "gone"]);   // a value the list hasn't
});

test("shownValues: text finds past the limit, in any part, any case, # or not", () => {
  const names = ["blog", "dev/app", "Apple", "zoo"];
  const find = (text, picked = []) => shownValues(names, picked, { limit: 1, text });
  assert.deepEqual(find("APP").shown, ["dev/app", "Apple"]);
  assert.deepEqual(find(" #zo").shown, ["zoo"]);
  assert.deepEqual(find("#").shown, ["blog"]);   // nothing to find yet
  assert.deepEqual(find("app", ["zoo"]).shown, ["dev/app", "Apple", "zoo"]);
  assert.deepEqual(find("nope", ["zoo"]), { shown: ["zoo"], hits: 0, finding: true });
});

test("describe: status line parts", () => {
  const hash = (v) => "#" + v;
  assert.deepEqual(describe(facet("tag=a&tag=b&tag-not=c"), hash), ["#a · #b", "not #c"]);
  assert.deepEqual(describe(facet("tag=a&tag=b&tag-match=any"), hash), ["#a or #b"]);
});

test("addsPages: only an `any` facet with includes", () => {
  assert.ok(addsPages(facet("tag=a&tag-match=any")));
  assert.ok(!addsPages(facet("tag=a")));
  assert.ok(!addsPages(facet("tag-match=any")));
});

// ---- lists and search agree ---------------------------------------------

// Pagefind's filter semantics, as documented: a bare array = all of, { any },
// { none }; conditions in `all: [...]` all hold.
function pagefindMatches(conditions, values) {
  return conditions.every((c) => {
    const want = Object.values(c)[0];
    if (Array.isArray(want)) return want.every((v) => values.includes(v));
    if (want.any) return want.any.some((v) => values.includes(v));
    if (want.none) return !want.none.some((v) => values.includes(v));
    throw new Error("unknown condition " + JSON.stringify(c));
  });
}

test("matches() and pagefindConditions() agree on every combination", () => {
  const vals = ["a", "b", "c"];
  const pages = [[], ["a"], ["b"], ["a", "b"], ["c"], ["a", "c"], ["a", "b", "c"]];
  let checked = 0;
  for (let mask = 0; mask < 3 ** vals.length; mask++) {
    const parts = vals.map((v, i) => [v, Math.floor(mask / 3 ** i) % 3]);   // 0 off, 1 include, 2 exclude
    for (const match of ["all", "any"]) {
      const f = facet(parts.map(([v, s]) => (s === 1 ? `tag=${v}` : s === 2 ? `tag-not=${v}` : "")).filter(Boolean)
        .join("&") + `&tag-match=${match}`);
      for (const own of [true, false]) {
        const conds = pagefindConditions(f, own);
        for (const page of pages) {
          assert.equal(matches(f, page, own), pagefindMatches(conds, page),
            `${url(f)} own=${own} page=[${page}]`);
          checked++;
        }
      }
    }
  }
  assert.equal(checked, 27 * 2 * 2 * pages.length);
});

// ---- sorts --------------------------------------------------------------

test("source rating sort: highest first by default; offered only with forks", () => {
  assert.equal(normaliseSort("source-rating desc"), "source-rating");
  assert.deepEqual(parseSort("source-rating asc"), { field: "source-rating", dir: "asc" });
  assert.equal(sortLabel("source-rating"), "Top rated source");
  assert.equal(sortsFor(true), SORTS);
  assert.deepEqual(sortsFor(false).map(([v]) => v).filter((v) => v.includes("source")), []);
});

test("sorts: canonical URL form omits the natural direction", () => {
  assert.equal(normaliseSort(""), "created");
  assert.equal(normaliseSort("created desc"), "created");
  assert.equal(normaliseSort("TITLE"), "title");
  assert.equal(normaliseSort("title desc"), "title desc");
  assert.equal(normaliseSort("rating asc"), "rating asc");
  assert.equal(normaliseSort("bogus"), "created");
  assert.deepEqual(parseSort("title"), { field: "title", dir: "asc" });
  assert.deepEqual(parseSort("updated"), { field: "updated", dir: "desc" });
  assert.equal(sortLabel("created asc"), "Oldest");
});

// ---- rating -------------------------------------------------------------

const RATINGS = chipFacets(["rating", "source-rating"].map((key) => ({ key, states: ["include"], match: ["any"] })));

test("rating: any of the picked, unrated a value; ?rating=4 is 4 alone", () => {
  const [d] = RATINGS.defs;
  const pages = [5, 4, 3, undefined].map((rating) => ({ rating }));
  const picks = (s) => { const f = RATINGS.read(qs(s)).rating; return pages.filter((it) => matches(f, facetValues(d, it))).map((it) => it.rating); };
  assert.deepEqual(picks("rating=4"), [4]);
  assert.deepEqual(picks("rating=5&rating=4"), [5, 4]);
  assert.deepEqual(picks("rating=3&rating=unrated"), [3, undefined]);
  assert.deepEqual(picks("rating-not=4"), [5, 4, 3, undefined]);   // no excludes
});

test("source rating: forks only; this repo's own pages have none, not unrated", () => {
  const d = RATINGS.defs[1];
  assert.deepEqual([{}, { source: "a" }, { source: "b", sourceRating: 4 }].map((it) => facetValues(d, it)), [[], ["unrated"], ["4"]]);
});

test("ratings: chips in the sort's order; the status line names them", () => {
  const counts = [["1", 9], ["unrated", 50], ["5", 1], ["3", 2], ["4", 7]];
  assert.deepEqual(counts.sort(byChipOrder(RATINGS.defs[0])).map(([v]) => v), ["5", "4", "3", "unrated", "1"]);
  assert.deepEqual(RATINGS.describe(RATINGS.read(qs("rating=5&rating=unrated&source-rating=4"))), ["★5 or Unrated", "source ★4"]);
});

test("name: every word, in the title or the file name, any case and order", () => {
  const it = { title: "Choosing a generator", file: "20260915-Hugo-notes.md" };
  for (const s of ["", "  ", "GENER", "hugo-n", "notes 2026", "hugo choosing", it.file]) assert.ok(matchesName(it, s), s);
  for (const s of ["pagefind", "hugo pagefind"]) assert.ok(!matchesName(it, s), s);
  assert.ok(matchesName({ title: "x", file: "cafe\u0301.md" }, "caf\u00e9"));   // macOS spelling
  assert.ok(matchesName({ title: "No file" }, "file"));
  assert.ok(!matchesName({ title: "No file" }, "undefined"));
});

test("stickyFirst: sticky pages first, each part's order kept (sticky-first.html)", () => {
  const items = [{ t: "a" }, { t: "b", sticky: true }, { t: "c" }, { t: "d", sticky: true }];
  assert.deepEqual(stickyFirst(items).map((it) => it.t), ["b", "d", "a", "c"]);
  assert.deepEqual(items.map((it) => it.t), ["a", "b", "c", "d"]);   // not in place
});

test("pinsUnder: the list's default sort, or a newest-first date sort; nothing else", () => {
  assert.equal(pinsUnder("title", "title"), true);
  assert.equal(pinsUnder("created", "title"), true);
  assert.equal(pinsUnder("updated", "title"), true);
  for (const s of ["created asc", "updated asc", "rating", "title desc"]) assert.equal(pinsUnder(s, "title"), false, s);
});
