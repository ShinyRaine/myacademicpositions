"""Position type, posting language, and English/Swedish duplicate detection.

The site's own position taxonomy only appears in site-wide navigation on an ad
page, not as the ad's own metadata, so the type is read off the title (which is
reliable: these are templated HR titles) with the body as a fallback.
"""
from __future__ import annotations

import re
import unicodedata

# Ordered: the first family that matches the title wins, so "PhD" beats the
# "researcher" in "PhD researcher".
_TYPES: list[tuple[str, tuple[str, ...]]] = [
    ("phd", (
        "phd", "ph.d", "doctoral student", "doctoral researcher", "doctoral position",
        "doctoral candidate", "doctorate", "doctorant", "doctorand", "doktorand",
        "doktorander", "doktorat", "promovend", "promovendus", "promotieplaats",
        "early stage researcher", "esr ", "dottorato", "predoctoral", "pre-doctoral",
    )),
    ("postdoc", (
        "postdoc", "post-doc", "post doc", "postdoctoral", "post-doctoral",
        "forskare efter", "postdoktor",
    )),
    ("research_assistant", (
        "research assistant", "research associate", "scientific assistant",
        "forskningsassistent", "wissenschaftliche", "research aide",
        "junior researcher", "research intern", "project assistant",
    )),
    ("professor", (
        "full professor", "associate professor", "assistant professor",
        "professor", "professorship", "professur", "chair in",
        "universitair docent", "tenure track", "tenure-track",
        "lecturer", "senior lecturer", "reader in", "docent",
        # Swedish: a "lektor" advert is a faculty post, not a studentship
        "lektor", "universitetslektor", "bitradande lektor", "adjunkt",
    )),
    ("researcher", (
        "researcher", "research fellow", "staff scientist", "scientist",
        "forskare", "forsker",
    )),
    ("engineer", ("research engineer", "engineer", "developer", "technician")),
    ("management", (
        "director", "head of", "manager", "coordinator", "dean", "administrator",
        "officer", "secretary",
    )),
]

# Swedish/German/Dutch/French/Italian/Spanish markers. Swedish ads are the ones
# that matter: KTH and Chalmers publish the same vacancy twice, EN and SV.
_NON_EN = {
    "sv": ("doktorand", "forskare", "tjänsten", "ansökan", "inom", "och ", "vid ",
           "arbetsuppgifter", "behörighet", "universitetslektor", "anställning"),
    "de": ("wissenschaftliche", "mitarbeiter", "bewerbung", "lehrstuhl", "fakultät",
           "promotion", "stelle", "universität"),
    "nl": ("promovendus", "onderzoeker", "vacature", "universiteit", "faculteit"),
    "fr": ("doctorant", "chercheur", "recherche sur", "université", "laboratoire de"),
    "it": ("dottorato", "ricercatore", "università", "borsa di"),
    "es": ("investigador", "doctorado", "universidad", "convocatoria"),
}

# Unambiguous phrases that announce the vacancy itself, not a mention of one.
_BODY_PHD = (
    "doctoral student position", "position as a doctoral student",
    "doctoral studentship", "phd student position", "phd position",
    "position as a phd", "we offer a phd", "we are offering a phd",
    "doctoral candidate position", "phd vacancy", "phd scholarship",
    "doctoral scholarship", "anstallning som doktorand",
    "doktorandanstallning", "utbildning pa forskarniva",
)
_BODY_RA = (
    "research assistant position", "position as a research assistant",
    "research associate position", "position as a research associate",
)


def fold(text: str) -> str:
    """Lower-case and strip diacritics.

    Both the advert and the profile go through this, so "ETH Zürich" matches
    "eth zurich" and "Linköping" matches "linkoping" without the profile having
    to spell every accented variant.
    """
    text = unicodedata.normalize("NFKD", text or "").lower()
    return "".join(c for c in text if not unicodedata.combining(c))


def _norm(text: str) -> str:
    return f" {re.sub(r'[^a-z0-9.+-]+', ' ', fold(text)).strip()} "


def position_type(title: str, body: str = "") -> str:
    """One of the keys in _TYPES, or 'other'."""
    t = _norm(title)
    for name, needles in _TYPES:
        if any(f" {n.strip()}" in t or t.startswith(f" {n.strip()}") for n in needles):
            return name
    # Titles like "Two positions in Robotics" carry the type in the body only.
    # This has to be strict: a lectureship advert says it involves supervising
    # "doktorander", which a loose keyword match reads as a PhD vacancy.
    head = _norm(body[:1500])
    if any(p in head for p in _BODY_PHD):
        return "phd"
    if any(p in head for p in _BODY_RA):
        return "research_assistant"
    return "other"


