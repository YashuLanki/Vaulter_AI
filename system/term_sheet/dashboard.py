"""
The mini term sheet as a page: one self-contained web page beside each saved
workbook, rebuilt from the workbook on every save (team request, 2026-10-12:
"a dashboard rather than the current format", with Excel one click away).

The workbook stays the record. The page is a VIEW of it: nothing here is
worked out, every figure and date is read from a cell, and anything derived
(days counted from today, a verdict tally) says so on the page. One source,
so the page can never disagree with the Excel file, and "export to Excel" is
the file that already exists.

It holds real deal data, so it is a file in the team folder, opened from
OneDrive like the screening report, and is never published as a web page.
No external resources: it must open on a laptop with no network.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path

from term_sheet import sheet as _sheet

TEMPLATE = Path(__file__).with_name("dashboard_template.html")

_MONEY = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)\s*(million|m\b)?", re.I)
_ACRES = re.compile(r"([\d,]+(?:\.\d+)?)\s*(?:gross |net |usable |total )?acres?", re.I)
_DATE = re.compile(
    r"(?<![\d/])(?:(January|February|March|April|May|June|July|August|September|October|November|"
    r"December)\s+(\d{1,2}),?\s+(\d{4})|(\d{1,2})\s+(January|February|March|April|May|June|July|"
    r"August|September|October|November|December),?\s+(\d{4})|(\d{1,2})/(\d{1,2})/(\d{4})|"
    r"(\d{4})-(\d{2})-(\d{2}))(?![\d/])")
_MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July",
                                      "August", "September", "October", "November", "December"], 1)}
# What a row's text means, from its first words. Matched longest first.
_STATES = [("needs input", "gap"), ("not provided", "open"), ("not completed", "open"),
           ("not received", "open"), ("not drafted", "open"), ("not approved", "open"),
           ("not established", "open"), ("not determined", "open"), ("not estimated", "open"),
           ("not current", "open"), ("not confirmed", "unknown"), ("not verified", "unknown"),
           ("not applicable", "na"), ("no amendment", "unknown"), ("only the signed", "filled"),
           ("not on file", "unknown"), ("none", "unknown"), ("yes", "ok"), ("low risk", "ok"),
           ("confirmed", "ok"), ("complete", "ok"), ("signed copy", "ok"), ("executed", "ok"),
           ("recorded", "ok")]
_FLAGS = re.compile(r"does not match|must be reconciled|needs reconcil|disagree|not legible|"
                    r"has (now )?passed|unresolved|cannot be relied|conflict", re.I)


def _state(text: str, kind: str) -> str:
    low = (text or "").strip().lower()
    if not low or set(low) <= {"_"}:
        return "blank"
    for prefix, state in _STATES:
        if low.startswith(prefix):
            return state
    return "filled"


def _dates_in(text: str) -> list[_dt.date]:
    out = []
    for m in _DATE.finditer(text or ""):
        try:
            if m.group(1):
                out.append(_dt.date(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2))))
            elif m.group(5):
                out.append(_dt.date(int(m.group(6)), _MONTHS[m.group(5)], int(m.group(4))))
            elif m.group(7):
                out.append(_dt.date(int(m.group(9)), int(m.group(7)), int(m.group(8))))
            else:
                out.append(_dt.date(int(m.group(10)), int(m.group(11)), int(m.group(12))))
        except ValueError:
            continue
    return out


def _money(text: str, largest: bool = False) -> str:
    """The first dollar figure in the text, or the largest (a total sits beside its per-acre rate)."""
    ms = list(_MONEY.finditer(text or ""))
    if not ms:
        return ""
    # The latest settlement figure, where the row names one, is the price the
    # rules say leads; else the largest, since a total sits beside its rate.
    after = [m for m in ms if re.search(r"settlement", (text or "")[:m.start()], re.I)]
    if largest and after:
        ms = after[-1:]
    elif largest:
        def val(m):
            try:
                return float(m.group(1).replace(",", "")) * (1_000_000 if m.group(2) else 1)
            except ValueError:
                return 0
        ms.sort(key=val, reverse=True)
    m = ms[0]
    return "$" + m.group(1).rstrip(",.") + (" million" if m.group(2) else "")


_PER_ACRE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(?:per|an|/|a)\s*(?:usable |net |gross )?acre", re.I)


def _per_acre(text: str) -> str:
    """Only a figure the row itself calls per acre; a price quoted in passing is not one."""
    m = _PER_ACRE.search(text or "")
    return ("$" + m.group(1)) if m else ""


def _acres(text: str) -> str:
    m = _ACRES.search(text or "")
    return (m.group(1) + " acres") if m else ""


def _logo(path: Path) -> str:
    """The workbook's own logo (the one picture in it), as data the page can embed."""
    import base64
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            media = [n for n in z.namelist() if n.startswith("xl/media/")]
            if not media:
                return ""
            name = media[0]
            kind = "png" if name.lower().endswith(".png") else "jpeg"
            data = z.read(name)
            # The picture file carries a two-pixel dark frame on its edges that
            # Excel's picture style hides and a browser shows (owner, 2026-10-13:
            # "get rid of the black border line"). Trimmed here, never in the file.
            try:
                import io
                from PIL import Image
                im = Image.open(io.BytesIO(data))
                w, h = im.size
                if w > 20 and h > 20:
                    im = im.crop((4, 4, w - 4, h - 4))
                    buf = io.BytesIO()
                    im.save(buf, format="PNG")
                    data, kind = buf.getvalue(), "png"
            except Exception:
                pass
            return f"data:image/{kind};base64," + base64.b64encode(data).decode("ascii")
    except (OSError, zipfile.BadZipFile):
        return ""


