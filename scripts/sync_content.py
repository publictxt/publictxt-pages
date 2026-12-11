#!/usr/bin/env python3
"""
sync_content.py — copy a PublicTxt/Obsidian repo into Hugo's content dir,
fixing what Hugo can't handle natively. Never modifies the source; wipes dest.

  * A folder's index is `_index.md`, Hugo's name, passed through as written —
    or any note flagged `is-folder-index: true` (an Obsidian folder note,
    `Design notes/Design notes.md`), written as its folder's `_index.md`. Its
    title falls back to its own name; `source_path:` stays its real path; links
    and embeds to it (`.md`, from any page) are rewritten to the `_index.md`.
    Warns and keeps it a page when its folder has an index already.
  * No `title:` -> a `# H1` on the first non-blank line (removed from the
    body), else filename. An H1 further down stays a heading. Site settings
    `params.titleFromHeading = false`: always the filename, the H1 kept.
  * No `created:`/`updated:` -> dates.py ladders; `date:`/`lastmod:` renamed.
    Section indexes take their newest descendant's `updated`.
  * Folder with Markdown but no index -> generated `_index.md`.
  * `#hashtags` linkified and merged into `tags:` (hashtags.py).
  * A nested tag (`dev/app`) -> a term page, `tags/dev--app/_index.md`,
    titled with its name (hashtags.py: Hugo nests terms on `/`).
  * `source_path:` records the source path, for the edit link.
  * A fork (`fork_*` keys) or a mirror (`mirror_*`) gets its source —
    `source_name:`, `source_rating:`, `source_follow:` (the follow's page),
    `source_original:` (a link back), and for a mirror `source_kind: mirror`
    and its licence, `license_name:` / `license_url:` (licenses.py), if stated —
    joined to the repo's `follows/` (sources.py). Computed here, so the same
    keys in the source are dropped. Warns on one whose `fork_remote` or
    `mirror_remote` names no follow.
  * A page in the community folder (`params.communityFolder`, the one
    obsidian-publictxt-remotes mirrors into; at the root, "": in a follow's
    mirror folder) gets `in_community: true` — the `community` collection —
    generated folder indexes too.
  * A `.md` link into a follow's mirror folder that reaches no page (a page
    not mirrored: the remotes plugin writes such links) points at the original
    instead (sources.py page_original), when the follow has a URL.
  * A follow gets `follow_name:` (its name: what forks call their source), and
    its `url:` becomes `follow_url:`, canonical: Hugo reads `url:` as the
    page's own address. Dropped from every other document in `follows/`.
  * A page linked to — a `.md` link or embed, as written in the output, that
    reaches a page written here — gets `linked_from:`, the linking pages'
    content paths, sorted (backlinks). Self-links, links into code, and
    links to pages not on the site don't count.
  * Warns on a page under `bookmarks/` (not `bookmarks/wiki/`) with no
    `bookmark:` URL — only that key makes a bookmark.

Skipped: housekeeping (SKIP_DIRS, *.gitkeep), files named in `params.skipFiles` (by name, in
any folder; hugo.toml's default, which the repo's settings/site.toml replaces), the folders listed in
the repo's settings/site.toml `params.excludeFolders` (whole subtrees, notes and
attachments alike — e.g. settings/Templates), and `publish: off`
pages — and every file of a folder whose Markdown is all unpublished (a
draft's attachments; beside published notes, they stay). Other files are copied
verbatim — except SITE_CONFIG, the repo's site settings: not content, it goes
beside dest as `site.toml`, which build.py overlays on hugo.toml.

Usage: python3 scripts/sync_content.py <source_repo> <dest_content_dir>
"""

import posixpath
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import unquote

from dates import DateResolver, sort_key
from hashtags import linkify, merge_tags, page_tags, term_titles
from licenses import resolve as resolve_license
from sources import (FOLLOWS_DIR, KEYS as SOURCE_KEYS, MIRROR, Follow, Source, mirror_folders,
                     page_original, read_follows, source_of)