def language(title: str, body: str) -> str:
    """Rough posting language: 'en' unless a non-English marker set dominates."""
    blob = _norm(f"{title} {body[:2500]}")
    best, best_hits = "en", 1
    for lang, markers in _NON_EN.items():
        hits = sum(1 for m in markers if m in blob)
        if hits > best_hits:
            best, best_hits = lang, hits
    return best


def dedup_key(job: dict) -> tuple:
    """Group candidate translations of one vacancy.

    A reference number, where the site gives one, is the vacancy's own id: the
    Swedish and English Linköping adverts for one post carry the same
    diarienummer. Without one, the posting timestamp truncated to the minute:
    measured on the KTH pairs 253620/253629 and 253622/253631, the two versions
    share the employer and the deadline exactly and are written within a
    second or two of each other. The posting *date* alone is far too coarse -
    it merged two unrelated Ghent PhD projects - and the exact second misses
    the real twins.

    With no reference and no full posting time + deadline, nothing pairs two
    adverts safely, so each stays its own group. The ReachMee lists give no
    posting time; keying those on employer and deadline alone would fold every
    Swedish advert into whichever English one closes the same day. An advert
    with no deadline keys on the posting minute alone, and Academic Positions
    imports a university's adverts in one batch, so that paired an ETH Zürich
    embryology PhD with a German advert about population decline.
    """
    employer = (job.get("employer") or "").strip().lower()
    reference = (job.get("reference") or "").strip().lower()
    if reference:
        return (employer, "ref", reference)
    posted = (job.get("posted") or "")[:16]   # YYYY-MM-DDTHH:MM
    deadline = job.get("deadline") or ""
    if posted and deadline:
        return (employer, deadline, posted)
    return (employer, "id", job.get("id") or "")


def prefer(a: dict, b: dict) -> dict:
    """Pick the version to keep: English first, then the longer body."""
    a_en = a.get("language", "en") == "en"
    b_en = b.get("language", "en") == "en"
    if a_en != b_en:
        return a if a_en else b
    return a if len(a.get("body") or "") >= len(b.get("body") or "") else b


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"\d[\d \-/]{4,}\d")


def _is_date(digits: str) -> bool:
    return (len(digits) == 8 and digits[:2] == "20"
            and 1 <= int(digits[4:6]) <= 12 and 1 <= int(digits[6:8]) <= 31)


def anchors(job: dict) -> set[str]:
    """Tokens that tie two language versions of one advert together.

    Contact emails, and numbers of six digits or more written with or without
    separators: the KTH reference "J-2026-3998" sits in both the English and
    the Swedish advert and in no other, as do phone numbers. Dates are left
    out, because a batch of adverts shares its deadline and publishing day.
    """
    body = job.get("body") or ""
    out = {e.lower().rstrip(".") for e in _EMAIL.findall(body)}
    for raw in _NUMBER.findall(body):
        digits = re.sub(r"\D", "", raw)
        if len(digits) >= 6 and not _is_date(digits):
            out.add(digits)
    return out


def _pairs(primaries: list[dict], others: list[dict]) -> list[tuple[dict, dict]]:
    """Which primary each translation belongs to, where that is certain.

    One advert per language on each side pairs directly: that is the measured
    KTH case, two versions written a second apart. When either side has more
    than one advert - Academic Positions imports a university's whole day in
    one minute, and fourteen KTH adverts closing 2027-01-07 shared the key -
    a translation joins a primary only through an anchor the two share with
    no other advert in the group, and each primary takes at most one.
    Everything else stays unmerged: a vacancy shown twice costs a glance, one
    folded into the wrong advert is never seen.
    """
    if len(primaries) == 1 and len(others) == 1:
        return [(primaries[0], others[0])]

    group = primaries + others
    sets = {id(j): anchors(j) for j in group}
    count: dict[str, int] = {}
    for tokens in sets.values():
        for t in tokens:
            count[t] = count.get(t, 0) + 1

    out, taken = [], set()
    for job in others:
        mine = {t for t in sets[id(job)] if count[t] == 2}
        matches = [p for p in primaries if mine & sets[id(p)]]
        if len(matches) == 1 and id(matches[0]) not in taken:
            taken.add(id(matches[0]))
            out.append((matches[0], job))
    return out


