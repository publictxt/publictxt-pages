"""
sources.py — a document's source: the repo its text came from, and this
author's rating of that repo. PublicTxt spec §5.4 (ADR-0016): computed when
reading, never written to the source repo — sync writes them to build/content.
A fork (§5.2) is this author's version of a followed repo's page; a mirror
(§5.5, ADR-0017) is that page as its author wrote it. Both have a source.

  * A follow is a document in `follows/` (any depth) with a valid `url`
    (§3.2). Its name is its file name without `.md`; names and URLs compare
    as the spec says (names without case, URLs in canonical form, §3.1).
    A document there with `local: true` and no `url` is a follow too, of a
    repo with no public URL — the spec leaves that to tools; forks name it by
    `fork_remote` like any other.
  * A fork has a valid `fork_path` and `fork_blob`, and a valid `fork_repo`
    or a `fork_remote` (§5.2).
  * A mirror has the same under `mirror_*`, and is not a fork: valid
    `fork_*` keys win (§5.5). Below, a fork's rules are a mirror's too, with
    `mirror_remote` and `mirror_repo`.
  * A fork's follow: the one named by `fork_remote`; with no `fork_remote`,
    the one whose `url` is `fork_repo`.
  * Source: the follow's name; with no follow, `fork_remote`, else
    `fork_repo`. Source rating: the follow's `rating` (1–5), else unrated.
  * Source licence: the document's own `license:` (a mirror keeps its
    author's front matter), else the follow's, else "" — not stated, and
    never this site's own (licenses.py reads the value).
  * A document that is neither is this repo's: `source_of()` is None.

`original_url()` is the link back: the forked file on a forge whose URLs we
know, else the repo, else nothing (a local follow has no URL).

A follow's mirror folder (obsidian-publictxt-remotes) is where its mirrors
live: `<community folder>/<folder>`, its `folder` key, else its name.
`mirror_folders()` maps them back to follows, so a link to a page there that
isn't (a page not mirrored) can go to the original instead (`page_original()`).

Takes front matter as a dict of raw scalar strings (KEYS), so it parses nothing.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote

FOLLOWS_DIR = "follows"
FOLLOW_KEYS = ("url", "local", "rating", "folder", "branch", "license")
FORK_KEYS = ("fork_remote", "fork_repo", "fork_path", "fork_branch", "fork_commit", "fork_blob")
MIRROR_KEYS = tuple(k.replace("fork_", "mirror_") for k in FORK_KEYS)
KEYS = FOLLOW_KEYS + FORK_KEYS + MIRROR_KEYS
FORK, MIRROR = "fork", "mirror"

HTTPS_RE = re.compile(r"^https://([^/\s:@]+)/([^/\s?#]+)/([^/\s?#]+?)(?:\.git)?/?(?:[?#]\S*)?$", re.IGNORECASE)
SSH_RE = re.compile(r"^git@([^/\s:@]+):([^/\s?#]+)/([^/\s?#]+?)(?:\.git)?/?$")
SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$", re.IGNORECASE)
TRUE = {"true", "yes", "on", "1"}

# host -> the forked file's URL at a commit / on a branch. Other hosts: the repo.
FORGES = {
    "github.com": ("{repo}/blob/{ref}/{path}", "{repo}/blob/{ref}/{path}"),
    "gitlab.com": ("{repo}/-/blob/{ref}/{path}", "{repo}/-/blob/{ref}/{path}"),
    "codeberg.org": ("{repo}/src/commit/{ref}/{path}", "{repo}/src/branch/{ref}/{path}"),
}


@dataclass(frozen=True)
class Follow:
    name: str            # file name without .md, as cased
    path: str            # source path, e.g. follows/ann-notes.md
    url: str             # canonical repo URL; "" for a local follow
    rating: int          # 1–5; 0 unrated
    folder: str = ""     # its mirror folder's name under the community folder: `folder`, else name
    branch: str = ""     # `branch`, the one followed; "" the repo's default
    license: str = ""    # `license`, the repo's content licence, as written; "" not stated


@dataclass(frozen=True)
class Source:
    name: str            # the label: the follow's name, else fork_remote, else fork_repo
    rating: int          # 1–5; 0 unrated
    follow: Follow | None
    original: str        # URL of the forked file, or of its repo; "" if neither is known
    kind: str = FORK     # FORK, or MIRROR: the source's text as it stands there
    commit: str = ""     # `*_commit`: the source's commit the text came from, if given
    license: str = ""    # the document's `license`, else the follow's; "" not stated


def canonical_repo_url(url: str) -> str:
    """§3.1: `https://<host>/<owner>/<repo>`, host lower-cased; "" if invalid."""
    m = HTTPS_RE.match(url.strip()) or SSH_RE.match(url.strip())
    return f"https://{m.group(1).lower()}/{m.group(2)}/{m.group(3)}" if m else ""


def rating_of(value: str) -> int:
    return int(value) if re.fullmatch(r"[1-5]", value.strip()) else 0


def read_follows(docs: dict[str, dict[str, str]]) -> tuple[dict[str, Follow], list[str]]:
    """Follows by case-folded name, from {source path: front matter values} of
    the documents in `follows/`; and warnings. The first by path wins a name or a URL."""
    follows: dict[str, Follow] = {}
    urls: dict[str, str] = {}
    warnings = []
    for path in sorted(docs):
        fm = docs[path]
        name = path.rsplit("/", 1)[-1].removesuffix(".md")
        url = canonical_repo_url(fm.get("url", ""))
        if not url:
            if fm.get("url"):
                warnings.append(f"{path}: url is not a repo URL (https://<host>/<owner>/<repo>) — not a follow")
                continue
            if fm.get("local", "").lower() not in TRUE:
                continue                       # a plain document: follows/_index.md, notes
        if name.casefold() in follows:
            warnings.append(f"{path}: a follow named {name!r} already exists "
                            f"({follows[name.casefold()].path}) — ignored")
            continue
        if url and url in urls:
            warnings.append(f"{path}: {url} is already followed by {urls[url]} — ignored")
            continue
        folder = fm.get("folder", "").strip().strip("/") or name
        follows[name.casefold()] = Follow(name, path, url, rating_of(fm.get("rating", "")),
                                          folder, fm.get("branch", "").strip(), fm.get("license", "").strip())
        if url:
            urls[url] = path
    return follows, warnings


def has_provenance(fm: dict[str, str], kind: str) -> bool:
    return bool(fm.get(f"{kind}_path") and SHA_RE.match(fm.get(f"{kind}_blob", ""))
                and (fm.get(f"{kind}_remote") or canonical_repo_url(fm.get(f"{kind}_repo", ""))))


def is_fork(fm: dict[str, str]) -> bool:
    return has_provenance(fm, FORK)


def kind_of(fm: dict[str, str]) -> str:
    """FORK, MIRROR, or "" for this repo's own document. Fork keys win."""
    return FORK if is_fork(fm) else MIRROR if has_provenance(fm, MIRROR) else ""