SKIP_DIRS = {".git", ".obsidian", ".trash", "_site", "node_modules"}
HUGO_CONFIG = Path(__file__).resolve().parent.parent / "hugo.toml"   # the default params
INDEX_NAMES = {"_index.md"}
FOLDER_INDEX_KEY = "is-folder-index"   # a note to write as its folder's _index.md
TRUE = {"true", "yes", "on", "1"}
SITE_CONFIG = "settings/site.toml"   # in the source repo; -> <dest>/../site.toml
# `publish:` values that keep a page off the site (YAML reads off/no as false).
UNPUBLISHED = {"off", "false", "no", "0"}
BOOKMARK_KEYS = ("bookmark", "bookmarks")

# Fences may carry trailing spaces (`--- `), as editors leave them.
FRONT_MATTER_RE = re.compile(r"^---[ \t]*\r?\n(.*?)^---[ \t]*\r?\n?", re.DOTALL | re.MULTILINE)
# The title H1: on the first non-blank line, CommonMark's way — up to 3 spaces
# of indent (4 is code), a closing `#` run only after a space (`# C#` is "C#").
# `[ \t]`, not `\s`: a lone `#` must not take the next line as its title.
TITLE_H1_RE = re.compile(r"\A(?:[ \t]*\r?\n)*[ ]{0,3}#[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*\r?$", re.MULTILINE)
UPDATED_LINE_RE = re.compile(r"^updated: .*$", re.MULTILINE)
# Legacy keys, renamed in the copy.
LEGACY_KEYS = {"date": "created", "lastmod": "updated"}
# Written by sync from a fork's source (sources.py); never read from the source repo.
COMPUTED_KEYS = ("source_name", "source_rating", "source_follow", "source_original", "source_kind",
                 "license_name", "license_url", "follow_name", "follow_url", "in_community",
                 "linked_from")
IN_COMMUNITY = "in_community: true"   # page-collections.html: the `community` collection


@dataclass
class Stamp:
    created: str
    created_source: str
    updated: str
    updated_authored: bool   # explicit in front matter: never overridden by children


def split_front_matter(text: str) -> tuple[str | None, str]:
    m = FRONT_MATTER_RE.match(text)
    if not m:
        return None, text
    return m.group(1), text[m.end():]


def has_key(fm: str | None, key: str) -> bool:
    return bool(fm) and re.search(rf"^{key}\s*:", fm, re.MULTILINE) is not None


def front_matter_value(fm: str | None, key: str) -> str:
    """The raw scalar value of `key` in the front matter (quotes stripped), or ""."""
    m = re.search(rf"^{key}\s*:\s*(.+?)\s*$", fm or "", re.MULTILINE)
    return m.group(1).strip("\"'") if m else ""


def is_unpublished(text: str) -> bool:
    fm, _ = split_front_matter(text)
    return front_matter_value(fm, "publish").lower() in UNPUBLISHED


def is_folder_index(fm: str | None) -> bool:
    return front_matter_value(fm, FOLDER_INDEX_KEY).lower() in TRUE


# A link or embed destination, `<…>` or bare, in the regions hashtags.py
# protects too: code is left alone, so a link shown as code stays as written.
LINK_DEST_RE = re.compile(
    r"(?P<code>```.*?```|~~~.*?~~~|`[^`\n]*`)"
    r"|(?P<open>!?\[[^\]\n]*\]\()(?P<dest><[^>\n]*>|[^)\s]*)",
    re.DOTALL,
)


def retarget_links(body: str, rel: str, moved: dict[str, str]) -> str:
    """`.md` links and embeds in the page at `rel` that reach a note in `moved`
    (case-folded source path -> its `_index.md` path) point at the index instead,
    the folder part kept as written. Resolved as Hugo's link hook does: relative
    to the page's folder, or from the root with a leading `/`."""
    if not moved:
        return body

    def repl(m: re.Match) -> str:
        dest = m.group("dest")
        if dest is None:
            return m.group(0)
        angled = dest.startswith("<")
        raw = dest[1:-1] if angled else dest
        path, hash_, frag = raw.partition("#")
        if not path.lower().endswith(".md") or "://" in path:
            return m.group(0)
        plain = unquote(path)
        target = (plain.lstrip("/") if plain.startswith("/")
                  else posixpath.normpath(posixpath.join(posixpath.dirname(rel), plain)))
        if target.casefold() not in moved:
            return m.group(0)
        folder = path[:path.rfind("/") + 1]
        new = folder + "_index.md" + hash_ + frag
        return m.group("open") + (f"<{new}>" if angled else new)

    return LINK_DEST_RE.sub(repl, body)