def merge_translations(jobs: list[dict]) -> tuple[list[dict], int]:
    """Collapse each vacancy's language variants into one record.

    Only cross-language records are ever merged. Two adverts in the same
    language are always two vacancies, however identical their metadata, so a
    batch of PhD openings posted together survives intact.
    """
    groups: dict[tuple, list[dict]] = {}
    for job in jobs:
        groups.setdefault(dedup_key(job), []).append(job)

    kept, merged = [], 0
    for members in groups.values():
        if len(members) == 1:
            kept.append(members[0])
            continue

        by_lang: dict[str, list[dict]] = {}
        for job in members:
            by_lang.setdefault(job.get("language", "en"), []).append(job)

        if len(by_lang) == 1:  # all one language: distinct vacancies
            kept.extend(members)
            continue

        main_lang = "en" if "en" in by_lang else max(by_lang, key=lambda k: len(by_lang[k]))
        primaries = by_lang.pop(main_lang)
        slot = {id(p): n for n, p in enumerate(primaries)}
        survivors = list(primaries)
        for others in by_lang.values():
            paired = _pairs(primaries, others)
            absorbed = {id(job) for _, job in paired}
            kept.extend(job for job in others if id(job) not in absorbed)
            for target, job in paired:
                current = survivors[slot[id(target)]]
                winner = prefer(current, job)
                loser = job if winner is current else current
                winner.setdefault("also_posted_as", []).append({
                    "id": loser["id"], "title": loser["title"],
                    "url": loser["url"], "language": loser.get("language"),
                })
                survivors[slot[id(target)]] = winner
                merged += 1
        kept.extend(survivors)

    return kept, merged


def merged_ids(job: dict) -> list[str]:
    """The ids of the records this one absorbed in a merge.

    Both merges keep the loser's id — `also_posted_as` for a translation,
    `also_listed_on` for the same vacancy seen through a second source — so a
    caller holding the survivor can still find whatever was filed under the
    id that lost.
    """
    absorbed = (job.get("also_posted_as") or []) + (job.get("also_listed_on") or [])
    return [m["id"] for m in absorbed if m.get("id")]


def source_key(job: dict) -> tuple:
    """Group one vacancy seen through more than one source.

    The aggregator and the university copy the same English title verbatim, so
    employer plus normalised title identifies the pair; the deadline is not in
    the key because the two sites round it differently.
    """
    title = re.sub(r"[^a-z0-9]+", " ", fold(job.get("title", ""))).strip()
    return ((job.get("employer") or "").strip().lower(), title)


def merge_sources(jobs: list[dict], priority: list[str]) -> tuple[list[dict], int]:
    """Keep one record per vacancy seen through more than one source.

    Only records from *different* sources are ever merged, and only when each
    source contributes exactly one record to the group. Within one source a
    shared title means nothing: Graz lists four separate vacancies as
    "Universitatsassistent:in ohne Doktorat" with four different deadlines, and
    Luxembourg reuses "Doctoral Researcher in Economics" across intakes. A
    source's own true duplicates are already handled by merge_translations,
    which keys on the posting timestamp.

    `priority` is the source order from the profile; a university's own advert
    beats the aggregator's copy because it carries the hiring contact, the
    start date and the full body. The loser's URL is kept so the dashboard can
    still link to both.
    """
    rank = {name: i for i, name in enumerate(priority)}
    groups: dict[tuple, list[dict]] = {}
    for job in jobs:
        groups.setdefault(source_key(job), []).append(job)

    kept, merged = [], 0
    for members in groups.values():
        by_source: dict[str, list[dict]] = {}
        for job in members:
            by_source.setdefault(job.get("source", ""), []).append(job)

        # One source, or any source listing the title more than once: leave it
        # alone rather than guess which record pairs with which.
        if len(by_source) < 2 or any(len(v) > 1 for v in by_source.values()):
            kept.extend(members)
            continue

        members = sorted(members, key=lambda j: rank.get(j.get("source", ""), -1), reverse=True)
        winner, losers = members[0], members[1:]
        for loser in losers:
            # Carry over anything the winner is missing rather than losing it.
            for field in ("summary", "posted", "deadline", "city", "country",
                          "employment_type", "contact", "employer_blurb"):
                if not winner.get(field) and loser.get(field):
                    winner[field] = loser[field]
            winner.setdefault("also_listed_on", []).append(
                {"source": loser.get("source"), "url": loser.get("url"), "id": loser.get("id")})
            merged += 1
        kept.append(winner)
    return kept, merged