def read_workbook(path: Path) -> dict:
    """Every answerable row of every tab, with what it says."""
    import openpyxl
    rows = _sheet.template_rows()
    wb = openpyxl.load_workbook(path, read_only=True)
    # The page is named after the site (its Property / Project Name row), falling
    # back to the property's folder (owner, 2026-10-13: "the title should be
    # simplified"; 2026-11-03: "should be the name of the site"), and carries the
    # workbook's own logo so it looks like the sheet.
    out = {"tabs": {}, "title": "", "file": path.name, "folder": path.parent.name, "logo": _logo(path)}
    try:
        ov = wb["Overview"]
        for r in range(1, 8):
            v = ov.cell(r, 1).value
            if v and str(v).strip().upper().endswith("MINI TERM SHEET"):
                out["title"] = str(v).strip()
                break
        by_tab: dict[str, list] = {}
        for tab in _sheet.TABS:
            if tab not in wb.sheetnames:
                continue
            ws = wb[tab]
            cells = {}
            for row in ws.iter_rows(min_row=1, max_col=3):
                for c in row:
                    if c.value is not None:
                        cells[(c.row, c.column)] = str(c.value).strip()
            for r in rows:
                if r["tab"] != tab:
                    continue
                if r["kind"] == "todo":
                    by_tab.setdefault(tab, []).append({"label": r["label"], "section": r["section"],
                                                       "kind": "todo", "value": "", "state": "todo"})
                    continue
                val = cells.get((r["row"], 2), "")
                src = cells.get((r["row"], 3), "") if r.get("has_source") else ""
                by_tab.setdefault(tab, []).append({
                    "label": r["label"], "section": r["section"], "kind": r["kind"], "key": r["key"],
                    "value": "" if _sheet._is_blank_line(val) else val, "source": src,
                    "state": _state(val, r["kind"]), "flag": bool(_FLAGS.search(val or ""))})
        out["tabs"] = by_tab
    finally:
        wb.close()
    return out


def _find(rows: list, label: str) -> str:
    for r in rows:
        if r["label"].lower().startswith(label.lower()):
            return r["value"]
    return ""


