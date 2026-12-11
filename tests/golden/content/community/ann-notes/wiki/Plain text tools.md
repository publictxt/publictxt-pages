---
rating: 5
mirror_remote: ann-notes
mirror_repo: https://github.com/example/notes
mirror_path: wiki/Plain text tools.md
mirror_branch: main
mirror_commit: 85f3c01ab408f962ce6ba605e40c96f606e381f9
mirror_blob: 9d2f1c7a4b3e8f6051c2d7e9a0b4f3c8d1e6a572
mirror_date: 2026-11-13T09:30:00+02:00
title: "Plain text tools"
created: 2025-01-01T12:00:00+00:00
created_source: git
updated: 2025-03-01T12:00:00+00:00
source_path: "community/ann-notes/wiki/Plain text tools.md"
source_name: "ann-notes"
source_rating: 4
source_follow: "follows/ann-notes.md"
source_original: "https://github.com/example/notes/blob/85f3c01ab408f962ce6ba605e40c96f606e381f9/wiki/Plain%20text%20tools.md"
source_kind: mirror
license_name: "CC BY 4.0"
license_url: "https://creativecommons.org/licenses/by/4.0/"
in_community: true
linked_from:
  - "follows/ann-notes.md"
  - "wiki/Federated wikis.md"
---
A mirror: a page from a followed repo, kept here as its author wrote it, with where
it came from in `mirror_*` keys. It lives under `community/`, in a folder named for
the follow, at the path it has in that repo. Its **source** is the follow
`mirror_remote` names, shown as "From" (a fork says "Forked from") with a link back
to the original, at the commit it was mirrored at. Its source rating is the follow's
`rating` (4); its own `rating` (5) is its author's.

`community` is a hidden collection: the pages in the community folder
(`params.communityFolder`), left out of lists and search until a reader asks for
them, and always listed in the Community section itself. With no date of its own,
this page shows **mirrored** and the date it arrived.

The mirroring tool points a mirror's links at where each page's mirror is or would
be, by its full path: [Federated wikis](https://github.com/example/notes/blob/85f3c01ab408f962ce6ba605e40c96f606e381f9/wiki/Federated%20wikis.md)
wasn't mirrored here — this author forked it — so the site links the original instead,
at the commit this page came from.