def link_targets(dest: str, rel: str) -> list[str]:
    """Where Hugo's link hook may find an unquoted `.md` link `dest` from the
    page at `rel`: from the root with a leading `/`; else relative to the
    page's folder, then from the root (GetPage's fallback)."""
    if dest.startswith("/"):
        return [posixpath.normpath(dest.lstrip("/"))]
    return [posixpath.normpath(posixpath.join(posixpath.dirname(rel), dest)), posixpath.normpath(dest)]


def link_originals(body: str, rel: str, notes: set[str], mirrors: dict[str, Follow],
                   source: Source | None = None) -> str:
    """`.md` links and embeds in the page at `rel` that reach no note in `notes`
    (case-folded source paths of the site's pages) but land in a mirror folder
    (`mirrors`, sources.mirror_folders) go to the page's original instead:
    a page the remotes plugin didn't mirror. `source`: the page's own, for the
    commit its links were written against. A local follow's are left.
    A path that starts with a mirror folder is from the root, as the plugin
    writes it and Obsidian reads it, even where Hugo would try it relative first.
    An embed becomes a link (there is nothing here to embed), shown as the
    page's name when it shows nothing."""
    if not mirrors:
        return body

    def repl(m: re.Match) -> str:
        dest = m.group("dest")
        if dest is None:
            return m.group(0)
        angled = dest.startswith("<")
        raw = dest[1:-1] if angled else dest
        path = raw.partition("#")[0]
        if not path.lower().endswith(".md") or "://" in path:
            return m.group(0)
        targets = link_targets(unquote(path), rel)
        if any(t.casefold() in notes for t in targets):
            return m.group(0)
        for target in reversed(targets):   # the root first
            folded = target.casefold()
            for folder, follow in mirrors.items():
                if folded.startswith(folder + "/"):
                    url = page_original(follow, target[len(folder) + 1:], source)
                    if not url:
                        return m.group(0)
                    opening = m.group("open")
                    if opening.startswith("!"):
                        opening = f"[{opening[2:-2] or posixpath.basename(target)[:-3]}]("
                    return opening + (f"<{url}>" if angled else url)
        return m.group(0)

    return LINK_DEST_RE.sub(repl, body)


def outbound_links(body: str, rel: str) -> list[list[str]]:
    """The `.md` links and embeds in the page at `rel`, each as link_targets()'
    candidates, in the order Hugo's link hook tries them."""
    out = []
    for m in LINK_DEST_RE.finditer(body):
        dest = m.group("dest")
        if dest is None:
            continue
        raw = dest[1:-1] if dest.startswith("<") else dest
        path = raw.partition("#")[0]
        if path.lower().endswith(".md") and "://" not in path:
            out.append(link_targets(unquote(path), rel))
    return out


def backlinks(links: dict[str, list[list[str]]]) -> dict[str, list[str]]:
    """`links`: each written page's content path -> outbound_links(). Returns
    each linked page -> the pages linking to it, sorted; the first candidate
    that is a written page wins, case-folded as Hugo matches paths."""
    written = {rel.casefold(): rel for rel in links}
    found: dict[str, set[str]] = {}
    for source, candidates in links.items():
        for targets in candidates:
            hit = next((written[t.casefold()] for t in targets if t.casefold() in written), None)
            if hit and hit != source:
                found.setdefault(hit, set()).add(source)
    return {target: sorted(sources) for target, sources in found.items()}