def build_payload(book: dict, today: _dt.date | None = None) -> dict:
    """What the page shows, all read from the workbook; derived bits say so."""
    today = today or _dt.date.today()
    ov = book["tabs"].get("Overview", [])
    legal = book["tabs"].get("Legal", [])
    dd = book["tabs"].get("Due Diligence", [])
    pf = book["tabs"].get("Proforma", [])
    name = _find(ov, "Property / Project Name") or book["title"].replace(" MINI TERM SHEET", "").title()
    price_text = _find(ov, "Purchase Price Total")
    low = price_text.lower()
    status, since = "", ""
    years = re.findall(r"(?<!\d)(19\d\d|20\d\d)(?!\d)", price_text)
    if low.startswith("current transaction price not provided") or "acquired" in low or "purchased" in low:
        status, since = "Owned", (years[0] if years else "")
    elif ("under contract" in low or "contract price" in low or "being acquired" in low
          or ("agreement" in low and ("buyer" in low or "purchaser" in low))):
        status = "Under contract"

    figures = [
        {"label": "Purchase price", "value": _money(price_text, largest=True) or "not given", "note": "Overview, Purchase Price Total"},
        {"label": "Price per acre", "value": _per_acre(_find(ov, "Price per Acre")) or "not given", "note": "Overview, Price per Acre"},
        {"label": "Parcel size", "value": _acres(_find(ov, "Parcel Size")) or "not given", "note": "Overview, Parcel Size"},
    ]
    closing = _find(legal, "Closing Date")
    cd = _dates_in(closing)
    figures.append({"label": "Closing date" if status != "Owned" else "Purchase closed",
                    "value": cd[0].strftime("%B %d, %Y").replace(" 0", " ") if cd else "not given",
                    "note": "Legal, Closing Date"})

    glance = [(l, _find(ov, l)) for l in ("Owner", "Seller Contact", "Location", "County", "APN(s)",
                                           "Current Zoning", "Lot Size", "Price per Lot")]
    glance = [{"label": l, "value": v} for l, v in glance if v]

    # Dates on the Legal tab, each with the row it sits in: deadlines ahead
    # for a deal in progress, history for an owned property.
    events = []
    for r in legal:
        if r["state"] in ("blank", "unknown", "gap"):
            continue
        for d in _dates_in(r["value"]):
            events.append({"date": d.isoformat(), "label": r["label"], "section": r["section"],
                           "text": r["value"][:160], "ahead": d >= today,
                           "days": (d - today).days})
    seen, uniq = set(), []
    for e in sorted(events, key=lambda e: (e["date"], e["label"])):
        k = (e["date"], e["label"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    events = uniq
    # The dates to lead with: what is coming for a deal in progress; for an
    # owned property, how the purchase ran (the first pick led with the
    # newest title commitment, which is not a key date of anything).
    ahead = [e for e in events if e["ahead"]][:6]
    purchase = [e for e in events if re.search(r"purchase|closing", e["section"], re.I)]
    key_dates = ahead or purchase[:6] or events[-4:]

    # What needs a person: the yellow rows, every "Not provided", a flagged
    # figure, and the diligence items the report says are not done.
    attention = []
    for r in ov:
        if r["state"] == "gap":
            attention.append({"what": r["label"] + " is still needed", "where": "Overview", "kind": "gap"})
    for tab, rs in (("Legal", legal), ("Due Diligence", dd), ("Proforma", pf)):
        for r in rs:
            if r.get("flag"):
                hit = next((x.strip() for x in re.split(r"(?<=[.!?])\s+", r["value"]) if _FLAGS.search(x)), r["value"])
                attention.append({"what": r["label"] + ": " + hit[:220], "where": tab, "kind": "flag"})
            elif r["state"] == "open" and tab != "Legal":
                attention.append({"what": r["label"] + ": " + r["value"][:160], "where": tab, "kind": "open"})
            elif r["state"] == "open" and r["value"].lower().startswith("not provided"):
                attention.append({"what": r["label"] + " not provided", "where": tab, "kind": "open"})

    counts = {"ok": 0, "open": 0, "unknown": 0, "filled": 0, "na": 0}
    for r in dd:
        counts[r["state"] if r["state"] in counts else "filled"] += 1
    legal_filled = sum(1 for r in legal if r["state"] not in ("blank", "unknown"))
    pf_filled = sum(1 for r in pf if r["state"] not in ("blank", "unknown"))

    return {
        # The site's own name from the sheet (owner, 2026-11-03: a page saved in a test folder
        # was titled after the folder); the folder only when the sheet has none or it runs long.
        "name": name if name and len(name) <= 45 else (book.get("folder") or name),
        "title": book["title"], "file": book["file"], "site": _site(name, book.get("folder", "")),
        "logo": book.get("logo", ""), "status": status, "since": since,
        "built": today.isoformat(), "figures": figures, "glance": glance, "events": events,
        "key_dates": key_dates, "key_dates_title": "Next dates" if ahead else "How the purchase ran",
        "attention": attention,
        "progress": [
            {"tab": "Due Diligence", "done": sum(1 for r in dd if r["state"] != "blank"), "of": len(dd),
             "note": f"{counts['ok']} confirmed, {counts['open']} open, {counts['unknown']} not confirmed"},
            {"tab": "Legal", "done": legal_filled, "of": len(legal), "note": "steps with a fact on them"},
            {"tab": "Proforma", "done": pf_filled, "of": len(pf), "note": "rows with a figure or note"},
        ],
        "tabs": book["tabs"],
    }


# Words a site's name and a sheet's name may differ by without being different places.
_STOP = {"rmg", "llc", "lp", "lllp", "llp", "inc", "the", "of", "and", "investors", "investments",
         "investment", "holdings", "holding", "properties", "property", "partners", "ltd", "co"}


def _tokens(name: str) -> frozenset:
    s = str(name or "").lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", lambda m: " " + m.group(0)[1:-1] + " ", s)
    return frozenset(t for t in re.findall(r"[a-z]+|\d+", s) if t not in _STOP)


def _phrase(s: str) -> str:
    return " " + " ".join(re.findall(r"[a-z]+|\d+", str(s).lower().replace("&", " and "))) + " "


def _site(name: str, folder: str) -> dict | None:
    """
    A Google Earth link from the team's hand-checked locations
    (property_coordinates.csv, the table proximity uses); never a location
    worked out from a name, which was measured wrong 5 times in 8. A sheet
    matching two locations equally gets no link. "rough" marks a location known
    only to the town. Moved here from the deal tracker's page code, which was
    removed on 2026-11-24; the matching is unchanged: an exact name wins,
    otherwise every word of the shorter name must be in the longer one (numbers
    count, so "Oak 40" never matches "Oak 80"), or the site's whole name sits
    in the sheet's name as a phrase.
    """
    try:
        import config
        from pipeline import property_coordinates as PC
        coords = PC.load_coordinates(config.DATA_DIR)
    except Exception:
        return None
    names = [n for n in [name or folder, folder if folder and name else ""] if n]
    have = [_tokens(n) for n in names]
    found = []
    for key, c in coords.items():
        want = _tokens(key)
        if not want:
            continue
        hit = want in have
        for t in have:
            if hit or not t:
                continue
            small, big = (want, t) if len(want) <= len(t) else (t, want)
            hit = len(small) >= 2 and small <= big
        if not hit and len(want) >= 2:
            hit = any(_phrase(key) in _phrase(n) for n in names)
        if hit:
            found.append((max(len(want & t) for t in have), c["lat"], c["lon"], c["precision"] == "city", key))
    if not found:
        return None
    found.sort(reverse=True)
    if len(found) == 1 or found[0][0] > found[1][0] or found[0][1:4] == found[1][1:4]:
        _, lat, lon, rough, _key = found[0]
        # The location's names that matched best: one, or several sharing that location (owner, 2026-12-01:
        # several sites can share one location, so the 3D page is chosen by name, never by location alone).
        keys = [f[4] for f in found if f[0] == found[0][0] and f[1:4] == found[0][1:4]]
        keys = [k for k in keys if _tokens(k) in have] or keys      # an exact name wins
        page, file = _page(keys, lat, lon)
        if page:
            # Owner, 2026-12-01: one "View Site" link to the site's 3D page replaces View site and Outline.
            # The page opens it from the synced folder by `file` when it can, else from `url` (a download).
            return {"url": page, "rough": False, "page": True, "file": file}
        out = {"url": f"https://earth.google.com/web/search/{lat},{lon}", "rough": rough}
        outline = _outline(lat, lon)
        if outline:
            out["outline"] = outline
        return out
    return None


def _portfolio_list(file_name: str) -> list:
    """The sites in one of the team folder's 'Smartsheet Portfolio' lists ('site pages.json', 'site
    outlines.json'), kept there by the team (Copilot's deal tracker reads the same files); [] when absent."""
    try:
        import config
        data = json.loads((Path(config.SMARTSHEET_PORTFOLIO_DIR) / file_name).read_text(encoding="utf-8-sig"))
        sites = data.get("sites") if isinstance(data, dict) else None
        return sites if isinstance(sites, list) else []
    except (OSError, ValueError, AttributeError, ImportError):
        return []


def _outline(lat: float, lon: float) -> str:
    """The web address of the site's Google Earth outline (.kmz), matched by the same location; ''."""
    for s in _portfolio_list("site outlines.json"):
        try:
            if abs(float(s["lat"]) - lat) < 1e-6 and abs(float(s["lon"]) - lon) < 1e-6 \
                    and str(s.get("url", "")).startswith("https://"):
                return str(s["url"])
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return ""


def _page(keys: list, lat: float, lon: float) -> tuple:
    """(web address, file under 'Smartsheet Portfolio') of the site's 3D page: the entry for that location
    whose coordinates-table name is one matched. Several leading to different pages give ('', '')."""
    found = set()
    for s in _portfolio_list("site pages.json"):
        try:
            if (str(s.get("coords_name", "")) in keys and abs(float(s["lat"]) - lat) < 1e-6
                    and abs(float(s["lon"]) - lon) < 1e-6 and str(s.get("url", "")).startswith("https://")):
                found.add((str(s["url"]), str(s.get("file") or "")))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return found.pop() if len(found) == 1 else ("", "")


def write_dashboard(xlsx: Path, today: _dt.date | None = None) -> Path:
    """Build the page beside the workbook and return its path."""
    book = read_workbook(xlsx)
    payload = build_payload(book, today)
    html = TEMPLATE.read_text(encoding="utf-8")
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("/*__DATA__*/", "const DATA=" + data + ";")
    html = html.replace("__TITLE__", _esc(payload["name"]) + " mini term sheet")
    out = xlsx.with_suffix(".html")
    tmp = out.with_name("~tmp_" + out.name)
    tmp.write_text(html, encoding="utf-8")
    try:
        tmp.replace(out)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise _sheet.SheetOpenError(f"{out.name} is open and cannot be replaced; close it and save again.") from None
    return out


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
