"""Loads a UTC day's snapshots for a feed, wherever they currently live (archive and/or raw)."""

from __future__ import annotations

from .archive import Member, read_archive
from .compact import archive_key, raw_day_prefix
from .storage import Store


def load_day_members(store: Store, agency: str, feed: str, day: str) -> list[Member]:
    members: dict[str, Member] = {}
    akey = archive_key(agency, feed, day)
    if store.exists(akey):
        for m in read_archive(store.get(akey).body)[1]:
            members[m.name] = m
    prefix = raw_day_prefix(agency, feed, day)
    for o in store.list(prefix):
        name = o.key[len(prefix) :]
        if name not in members:
            obj = store.get(o.key)
            members[name] = Member(name, o.key, obj.body, obj.content_type, obj.metadata)
    return [members[n] for n in sorted(members)]
