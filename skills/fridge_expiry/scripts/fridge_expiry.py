#!/usr/bin/env python3
"""Sort a fridge inventory by expiry date and suggest what to eat first.

Input: one inventory file, JSON or CSV.
  JSON: a list of objects, each with "name" and optional "quantity",
        "expiry_date" and "location". A top-level {"items": [...]} object
        is also accepted.
  CSV: header row with columns name, quantity, expiry_date, location
        (quantity and location are optional; only name is required).

Output: three lists, all ordered by expiry date (earliest first), then
by name:
  - eat_first: items expiring within --within-days (default 7) of the
    reference date, including items expiring today (0 days left).
  - expired: items whose expiry date is before the reference date.
    These are NOT in eat_first; they go on the next shopping list.
  - no_expiry: items with no expiry date, or a date that cannot be
    parsed. Reported as 未列明, never guessed.
Items expiring after the window are listed under "later" so nothing
is silently dropped.

An expiry date is never invented: a missing or unparseable date lands
in no_expiry, and the item is never placed in eat_first or expired.

Usage:
  python3 scripts/fridge_expiry.py references/samples/fridge-1.json
  python3 scripts/fridge_expiry.py references/samples/fridge-2.csv --reference-date 2026-11-08
  python3 scripts/fridge_expiry.py references/samples/fridge-1.json --within-days 7 --format text
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

MONTHS_EN = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7,
    "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12,
    "december": 12,
}


def parse_date(raw):
    """Parse one expiry-date string into a date, or return None.

    Accepted formats (day-first for slashed dates, the HK convention):
      2026-11-10, 2026/11/10, 2026年11月10日, 10/11/2026,
      10 Nov 2026, Nov 10, 2026.
    Anything else returns None: the date is reported as 未列明, never
    guessed from a nearby or partial value.
    """
    if raw is None:
        return None
    token = str(raw).strip()
    if not token:
        return None
    match = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})[日號]?$", token)
    if match:
        year, month, day = (int(g) for g in match.groups())
    else:
        match = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", token)
        if match:
            year, month, day = (int(g) for g in match.groups())
        else:
            match = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", token)
            if match:
                # Day-first: DD/MM/YYYY.
                day, month, year = (int(g) for g in match.groups())
            else:
                match = re.match(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$", token)
                if match:
                    day = int(match.group(1))
                    month = MONTHS_EN.get(match.group(2).lower())
                    year = int(match.group(3))
                    if month is None:
                        return None
                else:
                    match = re.match(r"^([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})$", token)
                    if not match:
                        return None
                    month = MONTHS_EN.get(match.group(1).lower())
                    if month is None:
                        return None
                    day = int(match.group(2))
                    year = int(match.group(3))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def load_inventory(path):
    """Read one inventory file into a list of item dicts."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("items", [])
        if not isinstance(data, list):
            raise ValueError("JSON inventory must be a list of items, or an object with an 'items' list.")
        items = []
        for entry in data:
            if not isinstance(entry, dict):
                raise ValueError("Each JSON inventory entry must be an object.")
            items.append(
                {
                    "name": _clean(entry.get("name")),
                    "quantity": _clean(entry.get("quantity")),
                    "expiry_date": _clean(entry.get("expiry_date")),
                    "location": _clean(entry.get("location")),
                }
            )
        return items
    if path.suffix.lower() == ".csv":
        reader = csv.DictReader(text.splitlines())
        if reader.fieldnames is None or "name" not in [f.strip() for f in reader.fieldnames]:
            raise ValueError("CSV inventory needs a header row with a 'name' column.")
        items = []
        for row in reader:
            keyed = {(k.strip() if k else ""): v for k, v in row.items()}
            items.append(
                {
                    "name": _clean(keyed.get("name")),
                    "quantity": _clean(keyed.get("quantity")),
                    "expiry_date": _clean(keyed.get("expiry_date")),
                    "location": _clean(keyed.get("location")),
                }
            )
        return items
    raise ValueError("Inventory file must be .json or .csv.")