def original_url(repo: str, path: str, commit: str = "", branch: str = "") -> str:
    """The forked file at the commit it was forked from (a link that can't
    move), else on its branch; the repo where the host's URLs aren't known."""
    forge = FORGES.get(repo.removeprefix("https://").split("/", 1)[0])
    ref = commit if SHA_RE.match(commit) else branch
    if not (repo and forge and path and ref):
        return repo
    template = forge[0] if ref == commit else forge[1]
    return template.format(repo=repo, ref=quote(ref, safe="/"), path=quote(path, safe="/"))


def source_of(fm: dict[str, str], follows: dict[str, Follow]) -> Source | None:
    """A fork's or a mirror's source; None for this repo's own documents."""
    kind = kind_of(fm)
    if not kind:
        return None
    remote = fm.get(f"{kind}_remote", "")
    repo = canonical_repo_url(fm.get(f"{kind}_repo", ""))
    if remote:
        follow = follows.get(remote.casefold())
    else:
        follow = next((f for f in follows.values() if f.url == repo), None)
    original = original_url(repo or (follow.url if follow else ""), fm[f"{kind}_path"],
                            fm.get(f"{kind}_commit", ""), fm.get(f"{kind}_branch", ""))
    commit = fm.get(f"{kind}_commit", "")
    license = fm.get("license", "").strip() or (follow.license if follow else "")
    if follow:
        return Source(follow.name, follow.rating, follow, original, kind, commit, license)
    return Source(remote or repo, 0, None, original, kind, commit, license)


def mirror_folders(follows: dict[str, Follow], community: str) -> dict[str, Follow]:
    """Each follow's mirror folder, `<community>/<folder>` ("" community: the
    root), case-folded -> the follow."""
    return {"/".join(p for p in (community, f.folder) if p).casefold(): f for f in follows.values()}


def page_original(follow: Follow, path: str, source: Source | None = None) -> str:
    """The original of the page at `path` in the follow's repo — at the commit
    `source` came from when it is the same follow (the link was written
    against it), else on the followed branch, else the repo; "" for a local follow."""
    commit = source.commit if source and source.follow == follow else ""
    return original_url(follow.url, path, commit, follow.branch)
