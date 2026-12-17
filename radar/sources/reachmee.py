"""University vacancy listings served by ReachMee: Chalmers, Linköping, Luleå, Örebro.

Each university embeds a ReachMee iframe whose parameters (installation,
site number, validator) come from the embedding page or its customer script,
e.g. web103.reachmee.com/customerjs/I003-304-5.js for Chalmers. The list page
is a plain HTML table, one <tr> per advert, and the advert page puts the prose
in `div.jobad-body` under an <h1>; both are the same template at every school.

What differs per school is the table's columns. Chalmers has
Ref. No. / title / deadline / Organization / category, Linköping adds the
form of employment and the city, Luleå has only reference and category,
Örebro has neither. So the columns are read by their header, and the
category cell (when there is one) by each school's own vocabulary.

Linköping publishes two lists on two ReachMee sites: Swedish (site 6) and
English (site 7). They share no job ids; a vacancy posted in both languages
appears once in each with the same diarienummer, which is what pairs them
later (see classify.dedup_key).

If a school rotates its validator, its list stops returning rows and the
scan logs the source as empty rather than failing; re-read the validator from
the school's vacancy page (the subscribe/profile links carry it).
"""
from __future__ import annotations

import html
import re

from .. import http, parse

HOST = "https://web103.reachmee.com/ext"

_BODY = re.compile(r'<div[^>]*class="[^"]*jobad-body[^"]*"[^>]*>', re.I)
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)
_JOB_ID = re.compile(r"job_id=(\d+)")
_TITLE = re.compile(r"job_id=\d+[^>]*>\s*(.*?)\s*</a>", re.S)
_DEADLINE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_HEAD = re.compile(r"<th[^>]*>(.*?)</th>", re.S | re.I)

# Header names, in every language the four schools use, for the columns read
# by name. The title and the deadline are found by content instead: the title
# is the job link, the deadline the first ISO date in the row.
COLUMNS = {
    "reference": re.compile(r"^(ref\.?\s*no\.?|refno|diarienummer|external id)$", re.I),
    "city": re.compile(r"^(city|ort)$", re.I),
    "department": re.compile(r"^(organization|department|affärsområde)$", re.I),
}


class Site:
    """One university's ReachMee listing, exposing the source interface."""

    def __init__(self, *, name: str, label: str, employer: str, city: str,
                 installation: str, lists: list[tuple[int, str, str]],
                 referer: str, category: dict[str, str] | None = None):
        self.NAME = name
        self.LABEL = label
        self.EMPLOYER = employer
        self.CITY = city
        self.installation = installation
        # (site number, validator, language) for each list the school publishes.
        self.lists = lists
        self.referer = referer
        # The school's category names, mapped onto our position vocabulary.
        # Only unambiguous ones belong here: a "teachers and researchers"
        # category can hold research assistants, so it stays with the title.
        self.category = category or {}

    def list_url(self, site: int, validator: str, lang: str) -> str:
        return f"{HOST}/{self.installation}/main?site={site}&validator={validator}&lang={lang}"

    def ad_url(self, job_id: str, site: int, validator: str, lang: str) -> str:
        return (f"{HOST}/{self.installation}/job?site={site}&validator={validator}"
                f"&lang={lang}&job_id={job_id}")

    def list_ads(self) -> list[dict]:
        out, seen = [], set()
        for site, validator, lang in self.lists:
            page = http.get(self.list_url(site, validator, lang),
                            headers={"Referer": self.referer})
            for row in rows(page, self.category):
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                row["url"] = self.ad_url(row["id"], site, validator, lang)
                out.append(row)
        return out

    def fetch(self, ad: dict) -> dict | None:
        page = http.get(ad["url"], headers={"Referer": self.referer})
        m = _H1.search(page)
        # Some adverts render an empty <h1>; the list row still has the title.
        title = (parse.clean_text(m.group(1)).strip() if m else "") or ad.get("title", "")
        if not title:
            return None

        body = parse.clean_text(parse.block(page, _BODY))
        deadline = parse.iso(ad.get("deadline"))
        if not deadline:
            # The list row is the reliable place for this; the prose only says
            # "no later than November 27, 2026".
            m2 = re.search(r"no later than ([A-Za-z]+ \d{1,2},? \d{4})", body)
            deadline = parse.iso(m2.group(1)) if m2 else None

        return parse.record(
            id=ad["id"],
            url=ad["url"],
            source=self.NAME,
            title=title,
            summary=" ".join(body.split("\n")[:3])[:600],
            body=body,
            employer=self.EMPLOYER,
            city=ad.get("city") or self.CITY,
            country="Sweden",
            deadline=deadline,
            department=ad.get("department", ""),
            reference=ad.get("reference", ""),
        )


def _cells(fragment: str, pattern: re.Pattern) -> list[str]:
    return [parse.clean_text(c).replace("\n", " ").strip() for c in pattern.findall(fragment)]


def rows(page: str, category: dict[str, str]) -> list[dict]:
    """One dict per advert row of a ReachMee list page, without the URL."""
    parts = re.split(r"<tr\b", page, flags=re.I)[1:]
    header: list[str] = []
    for part in parts:
        if "<th" in part.lower():
            header = _cells(part, _HEAD)
            break
    where = {field: next((i for i, h in enumerate(header) if rx.match(h)), None)
             for field, rx in COLUMNS.items()}

    out = []
    for part in parts:
        m = _JOB_ID.search(part)
        if not m:
            continue
        cells = _cells(part, _CELL)
        title = _TITLE.search(part)
        deadline = _DEADLINE.search(part)
        row = {
            "id": m.group(1),
            "title": html.unescape(parse.clean_text(title.group(1))).strip() if title else "",
            "deadline": deadline.group(1) if deadline else None,
            "position_hint": next((category[c.lower()] for c in cells if c.lower() in category), ""),
        }
        for field, i in where.items():
            row[field] = cells[i] if i is not None and i < len(cells) else ""
        out.append(row)
    return out


CHALMERS = Site(
    name="chalmers",
    label="Chalmers (own listing)",
    employer="Chalmers University of Technology",
    city="Gothenburg",
    installation="I003/304",
    lists=[(5, "a72aeedd63ec10de71e46f8d91d0d57c", "UK")],
    referer="https://www.chalmers.se/",
    category={
        "phd student positions": "phd",
        "post doctoral positions": "postdoc",
        "technical and administrative staff": "other",
        "teachers and researchers": "professor",
    },
)

LIU = Site(
    name="liu",
    label="Linköping University (own listing)",
    employer="Linköping University",
    city="Linköping",
    installation="I011/853",
    lists=[(7, "d7a66c13be778ef950c393a904293789", "UK"),
           (6, "c5f766a55eafbb016232008485a24b49", "SE")],
    referer="https://liu.se/",
    category={"phd students": "phd", "doktorand": "phd"},
)

LULEA = Site(
    name="lulea",
    label="Luleå University of Technology (own listing)",
    employer="Luleå University of Technology",
    city="Luleå",
    installation="I003/583",
    lists=[(5, "68a0c61034f021baa4299701b2dc5325", "UK")],
    referer="https://www.ltu.se/",
    category={"ph d students": "phd"},
)

OREBRO = Site(
    name="orebro",
    label="Örebro University (own listing)",
    employer="Örebro University",
    city="Örebro",
    installation="I003/354",
    lists=[(5, "43a1fbd05a0e84d542a937e3454d48f8", "UK")],
    referer="https://www.oru.se/",
)

SITES = (CHALMERS, LIU, LULEA, OREBRO)