def write_backlinks(dest: Path, found: dict[str, list[str]]) -> None:
    """Append `linked_from:` to each linked page's front matter (normalise_md
    always writes one)."""
    for target, sources in found.items():
        path = dest / target
        text = path.read_text(encoding="utf-8")
        end = text.index("\n---\n", 3)
        lines = "".join(f"\n  - {yaml_str(s)}" for s in sources)
        path.write_text(text[:end] + "\nlinked_from:" + lines + text[end:], encoding="utf-8")


def lacks_bookmark_url(rel: str, fm: str | None, is_index: bool) -> bool:
    """A bookmark page, by location, missing the key that actually makes it one."""
    if is_index or not rel.startswith("bookmarks/") or rel.startswith("bookmarks/wiki/"):
        return False
    return not any(front_matter_value(fm, k) for k in BOOKMARK_KEYS)


def rename_legacy_keys(fm: str | None) -> str | None:
    if not fm:
        return fm
    for old, new in LEGACY_KEYS.items():
        if not has_key(fm, new):
            fm = re.sub(rf"^{old}(\s*:)", rf"{new}\1", fm, count=1, flags=re.MULTILINE)
    return fm


def derive_title(body: str, fallback: str) -> tuple[str, str]:
    """Return (title, body). Uses and removes an H1 only if it is the first non-blank line."""
    if m := TITLE_H1_RE.match(body):
        return m.group(1), body[m.end():].lstrip("\r\n")
    return fallback, body


def drop_keys(fm: str | None, keys: tuple[str, ...]) -> str | None:
    """Front matter without `keys`, each with its indented or list lines."""
    if not fm:
        return fm
    key_re = re.compile(rf"^(?:{'|'.join(keys)})\s*:")
    out, dropping = [], False
    for line in fm.split("\n"):
        if key_re.match(line):
            dropping = True
        elif dropping and line[:1] in (" ", "\t", "-", ""):
            pass
        else:
            dropping = False
            out.append(line)
    return "\n".join(out)


def source_lines(source: Source | None, published: set[str]) -> list[str]:
    """A fork's or a mirror's COMPUTED_KEYS; none for this repo's own page.
    `source_kind:` only on a mirror: a page with a source is a fork unless it
    says otherwise. `license_*:` only on a mirror too: a fork is this author's
    page, under the site's licence (TBD: a fork's source's terms). `published`: the follow pages on the site — a link to any
    other would dangle."""
    if not source:
        return []
    lines = [f"source_name: {yaml_str(source.name)}"]
    if source.rating:
        lines.append(f"source_rating: {source.rating}")
    if source.follow and source.follow.path in published:
        lines.append(f"source_follow: {yaml_str(source.follow.path)}")
    if source.original:
        lines.append(f"source_original: {yaml_str(source.original)}")
    if source.kind == MIRROR:
        lines.append(f"source_kind: {MIRROR}")
        name, url = resolve_license(source.license)
        if name:
            lines.append(f"license_name: {yaml_str(name)}")
        if url:
            lines.append(f"license_url: {yaml_str(url)}")
    return lines


def yaml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def stamp_for(fm: str | None, path: Path, rel: str, resolver: DateResolver) -> Stamp:
    """Resolve a source file's `created` / `updated`, honouring what its front matter says."""
    fm = rename_legacy_keys(fm)
    if created := front_matter_value(fm, "created"):
        created_source = "front-matter"
    else:
        created, created_source = resolver.created(path, rel)
    if updated := front_matter_value(fm, "updated"):
        authored = True
    else:
        updated, authored = resolver.updated(path, rel), False
        # A file can't have changed before it was written; an authored
        # `created` later than the last commit (a scheduled post) wins.
        if sort_key(updated) < sort_key(created):
            updated = created
    return Stamp(created, created_source, updated, authored)


