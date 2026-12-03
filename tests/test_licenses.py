"""
test_licenses.py — licenses.resolve: a `license:` value -> (name, url).
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from licenses import resolve  # noqa: E402

BY_SA = "https://creativecommons.org/licenses/by-sa/4.0/"


class ResolveTest(unittest.TestCase):
    def test_cc_ids(self):
        self.assertEqual(resolve("CC-BY-SA-4.0"), ("CC BY-SA 4.0", BY_SA))
        self.assertEqual(resolve(" cc-by-nc-nd-4.0 "),
                         ("CC BY-NC-ND 4.0", "https://creativecommons.org/licenses/by-nc-nd/4.0/"))
        self.assertEqual(resolve("CC-BY-3.0"), ("CC BY 3.0", "https://creativecommons.org/licenses/by/3.0/"))
        self.assertEqual(resolve("CC0-1.0"), ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"))

    def test_urls(self):
        self.assertEqual(resolve(BY_SA), ("CC BY-SA 4.0", BY_SA))
        self.assertEqual(resolve("http://creativecommons.org/licenses/by/4.0"),
                         ("CC BY 4.0", "http://creativecommons.org/licenses/by/4.0"), "the URL as written")
        zero = "https://creativecommons.org/publicdomain/zero/1.0/"
        self.assertEqual(resolve(zero), ("CC0 1.0", zero))
        mit = "https://opensource.org/license/mit"
        self.assertEqual(resolve(mit), (mit, mit))

    def test_free_text_and_none(self):
        self.assertEqual(resolve("All rights reserved"), ("All rights reserved", ""))
        self.assertEqual(resolve("CC-BY-3.0-US"), ("CC-BY-3.0-US", ""), "ported: not guessed")
        self.assertEqual(resolve(""), ("", ""))


if __name__ == "__main__":
    unittest.main()
