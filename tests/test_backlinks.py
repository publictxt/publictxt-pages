"""
test_backlinks.py — sync's `linked_from:`: which links count, how they resolve.
The golden snapshot shows it over example/txt; these pin the edges.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from sync_content import backlinks, outbound_links   # noqa: E402
from tests.test_folder_index import FLAG, synced      # noqa: E402


class OutboundTest(unittest.TestCase):
    def test_links_and_embeds_count_code_and_urls_dont(self):
        body = ("[a](b.md) ![](c.md#x) [d](<e f.md>) [g](g%20h.md)\n"
                "`[no](code.md)` [web](https://x.org/y.md) [img](p.png)\n")
        self.assertEqual([t[0] for t in outbound_links(body, "n/p.md")],
                         ["n/b.md", "n/c.md", "n/e f.md", "n/g h.md"])

    def test_relative_then_root_as_hugo(self):
        self.assertEqual(outbound_links("[x](../a.md) [y](/b/c.md)", "n/p.md"),
                         [["a.md", "../a.md"], ["b/c.md"]])


class BacklinksTest(unittest.TestCase):
    def test_resolves_case_folded_skips_self_and_missing(self):
        links = {"A.md": [["b.md"], ["A.md"], ["gone.md"]],
                 "n/b.md": [["n/a.md", "A.md"]],
                 "c.md": [["n/B.md"]]}
        self.assertEqual(backlinks(links), {"A.md": ["n/b.md"], "n/b.md": ["c.md"]})


class SyncTest(unittest.TestCase):
    def test_written_and_folder_note_targets(self):
        out, _ = synced({"a.md": "[d](D/D.md) [b](b.md) [b again](b.md)\n",
                         "b.md": "[a](a.md)\n",
                         "D/D.md": FLAG + "[up](../b.md)\n"})
        self.assertIn('linked_from:\n  - "D/_index.md"\n  - "a.md"\n---', out["b.md"])
        self.assertIn('linked_from:\n  - "a.md"\n---', out["D/_index.md"])

    def test_source_key_is_dropped(self):
        out, _ = synced({"a.md": '---\nlinked_from:\n  - "x.md"\n---\nhi\n'})
        self.assertNotIn("linked_from", out["a.md"])


if __name__ == "__main__":
    unittest.main()