def normalise_md(text: str, rel: str, stamp: Stamp, titles: dict[str, str] | None = None,
                 title_from_heading: bool = True, source: list[str] = (),
                 moved: dict[str, str] | None = None,
                 originals: "Callable[[str], str] | None" = None) -> str:
    """`titles`: collects term_titles() of the page's tags, for write_term_pages().
    `title_from_heading`: params.titleFromHeading — False, the H1 is never the title.
    `source`: the page's computed lines: source_lines(), a follow's `follow_url:`, IN_COMMUNITY.
    `moved`: folder_indexes(), whose links retarget_links() rewrites.
    `originals`: the body with links to pages not mirrored rewritten (link_originals)."""
    fm, body = split_front_matter(text)
    fm = drop_keys(rename_legacy_keys(fm), COMPUTED_KEYS)
    if rel.startswith(FOLLOWS_DIR + "/"):
        fm = drop_keys(fm, ("url",))   # Hugo's key for a page's own URL
    name = Path(rel).name
    stem = Path(rel).stem
    added = []

    if not has_key(fm, "title"):
        fallback = stem.replace("-", " ").replace("_", " ").strip()
        if name in INDEX_NAMES:
            parent = Path(rel).parent.name
            fallback = parent.replace("-", " ") if parent and parent != "." else fallback
        title, body = derive_title(body, fallback) if title_from_heading else (fallback, body)
        added.append(f"title: {yaml_str(title)}")

    if not has_key(fm, "created"):
        added.append(f"created: {stamp.created}")
    if not has_key(fm, "created_source"):
        added.append(f"created_source: {stamp.created_source}")
    if not has_key(fm, "updated"):
        added.append(f"updated: {stamp.updated}")
    if not has_key(fm, "source_path"):
        added.append(f"source_path: {yaml_str(rel)}")
    added.extend(source)

    if originals:
        body = originals(body)
    body = linkify(retarget_links(body, rel, moved or {}))

    fm_lines = [l for l in (fm or "").split("\n") if l.strip()] + added
    if titles is not None:
        for path, name in term_titles(page_tags(fm_lines, body)).items():
            titles.setdefault(path, name)
    fm_lines = merge_tags(fm_lines, body)
    return "---\n" + "\n".join(fm_lines) + "\n---\n" + body


def site_params(src: Path) -> dict:
    """`[params]` of the repo's site settings; {} without the file."""
    config = src / SITE_CONFIG
    if not config.is_file():
        return {}
    with config.open("rb") as f:
        return tomllib.load(f).get("params", {})


def title_from_heading(src: Path) -> bool:
    """`params.titleFromHeading` from the repo's site settings; default true."""
    value = site_params(src).get("titleFromHeading", True)
    if not isinstance(value, bool):
        raise SystemExit(f"error: {SITE_CONFIG}: params.titleFromHeading must be true or false")
    return value


def community_folder(src: Path) -> str:
    """`params.communityFolder`: the repo's site settings, else hugo.toml's
    default — slashes trimmed; "" is the root, as the remotes plugin's."""
    with HUGO_CONFIG.open("rb") as f:
        default = tomllib.load(f).get("params", {}).get("communityFolder", "")
    value = site_params(src).get("communityFolder", default)
    if not isinstance(value, str):
        raise SystemExit(f"error: {SITE_CONFIG}: params.communityFolder must be a folder path")
    return value.replace("\\", "/").strip().strip("/")