def sort_items(items, reference, within_days):
    """Split items into eat_first / expired / no_expiry / later.

    eat_first: 0 <= days_left <= within_days, earliest expiry first.
    expired: days_left < 0, earliest expiry first (most overdue first).
    no_expiry: no parseable expiry date.
    later: days_left > within_days.
    """
    eat_first = []
    expired = []
    no_expiry = []
    later = []
    for item in items:
        name = item["name"]
        expiry = parse_date(item["expiry_date"])
        entry = {
            "name": name,
            "quantity": item["quantity"],
            "expiry_date": expiry.isoformat() if expiry else None,
            "location": item["location"],
        }
        if expiry is None:
            entry["expiry_date"] = None
            no_expiry.append(entry)
            continue
        days_left = (expiry - reference).days
        entry["days_left"] = days_left
        if days_left < 0:
            entry["days_overdue"] = -days_left
            expired.append(entry)
        elif days_left <= within_days:
            eat_first.append(entry)
        else:
            later.append(entry)
    key = lambda e: (e["expiry_date"], e["name"])
    eat_first.sort(key=key)
    expired.sort(key=key)
    later.sort(key=key)
    no_expiry.sort(key=lambda e: e["name"])
    shopping_list = [
        {"name": e["name"], "quantity": e["quantity"]} for e in expired
    ]
    return {
        "reference_date": reference.isoformat(),
        "within_days": within_days,
        "eat_first": eat_first,
        "expired": expired,
        "shopping_list": shopping_list,
        "no_expiry": no_expiry,
        "later": later,
    }


def render_text(result):
    lines = [f"參考日期：{result['reference_date']}（{result['within_days']} 日內到期）", ""]
    lines.append("食先（按到期日由早到遲）：")
    if result["eat_first"]:
        for e in result["eat_first"]:
            when = "今日到期" if e["days_left"] == 0 else f"剩 {e['days_left']} 日"
            qty = f"（{e['quantity']}）" if e["quantity"] else ""
            loc = f"［{e['location']}］" if e["location"] else ""
            lines.append(f"  {e['expiry_date']} {when} — {e['name']}{qty}{loc}")
    else:
        lines.append("  無")
    lines.append("")
    lines.append("已過期（唔好食，加入下次買餸清單）：")
    if result["expired"]:
        for e in result["expired"]:
            qty = f"（{e['quantity']}）" if e["quantity"] else ""
            lines.append(f"  {e['expiry_date']} 過期 {e['days_overdue']} 日 — {e['name']}{qty}")
    else:
        lines.append("  無")
    lines.append("")
    lines.append("下次買餸清單（已過期要補買）：")
    if result["shopping_list"]:
        for s in result["shopping_list"]:
            qty = f"（{s['quantity']}）" if s["quantity"] else ""
            lines.append(f"  {s['name']}{qty}")
    else:
        lines.append("  無")
    lines.append("")
    lines.append("到期日未列明（唔好估）：")
    if result["no_expiry"]:
        for e in result["no_expiry"]:
            qty = f"（{e['quantity']}）" if e["quantity"] else ""
            loc = f"［{e['location']}］" if e["location"] else ""
            lines.append(f"  {e['name']}{qty}{loc}")
    else:
        lines.append("  無")
    lines.append("")
    lines.append("遲啲先到期：")
    if result["later"]:
        for e in result["later"]:
            qty = f"（{e['quantity']}）" if e["quantity"] else ""
            lines.append(f"  {e['expiry_date']} 剩 {e['days_left']} 日 — {e['name']}{qty}")
    else:
        lines.append("  無")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Sort a fridge inventory by expiry date: eat-first list, expired items, and the next shopping list."
    )
    parser.add_argument("file", help="Inventory file (JSON or CSV)")
    parser.add_argument(
        "--reference-date",
        default=None,
        help="Reference date YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--within-days",
        type=int,
        default=7,
        help="Days ahead that count as expiring soon (default 7)",
    )
    parser.add_argument(
        "--format",
        choices=["json", "text"],
        default="json",
        help="Output format (default json)",
    )
    args = parser.parse_args(argv)
    if args.within_days < 0:
        print("--within-days must be 0 or more.", file=sys.stderr)
        return 2
    if args.reference_date:
        reference = parse_date(args.reference_date)
        if reference is None:
            print(f"Cannot parse --reference-date: {args.reference_date}", file=sys.stderr)
            return 2
    else:
        reference = date.today()
    path = Path(args.file)
    if not path.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    try:
        items = load_inventory(path)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"Cannot read inventory {args.file}: {exc}", file=sys.stderr)
        return 1
    unnamed = [i for i in items if not i["name"]]
    if unnamed:
        print(f"Inventory has {len(unnamed)} item(s) with no name; they are skipped.", file=sys.stderr)
        items = [i for i in items if i["name"]]
    result = sort_items(items, reference, args.within_days)
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
