"""Source adapters.

Each source exposes NAME, LABEL, list_ads() and fetch(ad): a module for a site
with its own markup (Academic Positions, KTH), a Site instance for a school on
a shared recruitment system (ReachMee, Varbi). Record ids are namespaced as
"<source>:<id>" everywhere outside the adapter, because the sites number
their adverts independently.
"""
from __future__ import annotations

from . import academic_positions, kth, reachmee, varbi

REGISTRY = {m.NAME: m for m in (academic_positions, kth, *reachmee.SITES, *varbi.SITES)}
DEFAULT = ["ap", "kth", "chalmers", "liu", "lund", "uppsala", "umea", "orebro", "lulea"]


def active(profile: dict):
    """The sources this profile switches on, in profile order."""
    names = profile.get("sources") or DEFAULT
    if isinstance(names, dict):
        names = [n for n, on in names.items() if on]
    out = []
    for name in names:
        if name not in REGISTRY:
            raise KeyError(f"unknown source {name!r}; known: {sorted(REGISTRY)}")
        out.append(REGISTRY[name])
    return out


def key(source: str, ad_id: str) -> str:
    return f"{source}:{ad_id}"