def excluded_folders(src: Path) -> list[tuple[str, ...]]:
    """`params.excludeFolders` from the repo's site settings, as case-folded path parts.

    Paths are from the repo root, `/`-separated; a leading or trailing slash is fine.
    """
    value = site_params(src).get("excludeFolders", [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SystemExit(f"error: {SITE_CONFIG}: params.excludeFolders must be a list of folder paths")
    return [tuple(p.casefold() for p in v.replace("\\", "/").strip("/").split("/") if p)
            for v in value if v.strip("/ ")]


def skipped_files(src: Path) -> set[str]:
    """`params.skipFiles` as case-folded names: the repo's site settings, else hugo.toml's
    default — replaced whole, as Hugo overlays any other list."""
    with HUGO_CONFIG.open("rb") as f:
        default = tomllib.load(f).get("params", {}).get("skipFiles", [])
    value = site_params(src).get("skipFiles", default)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SystemExit(f"error: {SITE_CONFIG}: params.skipFiles must be a list of file names")
    return {v.casefold() for v in value if v.strip()}


def is_excluded(rel: Path, excluded: list[tuple[str, ...]]) -> bool:
    """`rel` (a path from the repo root) is inside an excluded folder. Case-insensitive,
    like the Windows and macOS file systems Obsidian vaults live on."""
    parts = tuple(p.casefold() for p in rel.parts[:-1])
    return any(parts[:len(e)] == e for e in excluded)


def hidden_folders(src: Path, excluded: list[tuple[str, ...]] = (),
                   skip: set[str] = frozenset()) -> set[Path]:
    """Folders with Markdown below them, none of it published: their other files stay off too."""
    has_md, published = set(), set()
    for md in src.rglob("*.md"):
        rel = md.relative_to(src)
        if (not md.is_file() or md.name.casefold() in skip or any(p in SKIP_DIRS for p in rel.parts)
                or is_excluded(rel, excluded)):
            continue
        folders = list(md.parents)[:len(rel.parts) - 1]   # up to, not including, src
        has_md.update(folders)
        if not is_unpublished(md.read_text(encoding="utf-8")):
            published.update(folders)
    return has_md - published


def source_values(fm: str | None) -> dict[str, str]:
    return {k: front_matter_value(fm, k) for k in SOURCE_KEYS}


def published_notes(src: Path, excluded: list[tuple[str, ...]], skip: set[str]) -> set[str]:
    """Case-folded source paths of the Markdown that becomes pages."""
    notes = set()
    for md in src.rglob("*.md"):
        rel = md.relative_to(src)
        if (md.is_file() and md.name.casefold() not in skip and not any(p in SKIP_DIRS for p in rel.parts)
                and not is_excluded(rel, excluded) and not is_unpublished(md.read_text(encoding="utf-8"))):
            notes.add(rel.as_posix().casefold())
    return notes


def in_folders(rel: str, folders: list[str]) -> bool:
    """`rel` is below one of `folders` (case-folded paths)."""
    return any(rel.casefold().startswith(f + "/") for f in folders)


def follows_of(src: Path, excluded: list[tuple[str, ...]], skip: set[str]) -> tuple[dict[str, Follow], set[str]]:
    """The repo's follows (sources.py), and the paths of those with a page on
    the site. An unpublished or left-out follow still rates its forks."""
    docs, published = {}, set()
    for md in sorted((src / FOLLOWS_DIR).rglob("*.md")):
        rel = md.relative_to(src)
        if not md.is_file() or md.name in INDEX_NAMES or any(p in SKIP_DIRS for p in rel.parts):
            continue
        text = md.read_text(encoding="utf-8")
        docs[rel.as_posix()] = source_values(split_front_matter(text)[0])
        if not (is_unpublished(text) or md.name.casefold() in skip or is_excluded(rel, excluded)):
            published.add(rel.as_posix())
    follows, warnings = read_follows(docs)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return follows, published


def folder_indexes(src: Path, excluded: list[tuple[str, ...]], skip: set[str]) -> dict[str, str]:
    """Notes flagged `is-folder-index`, case-folded source path -> the `_index.md`
    each is written as. Not when the folder has a published `_index.md` (or an
    earlier flagged note, by name): warned, it stays a page. Unpublished or left out:
    not an index."""
    found: dict[str, str] = {}
    claimed: dict[str, str] = {}   # folder -> the note that took it
    for md in sorted(src.rglob("*.md")):
        rel = md.relative_to(src)
        if (not md.is_file() or md.name in INDEX_NAMES or md.name.casefold() in skip
                or any(p in SKIP_DIRS for p in rel.parts) or is_excluded(rel, excluded)):
            continue
        text = md.read_text(encoding="utf-8")
        if is_unpublished(text) or not is_folder_index(split_front_matter(text)[0]):
            continue
        folder = rel.parent.as_posix()
        index = (rel.parent / "_index.md").as_posix()
        own = md.parent / "_index.md"
        if own.is_file() and not is_unpublished(own.read_text(encoding="utf-8")):
            print(f"warning: {rel.as_posix()}: {FOLDER_INDEX_KEY}, but {index} is the folder's "
                  "index — kept as a page", file=sys.stderr)
        elif folder in claimed:
            print(f"warning: {rel.as_posix()}: {FOLDER_INDEX_KEY}, but {claimed[folder]} is "
                  "the folder's index already — kept as a page", file=sys.stderr)
        else:
            claimed[folder] = rel.as_posix()
            found[rel.as_posix().casefold()] = index
    return found


def sync(src: Path, dest: Path, resolver: DateResolver | None = None) -> tuple[int, int, int]:
    """`resolver`: a test's fixed dates; default reads this repo's Git history."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    config = dest.parent / "site.toml"
    config.unlink(missing_ok=True)
    if (src / SITE_CONFIG).is_file():
        shutil.copy2(src / SITE_CONFIG, config)
        print(f"site settings: {SITE_CONFIG} -> {config}")

    resolver = resolver or DateResolver(src)
    if resolver.shallow_clone:
        print("warning: source repo is a shallow clone — every tracked file reports the "
              "same commit time. Check out with fetch-depth: 0 for real dates.",
              file=sys.stderr)

    excluded = excluded_folders(src)
    skip = skipped_files(src)
    hidden = hidden_folders(src, excluded, skip)
    from_heading = title_from_heading(src)
    follows, follow_pages = follows_of(src, excluded, skip)
    follow_by_path = {f.path: f for f in follows.values()}
    moved = folder_indexes(src, excluded, skip)
    community = community_folder(src)
    mirrors = mirror_folders(follows, community)
    community_dirs = [community.casefold()] if community else list(mirrors)
    notes = published_notes(src, excluded, skip) if mirrors else set()

    md_count = other_count = unpublished = 0
    pages: dict[Path, Stamp] = {}     # regular page -> stamp, for index inheritance
    indexes: dict[Path, Stamp] = {}   # existing section index -> stamp
    titles: dict[str, str] = {}       # nested tag's term path -> its name
    links: dict[str, list[list[str]]] = {}   # written page's content path -> outbound_links()

    for path in sorted(src.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(src).parts):
            continue
        if path.is_dir():
            continue
        if is_excluded(path.relative_to(src), excluded):
            continue
        if path.name.casefold() in skip or path.name.endswith(".gitkeep"):
            continue
        if path.relative_to(src).as_posix() == SITE_CONFIG:
            continue
        if path.suffix.lower() != ".md" and hidden.intersection(path.parents):
            continue

        rel = path.relative_to(src).as_posix()
        target = dest / moved.get(rel.casefold(), rel)

        if path.suffix.lower() == ".md":
            is_index = path.name in INDEX_NAMES or rel.casefold() in moved
            text = path.read_text(encoding="utf-8")
            if is_unpublished(text):
                unpublished += 1
                continue
            fm, _ = split_front_matter(text)
            if lacks_bookmark_url(rel, fm, is_index):
                print(f"warning: {rel} is under bookmarks/ but has no bookmark: URL — "
                      "not listed as a bookmark", file=sys.stderr)
            stamp = stamp_for(fm, path, rel, resolver)
            source = source_of(source_values(fm), follows)
            if source and not source.follow and front_matter_value(fm, f"{source.kind}_remote"):
                print(f"warning: {rel}: {source.kind}_remote {source.name!r} names no follow in "
                      f"{FOLLOWS_DIR}/ — its source is unrated", file=sys.stderr)
            computed = source_lines(source, follow_pages)
            if follow := follow_by_path.get(rel):
                computed.append(f"follow_name: {yaml_str(follow.name)}")
                if follow.url:
                    computed.append(f"follow_url: {yaml_str(follow.url)}")
            if in_folders(rel, community_dirs):
                computed.append(IN_COMMUNITY)
            originals = lambda body: link_originals(body, rel, notes, mirrors, source)  # noqa: E731
            target.parent.mkdir(parents=True, exist_ok=True)
            out = normalise_md(text, rel, stamp, titles, from_heading, computed, moved, originals)
            target.write_text(out, encoding="utf-8")
            # A folder note's _index.md stays in its folder: its links resolve alike.
            out_rel = target.relative_to(dest).as_posix()
            links[out_rel] = outbound_links(split_front_matter(out)[1], out_rel)
            (indexes if is_index else pages)[target] = stamp
            md_count += 1
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            other_count += 1

    newest = newest_updated_by_folder(dest, pages)
    md_count += add_missing_indexes(dest, resolver.built_at, newest, community_dirs)
    inherit_index_dates(indexes, newest)
    write_backlinks(dest, backlinks(links))
    write_term_pages(dest, titles)   # after add_missing_indexes: tags/ is no section
    return md_count, other_count, unpublished


def newest_updated_by_folder(dest: Path, pages: dict[Path, Stamp]) -> dict[Path, str]:
    """Newest `updated` per folder, propagated up to every ancestor inside dest."""
    newest: dict[Path, str] = {}
    for page, stamp in pages.items():
        for folder in (page.parent, *page.parent.parents):
            current = newest.get(folder)
            if current is None or sort_key(stamp.updated) > sort_key(current):
                newest[folder] = stamp.updated
            if folder == dest:
                break
    return newest


def inherit_index_dates(indexes: dict[Path, Stamp], newest: dict[Path, str]) -> None:
    """Move each index's inferred `updated` up to its newest descendant's; authored ones stay."""
    for index, stamp in indexes.items():
        latest = newest.get(index.parent)
        if stamp.updated_authored or latest is None:
            continue
        if sort_key(latest) <= sort_key(stamp.updated):
            continue
        text = index.read_text(encoding="utf-8")
        patched, n = UPDATED_LINE_RE.subn(f"updated: {latest}", text, count=1)
        if n:
            index.write_text(patched, encoding="utf-8")


def add_missing_indexes(dest: Path, built_at: str, newest: dict[Path, str],
                        community_dirs: list[str] = ()) -> int:
    """
    An `_index.md` for every folder with Markdown below it and none of its own —
    Hugo needs one for a section. Dated by its newest page; IN_COMMUNITY in a
    community folder (`community_dirs`, case-folded), or the folder itself.
    """
    created = 0
    for d in sorted(p for p in dest.rglob("*") if p.is_dir()):
        if (d / "_index.md").exists() or not any(p.is_file() for p in d.rglob("*.md")):
            continue
        title = d.name.replace("-", " ").replace("_", " ").strip()
        updated = newest.get(d, built_at)
        folder = d.relative_to(dest).as_posix()
        community = IN_COMMUNITY + "\n" if in_folders(folder + "/_index.md", community_dirs) else ""
        (d / "_index.md").write_text(
            f"---\ntitle: {yaml_str(title)}\ncreated: {updated}\n"
            f"created_source: children\nupdated: {updated}\n{community}---\n",
            encoding="utf-8",
        )
        created += 1
    return created


def write_term_pages(dest: Path, titles: dict[str, str]) -> None:
    """A nested tag's term page, titled with its name — Hugo would show the key."""
    for path, name in titles.items():
        index = dest / "tags" / path / "_index.md"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(f"---\ntitle: {yaml_str(name)}\n---\n", encoding="utf-8")


def main():
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    src, dest = Path(sys.argv[1]), Path(sys.argv[2])
    if not src.is_dir():
        print(f"error: {src} is not a directory", file=sys.stderr)
        sys.exit(1)
    if src.resolve() == dest.resolve() or dest.resolve() in src.resolve().parents:
        print("error: destination must not be the source or a parent of it", file=sys.stderr)
        sys.exit(1)
    md, other, unpublished = sync(src, dest)
    print(f"synced {md} markdown file(s) and {other} other file(s) -> {dest}"
          + (f"; {unpublished} unpublished page(s) left out" if unpublished else ""))


if __name__ == "__main__":
    main()
