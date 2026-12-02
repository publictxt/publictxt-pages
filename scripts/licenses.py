"""
licenses.py — a `license:` value -> (name, url), for the footer and
<link rel="license"> (layouts/_partials/license.html).

A value is one of:
  * a Creative Commons SPDX id — `CC-BY-SA-4.0`, `CC-BY-NC-ND-4.0`, `CC0-1.0`
    (any case): its usual name and its deed's URL;
  * a URL: itself, named for its licence when it is a CC deed's, else by itself;
  * anything else ("MIT", "All rights reserved"): a name with no URL.
"" -> ("", ""): no licence stated.
"""

import re

CC_ID_RE = re.compile(r"^CC-(BY(?:-(?:NC|ND|SA))*)-(\d\.\d)$", re.IGNORECASE)
CC0_ID_RE = re.compile(r"^CC0-1\.0$", re.IGNORECASE)
CC_URL_RE = re.compile(r"^https?://creativecommons\.org/licenses/(by(?:-(?:nc|nd|sa))*)/(\d\.\d)/?(?:[?#].*)?$",
                       re.IGNORECASE)
CC0_URL_RE = re.compile(r"^https?://creativecommons\.org/publicdomain/zero/1\.0/?(?:[?#].*)?$", re.IGNORECASE)
CC0 = ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/")


def cc(terms: str, version: str) -> tuple[str, str]:
    return f"CC {terms.upper()} {version}", f"https://creativecommons.org/licenses/{terms.lower()}/{version}/"


def resolve(value: str) -> tuple[str, str]:
    """(name, url) for a `license:` value; url "" when not known."""
    value = value.strip()
    if m := CC_ID_RE.match(value):
        return cc(*m.groups())
    if CC0_ID_RE.match(value):
        return CC0
    if re.match(r"^https?://", value, re.IGNORECASE):
        if m := CC_URL_RE.match(value):
            return cc(*m.groups())[0], value
        return (CC0[0] if CC0_URL_RE.match(value) else value), value
    return value, ""
