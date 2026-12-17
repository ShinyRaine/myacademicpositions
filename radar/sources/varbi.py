"""University vacancy listings served by Varbi: Lund, Uppsala, Umeå.

<school>.varbi.com/en/ server-renders the whole open list on one page (146
adverts at Lund on 2026-12-17), one <tr> per advert with cells classed
pos-title, pos-town, pos-subcompany (faculty and department) and pos-ends
(the ISO application deadline). Swedish- and English-language adverts share
the list. The advert page has the prose in `div.job-desc` under an <h1>, and a
`table.quick-info` of <th>label</th><td>value</td> rows carrying the
reference number, the contact people, the published date and the deadline.

robots.txt names a handful of SEO crawlers and says nothing about anyone
else; the shared 1.2 s request gap applies here too.
"""
from __future__ import annotations

import html
import re

from .. import http, parse

_ROW_ID = re.compile(r"what:job/jobID:(\d+)/?\"[^>]*>\s*(.*?)\s*</a>", re.S)
_TOWN = re.compile(r'class="[^"]*pos-town[^"]*"[^>]*>(.*?)</td>', re.S)
_SUBCOMPANY = re.compile(r'class="[^"]*pos-subcompany[^"]*"[^>]*>(.*?)</td>', re.S)
_ENDS = re.compile(r'class="[^"]*pos-ends[^"]*"[^>]*>.*?(\d{4}-\d{2}-\d{2})', re.S)
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)
_BODY = re.compile(r'<div[^>]*class="[^"]*job-desc[^"]*"[^>]*>', re.I)
_QUICK = re.compile(r'<table[^>]*class="[^"]*quick-info[^"]*"[^>]*>(.*?)</table>', re.S | re.I)
_PAIR = re.compile(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", re.S | re.I)


class Site:
    """One university's Varbi listing, exposing the source interface."""

    def __init__(self, *, name: str, label: str, employer: str, city: str, subdomain: str):
        self.NAME = name
        self.LABEL = label
        self.EMPLOYER = employer
        self.CITY = city
        self.base = f"https://{subdomain}.varbi.com/en"

    @property
    def list_url(self) -> str:
        return f"{self.base}/"

    def ad_url(self, job_id: str) -> str:
        return f"{self.base}/what:job/jobID:{job_id}/"

    def list_ads(self) -> list[dict]:
        out = []
        for row in rows(http.get(self.list_url)):
            row["url"] = self.ad_url(row["id"])
            out.append(row)
        return out

    def fetch(self, ad: dict) -> dict | None:
        page = http.get(ad["url"])
        m = _H1.search(page)
        # Some adverts render an empty <h1>; the list row still has the title.
        title = (parse.clean_text(m.group(1)).strip() if m else "") or ad.get("title", "")
        if not title:
            return None

        q = quick_info(page)
        body = parse.clean_text(parse.block(page, _BODY))
        return parse.record(
            id=ad["id"],
            url=ad["url"],
            source=self.NAME,
            title=title,
            # Varbi adverts open with a description of the workplace, which is
            # the nearest thing to an abstract they have.
            summary=" ".join(body.split("\n")[:3])[:600],
            body=body,
            employer=self.EMPLOYER,
            city=q.get("city") or ad.get("city") or self.CITY,
            country=q.get("country") or "Sweden",
            posted=parse.iso(q.get("published")),
            deadline=parse.iso(ad.get("deadline")) or parse.iso(q.get("last application date")),
            employment_type=q.get("type of employment", ""),
            contact=q.get("contact", ""),
            department=ad.get("department", ""),
            reference=q.get("reference number", ""),
        )


def rows(page: str) -> list[dict]:
    """One dict per advert row of a Varbi list page, without the URL."""
    out, seen = [], set()
    for part in re.split(r"<tr\b", page, flags=re.I)[1:]:
        m = _ROW_ID.search(part)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        town = _TOWN.search(part)
        sub = _SUBCOMPANY.search(part)
        ends = _ENDS.search(part)
        out.append({
            "id": m.group(1),
            "title": html.unescape(parse.clean_text(m.group(2))).strip(),
            "city": parse.clean_text(town.group(1)).strip() if town else "",
            "department": parse.clean_text(sub.group(1)).strip() if sub else "",
            "deadline": ends.group(1) if ends else None,
        })
    return out


def quick_info(page: str) -> dict[str, str]:
    """The advert's quick-info table as {lower-cased label: value}."""
    m = _QUICK.search(page)
    if not m:
        return {}
    out = {}
    for label, value in _PAIR.findall(m.group(1)):
        key = parse.clean_text(label).strip().lower()
        # Contact cells list one person per line; keep them on one line.
        text = re.sub(r"\s*\n\s*", "; ", parse.clean_text(value).strip())
        if key:
            out[key] = text
    return out


LUND = Site(name="lund", label="Lund University (own listing)",
            employer="Lund University", city="Lund", subdomain="lu")
UPPSALA = Site(name="uppsala", label="Uppsala University (own listing)",
               employer="Uppsala University", city="Uppsala", subdomain="uu")
UMEA = Site(name="umea", label="Umeå University (own listing)",
            employer="Umeå University", city="Umeå", subdomain="umu")

SITES = (LUND, UPPSALA, UMEA)
