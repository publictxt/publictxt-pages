"""
test_site.py — the golden test's content through Hugo; the page index
(index.json, what every browse list renders) compared with
tests/golden/index.json — and rendered HTML where a template, not the
index, is the case (dataview lists). Skipped without `hugo` on PATH.

Builds in build/test/ (gitignored), mounting it in place of build/content, in
the development environment so index.json isn't fingerprinted. Refresh with
test_golden.py, after it (its refresh drops index.json):

  GOLDEN_UPDATE=1 python -m unittest tests.test_golden tests.test_site
"""

import json
import os
import re
import shutil
import subprocess
import unittest

from .test_golden import GOLDEN, ROOT, build

HUGO = shutil.which("hugo")
WORK = ROOT / "build" / "test"
INDEX = GOLDEN / "index.json"
EDIT_URL = "https://github.com/example/txt/edit/main"
# Lists replace whole in a config overlay: this swaps build/content for WORK.
MOUNTS = """[module]
  [[module.mounts]]
    source = "build/test/content"
    target = "content"
  [[module.mounts]]
    source = "site-content"
    target = "content"
"""


def canonical(data) -> str:
    return json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


@unittest.skipUnless(HUGO, "hugo not on PATH")
class SiteIndexTest(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        shutil.rmtree(WORK, ignore_errors=True)
        build(WORK)
        (WORK / "mounts.toml").write_text(MOUNTS, encoding="utf-8")
        configs = ["hugo.toml", "build/test/site.toml", "build/test/mounts.toml"]
        hugo = subprocess.run(
            [HUGO, "--environment", "development", "--config", ",".join(configs),
             "--destination", "build/test/public"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "HUGO_PARAMS_EDITURL": EDIT_URL})   # as the deploy workflow sets it
        if hugo.returncode:
            raise RuntimeError("hugo failed:\n" + hugo.stdout + hugo.stderr)
        cls.public = WORK / "public"
        cls.index = canonical(json.loads((cls.public / "index.json").read_text(encoding="utf-8")))
        if os.environ.get("GOLDEN_UPDATE"):
            INDEX.write_text(cls.index, encoding="utf-8", newline="\n")

    def test_same_index(self):
        self.assertTrue(INDEX.is_file(), "no snapshot yet — run with GOLDEN_UPDATE=1")
        self.assertEqual(INDEX.read_text(encoding="utf-8").replace("\r\n", "\n"), self.index)

    def test_index_text_is_plain(self):
        """index.json carries plain text (cards.js escapes it): no HTML entities left in summaries."""
        items = json.loads(self.index)
        self.assertEqual([it["url"] for it in items if re.search(r"&[a-z]+;|&#\d+;", it.get("summary", ""))], [])
        self.assertTrue(any("->" in it.get("summary", "") for it in items), "fixture lost its ->")

    def test_note_embed(self):
        """notes/embeds.md: a standalone `![](…/Search.md)` embeds; inline, a link; videos and audio keep their <p>."""
        html = (self.public / "notes" / "embeds" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<div class="embed" data-pagefind-ignore="all">', html)
        self.assertIn('<a class="embed-title" href="/wiki/site/search/">Search</a>', html)
        self.assertIn("issue #42", html)
        self.assertIn('Inline, <a href="/notes/sample/">sample</a> is just a link.', html)
        self.assertIn('<p><iframe class="video"', html)
        self.assertIn('<p><audio class="audio" controls preload="metadata" src="/media/silence.wav" aria-label="A moment of silence"></audio></p>', html)
        self.assertIn('<img src="/notes/pipeline.png" alt="The build: sync, Hugo, Pagefind">', html)

    def test_image_beside_post(self):
        """A pasted image beside a post, Obsidian's `%20` name: its section's file."""
        html = (self.public / "blog" / "2026" / "20260925-attachments-beside-the-note---no-post-folders"
                / "index.html").read_text(encoding="utf-8")
        self.assertIn('<img src="/blog/2026/Pasted%20image%2020260925101500.png" alt="A pasted image">', html)
        self.assertTrue((self.public / "blog" / "2026" / "Pasted image 20260925101500.png").is_file())

    def test_spaced_note_link(self):
        """blog/_index.md: a link to a note with spaces in its name, `<…>` or `%20`, reaches it."""
        html = (self.public / "blog" / "index.html").read_text(encoding="utf-8")
        page = "/blog/2026/20260925-attachments-beside-the-note---no-post-folders/"
        self.assertIn(f'<a href="{page}">attachments</a>, or <a href="{page}">escaped</a>', html)

    def test_folder_note_link(self):
        """notes/_index.md: a link to a note flagged `is-folder-index` reaches its folder's page."""
        html = (self.public / "notes" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="/notes/design-notes/">Design notes</a> is a folder note', html)
        self.assertIn("An Obsidian folder note", self.html("notes", "design-notes"))

    def test_fork_source(self):
        """A fork names its source, linked to the follow's page, with a link back; a local one has none."""
        page = self.html("wiki", "federated-wikis")
        chips = ('<a class="chip" href="/follows/ann-notes/">ann-notes</a>\n<a class="chip chip-link" href="'
                 'https://github.com/example/notes/blob/85f3c01ab408f962ce6ba605e40c96f606e381f9/wiki/Federated%20wikis.md"')
        self.assertEqual(page.count(chips), 2, "header and page meta")
        self.assertIn('<span class="muted">Forked from</span>', page)
        local = self.html("notes", "forked-from-a-local-vault")
        self.assertIn('<a class="chip" href="/follows/laptop-vault/">laptop-vault</a>', local)
        self.assertNotIn("↗ original", local)
        self.assertNotIn("Forked from", self.html("follows", "ann-notes"), "a follow is this repo's own page")

    def test_mirror_source(self):
        """A mirror names its source as a fork does, but says "From": the page is the source's, as written there."""
        page = self.html("community", "ann-notes", "wiki", "plain-text-tools")
        chips = ('<a class="chip" href="/follows/ann-notes/">ann-notes</a>\n<a class="chip chip-link" href="'
                 'https://github.com/example/notes/blob/85f3c01ab408f962ce6ba605e40c96f606e381f9/wiki/Plain%20text%20tools.md"')
        self.assertEqual(page.count(chips), 2, "header and page meta")
        self.assertIn('<span class="muted">From</span>', page)
        self.assertNotIn('<span class="muted">Forked from</span>', page)
        self.assertIn('data-source="ann-notes"', page)
        self.assertIn('data-source-rating="4"', page)
        self.assertIn('aria-label="Rated 5 of 5"', page, "its own rating is its author's")
        self.assertIn('<span class="muted">mirrored</span> <time class="muted"', page)
        self.assertIn("<dt>Mirrored</dt>", page)
        self.assertIn('data-arrived="mirrored"', page)

    def test_source_filter(self):
        """Every indexed page carries a Pagefind source — a fork's, else own-source.html's;
        index.json only a fork's. Search has the Community block, apart from Filters."""
        self.assertIn('data-source="ann-notes"', self.html("wiki", "federated-wikis"))
        self.assertIn('data-source="this repo"', self.html("follows", "ann-notes"))
        self.assertIn('data-source="this repo"', self.html("notes"))
        sources = {it["url"]: it["source"] for it in json.loads(self.index) if "source" in it}
        self.assertEqual(sources, {"/wiki/federated-wikis/": "ann-notes",
                                   "/community/ann-notes/wiki/plain-text-tools/": "ann-notes",
                                   "/notes/forked-from-a-local-vault/": "laptop-vault"})
        ratings = {it["url"]: it["sourceRating"] for it in json.loads(self.index) if "sourceRating" in it}
        self.assertEqual(ratings, {"/wiki/federated-wikis/": 4, "/community/ann-notes/wiki/plain-text-tools/": 4}, "a follow's rating; not on the follow itself")
        self.assertIn('data-source-rating="4"', self.html("wiki", "federated-wikis"))
        self.assertIn('data-source-rating="unrated"', self.html("notes", "forked-from-a-local-vault"))
        self.assertIn('data-source-rating="none"', self.html("follows", "ann-notes"))
        # Sort keys: own pages above any source, unrated forks mid-scale (OWN_SOURCE, UNRATED in sorts.js).
        self.assertIn('data-source-rating-sort="6"', self.html("follows", "ann-notes"))
        self.assertIn('data-source-rating-sort="4"', self.html("wiki", "federated-wikis"))
        self.assertIn('data-source-rating-sort="2.5"', self.html("notes", "forked-from-a-local-vault"))
        self.assertIn('aria-label="Source rated 4 of 5"', self.html("wiki", "federated-wikis"))
        search = self.html("search")
        block = re.search(r'<details class="search-filters fold" id="search-community".*?</details>\s*</div>\s*</details>', search, re.S)
        self.assertIsNotNone(block, "no Community block")
        self.assertIn('id="filter-source-group" data-facet="source"', block[0])
        self.assertEqual(search.count('id="filter-source-group"'), 1)
        self.assertIn('id="filter-source-rating-group" data-facet="source-rating"', block[0])
        self.assertIn('id="filter-copy-group" data-facet="copy"', block[0])

    def test_license(self):
        """[params.license] (the example's site.toml): a footer link and a head <link>, on every page."""
        url = "https://creativecommons.org/licenses/by-sa/4.0/"
        for page in (self.html(), self.html("notes", "sample"), self.html("tags")):
            self.assertIn(f'<link rel="license" href="{url}">', page)
            self.assertIn(f'Content: <a href="{url}" rel="license noopener external">CC BY-SA 4.0</a>', page)

    def test_footer_edit_link(self):
        """The footer keeps its edit link after the licence; none on a generated index (no source_path)."""
        page = self.html("notes", "sample")
        edit = f'<a href="{EDIT_URL}/notes/sample.md" rel="noopener external">Improve this page</a>'
        self.assertIn(edit, page)
        self.assertLess(page.index("CC BY-SA 4.0</a>"), page.index(edit))
        self.assertIn(f'{EDIT_URL}/community/ann-notes/wiki/Plain%20text%20tools.md"',
                      self.html("community", "ann-notes", "wiki", "plain-text-tools"))
        self.assertNotIn("Improve this page", self.html("tags"))

    def test_mirror_license(self):
        """A mirror shows its source's licence (its follow's CC BY 4.0), not the site's."""
        page = self.html("community", "ann-notes", "wiki", "plain-text-tools")
        url = "https://creativecommons.org/licenses/by/4.0/"
        self.assertIn(f'<link rel="license" href="{url}">', page)
        self.assertIn(f'Content: <a href="{url}" rel="license noopener external">CC BY 4.0</a>', page)
        self.assertNotIn("by-sa", page)
        self.assertIn("/by-sa/", self.html("wiki", "federated-wikis"), "a fork: the site's")

    def test_pagefind_keys_on_every_page(self):
        """build.py's key check on Hugo's output: a filter on some pages only fails the build there."""
        from build import body_pages, key_problems
        pages = body_pages(self.public)
        self.assertTrue(pages)
        self.assertEqual(key_problems(pages), [])

    def test_copy_filter(self):
        """A fork is copy "forked", a mirror "mirrored", dated or not; this repo's own pages none in
        index.json, and "none" in Pagefind, which drops a page lacking a filter from searches on it."""
        self.assertIn('data-copy="forked"', self.html("wiki", "federated-wikis"))
        self.assertIn('data-copy="mirrored"', self.html("community", "ann-notes", "wiki", "plain-text-tools"))
        own = self.html("follows", "ann-notes")
        self.assertIn('data-copy="none"', own)
        self.assertIn("copy[data-copy]", own)
        copies = {it["url"]: it["copy"] for it in json.loads(self.index) if "copy" in it}
        self.assertEqual(copies, {"/wiki/federated-wikis/": "forked",
                                  "/community/ann-notes/wiki/plain-text-tools/": "mirrored",
                                  "/notes/forked-from-a-local-vault/": "forked"})

    def test_follow_page(self):
        """A follow shows its repo, the rating as the source's (the page itself unrated), and its mirrors and forks."""
        page = self.html("follows", "ann-notes")
        self.assertIn('href="https://github.com/example/notes" rel="noopener external" target="_blank">↗ github.com/example/notes</a>', page)
        self.assertIn('aria-label="Source rated 4 of 5"', page)
        self.assertNotIn('aria-label="Rated 4 of 5"', page)
        self.assertIn('data-rating="unrated"', page)
        for kind, copy in (("Mirrored pages", "mirrored"), ("Forked pages", "forked")):
            self.assertIn(f'<dt>{kind}</dt>\n    <dd><a href="/search/?source=ann-notes&amp;copy={copy}">1 page</a>', page)
        local = self.html("follows", "laptop-vault")
        self.assertIn('<span class="muted">local repository</span>', local)
        self.assertNotIn("Source rated", local)
        self.assertNotIn("rating", next(it for it in json.loads(self.index) if it["url"] == "/follows/ann-notes/"))

    def test_forked_date(self):
        """A fork dated only by this repo's history shows "forked"; one with its own date, and own pages, don't."""
        fork = self.html("wiki", "federated-wikis")
        self.assertIn('<span class="muted">forked</span> <time class="muted"', fork)
        self.assertIn("<dt>Forked</dt>", fork)
        self.assertIn('data-arrived="forked"', fork)
        for page in (self.html("notes", "forked-from-a-local-vault"), self.html("notes", "sample")):
            self.assertNotIn('<span class="muted">forked</span>', page)
            self.assertIn("<dt>Created</dt>", page)
        arrived = {it["url"]: it["arrived"] for it in json.loads(self.index) if it.get("arrived")}
        self.assertEqual(arrived, {"/wiki/federated-wikis/": "forked", "/community/ann-notes/wiki/plain-text-tools/": "mirrored"})

    def test_hidden_collections(self):
        """params.hiddenCollections (community): out of the no-JS lists, but for the collection's own."""
        mirror = 'href="/community/ann-notes/wiki/plain-text-tools/"'
        self.assertNotIn(mirror, self.html())
        self.assertIn(mirror, self.html("community"))
        self.assertIn(mirror, self.html("community", "ann-notes"))
        self.assertIn('href="/notes/forked-from-a-local-vault/"', self.html("notes"), "a fork in this repo's own folder shows")

    def test_dataview_tag_list(self):
        """notes/tag-lists.md: `LIST FROM #site` + `LIMIT 2` of 6; a TABLE query stays code."""
        html = (self.public / "notes" / "tag-lists" / "index.html").read_text(encoding="utf-8")
        # From the list to the second block.
        block = re.search(r'<div class="dataview" data-pagefind-ignore="all">(.*?)TABLE rating', html, re.S)
        self.assertIsNotNone(block, "no dataview list")
        self.assertIn('data-scope-kind="tag" data-scope-value="site"', block[1])
        self.assertIn('data-limit="2"', block[1])
        self.assertEqual(block[1].count("<li>"), 2)
        self.assertIn("All 6 pages tagged #site", block[1])
        self.assertRegex(html, r"<pre[^>]*>.*TABLE rating FROM #site", "unsupported query not left as code")

    def test_nested_tags_are_separate_terms(self):
        """notes/nested-tags.md: `nesting/…` only, so `nesting` by ancestry — Hugo nests
        a `/` term under its parent and then misreads the parent, so sync flattens it (hashtags.py)."""
        cloud = self.html("tags")
        for path, name in [("nesting", "nesting"), ("nesting--front-matter", "nesting/front-matter"),
                           ("nesting--inline", "nesting/inline")]:
            self.assertRegex(cloud, rf'href="/tags/{path}/"[^>]*>#{name}<span class="count">1<')
        self.assertIn("<title>nesting/inline", self.html("tags", "nesting--inline"))
        self.assertIn('href="/notes/nested-tags/"', self.html("tags", "nesting"))
        page = self.html("notes", "nested-tags")
        self.assertIn('href="/tags/nesting--inline/"', page)
        self.assertIn('data-scope-kind="tag" data-scope-value="nesting/front-matter"', page)

    # The folder tree's markup is read here, and only here (tree/row.html).
    def html(self, *path):
        return (self.public.joinpath(*path) / "index.html").read_text(encoding="utf-8")

    @staticmethod
    def rows(tree, state):
        """hrefs of a tree's folder rows that are `on` (the page's path) or `open` (any opened), in order."""
        li = r'<li class="tree-dir on-path">' if state == "on" else r'<li class="tree-dir[^"]*">'
        return re.findall(li + r'<details open><summary class="tree-row">[^\n]*?href="([^"]+)"', tree)

    @staticmethod
    def current(tree):
        return re.findall(r'<li class="tree-page current"><a href="([^"]+)" aria-current="page">', tree)

    def test_wiki_tree(self):
        """A wiki page: the folder tree, not the timeline — open along its path, the page marked."""
        html = self.html("wiki", "site", "lists", "browse-lists")
        tree = re.search(r'<details class="timeline fold tree".*?</nav>', html, re.S)
        self.assertIsNotNone(tree, "no folder tree")
        self.assertNotIn("data-page-timeline", html)
        tree = tree[0]
        self.assertEqual(self.rows(tree, "on"), ["/wiki/site/", "/wiki/site/lists/"])
        self.assertEqual(self.rows(tree, "open"), ["/wiki/site/", "/wiki/site/lists/"], "only the path open")
        self.assertEqual(self.current(tree), ["/wiki/site/lists/browse-lists/"])
        # Shut folders keep their pages, and counts.
        self.assertIn('<a href="/wiki/pipeline/dates/">Dates</a>', tree)
        self.assertIn('href="/wiki/projects/">Projects</a><span class="count">4</span>', tree)

    def test_community_tree(self):
        """The community folder, outside treeSections: a mirror gets its tree, the folder its contents."""
        html = self.html("community", "ann-notes", "wiki", "plain-text-tools")
        tree = re.search(r'<details class="timeline fold tree".*?</nav>', html, re.S)
        self.assertIsNotNone(tree, "no community tree")
        self.assertNotIn("data-page-timeline", html)
        self.assertIn('<span class="side-heading">Community tree</span>', tree[0])
        self.assertEqual(self.rows(tree[0], "on"), ["/community/ann-notes/", "/community/ann-notes/wiki/"])
        self.assertEqual(self.current(tree[0]), ["/community/ann-notes/wiki/plain-text-tools/"])
        top = re.search(r'<details class="tree contents fold" open>.*?</nav>', self.html("community"), re.S)
        self.assertIsNotNone(top, "no community contents")
        self.assertEqual(self.rows(top[0], "open"), ["/community/ann-notes/"])

    def test_timeline_outside_tree_sections(self):
        """A page outside params.treeSections keeps its timeline."""
        html = self.html("notes", "sample")
        self.assertIn("data-page-timeline", html)
        self.assertNotIn('class="timeline fold tree"', html)

    def test_section_tree(self):
        """A tree section's folder: its subtree after the index body — outside Pagefind's — first level open."""
        html = self.html("wiki", "site")
        tree = re.search(r'<details class="tree contents fold" open>.*?</nav>', html, re.S)
        self.assertIsNotNone(tree, "no section tree")
        body = re.search(r'<div class="prose" data-pagefind-body>.*?</div>', html, re.S)
        self.assertLess(body.end(), tree.start(), "tree inside the indexed body")
        tree = tree[0]
        self.assertEqual(self.rows(tree, "open"), ["/wiki/site/lists/"])
        self.assertEqual(self.rows(tree, "on") + self.current(tree), [], "nothing marked")
        self.assertIn('<a href="/wiki/site/search/">Search</a>', tree)
        self.assertNotIn("/wiki/pipeline/", tree, "another folder's pages")
        # /wiki/: the whole tree, one level open.
        top = re.search(r'<details class="tree contents fold" open>.*?</nav>', self.html("wiki"), re.S)[0]
        self.assertEqual(self.rows(top, "open"), ["/wiki/pipeline/", "/wiki/projects/", "/wiki/site/"])
        self.assertIn('href="/wiki/projects/publictxt/"', top)

    def test_folder_labels_keep_their_case(self):
        """A folder's label is its name as cased (wiki/Projects/PublicTxt/), in breadcrumbs and the tree."""
        html = self.html("wiki", "projects", "publictxt")
        self.assertIn('<li aria-current="page">PublicTxt</li>', html)
        self.assertIn('href="/wiki/projects/publictxt/">PublicTxt</a>', self.html("wiki"))
        self.assertIn('<a href="/blog/2023/">2023</a>', self.html("blog", "2023", "12"), "date folder humanized")

    def test_section_tree_only_with_subfolders(self):
        """A flat tree-section folder, and a section outside treeSections: no tree."""
        self.assertNotIn('class="tree contents', self.html("wiki", "site", "lists"))
        self.assertNotIn('class="tree contents', self.html("notes"))

    # A timeline section's contents (timeline/content.html).
    @staticmethod
    def contents(html):
        found = re.search(r'<details class="contents tl-contents fold" open>.*?</nav>', html, re.S)
        return found[0] if found else None

    def test_section_timeline(self):
        """A timeline section: its list by year and month, with titles, after the index body, the newest open."""
        html = self.html("blog")
        tl = self.contents(html)
        self.assertIsNotNone(tl, "no section timeline")
        body = re.search(r'<div class="prose" data-pagefind-body>.*?</div>', html, re.S)
        self.assertLess(body.end(), html.index(tl), "timeline inside the indexed body")
        self.assertIn('<summary><span class="tl-node" aria-hidden="true"></span><h2', tl, "heading node: the rail's root")
        # Years newest first, with counts; each label links to the list below at that date.
        self.assertEqual(re.findall(r'href="/blog/\?year=(\d{4})"[^\n]*\n.*?<span class="count">(\d+)</span>', tl, re.S),
                         [("2026", "3"), ("2024", "1"), ("2023", "2")])
        self.assertIn('href="/blog/?year=2026&month=09"', tl)
        # Only the newest year, and its newest month, open.
        self.assertEqual(re.findall(r'<li class="tl-(year|month)"><details open>', tl), ["year", "month"])
        # Titles newest first, each after its day, shown once per day.
        dec = tl[tl.index("month=12"):]
        self.assertRegex(dec, r'<span class="tl-day" aria-hidden="true">17</span><a href="[^"]+" title="17 Dec 2023">')
        self.assertEqual(dec.count(">17</span>"), 1, "a day shown twice")
        self.assertLess(tl.index("A post with full front matter"), tl.index("Choosing Hugo"))
        self.assertNotIn("tl-bar", tl, "month bars: the counts are enough")
        self.assertNotIn("tl-spark", tl, "sparklines: the counts are enough")

    def test_section_timeline_only_across_months(self):
        """One month's folder, and sections outside timelineSections: no timeline in their content."""
        self.assertIsNone(self.contents(self.html("blog", "2023")), "one month: repeats the list")
        self.assertIsNone(self.contents(self.html("wiki")))
        self.assertIsNone(self.contents(self.html("notes")))

if __name__ == "__main__":
    unittest.main()
