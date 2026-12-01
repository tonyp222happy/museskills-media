#!/usr/bin/env python3
"""Sort coupons/vouchers by expiry urgency and value, and filter by merchant."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path


def parse_date(raw: str | None) -> date | None:
    if raw is None:
        return None
    token = str(raw).strip()
    if not token:
        return None
    m = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})[日號]?$", token)
    if m:
        y, mo, d = (int(g) for g in m.groups())
    else:
        m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", token)
        if m:
            y, mo, d = (int(g) for g in m.groups())
        else:
            m = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", token)
            if not m:
                return None
            d, mo, y = (int(g) for g in m.groups())
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def sort_coupons(coupons: list[dict], reference: date, *, within_days: int = 7, merchant_filter: str = "") -> dict:
    use_soon: list[dict] = []
    later: list[dict] = []
    no_expiry: list[dict] = []
    expired: list[dict] = []

    mq = (merchant_filter or "").strip().casefold()

    for raw in coupons:
        merchant = str(raw.get("merchant") or "").strip()
        if not merchant:
            continue
        if mq and mq not in merchant.casefold():
            continue

        value_hkd = float(raw.get("value_hkd") or 0)
        expiry = parse_date(raw.get("expiry_date"))
        entry = {
            "merchant": merchant,
            "title": str(raw.get("title") or "").strip() or merchant,
            "value_hkd": value_hkd,
            "condition": str(raw.get("condition") or "未列明").strip() or "未列明",
            "source_type": str(raw.get("source_type") or "未列明").strip() or "未列明",
            "expiry_date": expiry.isoformat() if expiry else None,
        }
        if expiry is None:
            no_expiry.append(entry)
            continue

        days_left = (expiry - reference).days
        entry["days_left"] = days_left
        if days_left < 0:
            entry["days_overdue"] = -days_left
            expired.append(entry)
        else:
            entry["reminders"] = [
                (expiry - timedelta(days=7)).isoformat(),
                (expiry - timedelta(days=1)).isoformat(),
            ]
            if days_left <= within_days:
                use_soon.append(entry)
            else:
                later.append(entry)

    priority_key = lambda c: (c["expiry_date"], -c["value_hkd"], c["merchant"])
    use_soon.sort(key=priority_key)
    later.sort(key=priority_key)
    expired.sort(key=lambda c: (c["expiry_date"], c["merchant"]))
    no_expiry.sort(key=lambda c: (-c["value_hkd"], c["merchant"]))

    return {
        "reference_date": reference.isoformat(),
        "within_days": within_days,
        "merchant_filter": merchant_filter or None,
        "use_soon": use_soon,
        "later": later,
        "no_expiry": no_expiry,
        "expired": expired,
    }


def render_text(res: dict) -> str:
    lines = [f"優惠券清單（參考日期：{res['reference_date']}，{res['within_days']} 日內優先用）", ""]
    lines.append("快到期優先用：")
    if res["use_soon"]:
        for c in res["use_soon"]:
            when = "今日到期" if c["days_left"] == 0 else f"剩 {c['days_left']} 日"
            lines.append(f"  - [{c['expiry_date']} {when}] {c['merchant']}｜{c['title']}（面值 HK${c['value_hkd']:g}｜條件：{c['condition']}）")
    else:
        lines.append("  無")
    lines.append("")
    lines.append("遲啲先到期：")
    for c in res["later"]:
        lines.append(f"  - [{c['expiry_date']} 剩 {c['days_left']} 日] {c['merchant']}｜{c['title']}")
    if not res["later"]:
        lines.append("  無")
    lines.append("")
    lines.append("到期日未列明（唔好估）：")
    for c in res["no_expiry"]:
        lines.append(f"  - {c['merchant']}｜{c['title']}")
    if not res["no_expiry"]:
        lines.append("  無")
    lines.append("")
    lines.append("已過期：")
    for c in res["expired"]:
        lines.append(f"  - [{c['expiry_date']} 過期 {c['days_overdue']} 日] {c['merchant']}｜{c['title']}")
    if not res["expired"]:
        lines.append("  無")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sort coupons by expiry date and value.")
    parser.add_argument("file", help="JSON file of coupons")
    parser.add_argument("--reference-date", default=None, help="YYYY-MM-DD (default today)")
    parser.add_argument("--within-days", type=int, default=7)
    parser.add_argument("--merchant", default="", help="Optional merchant filter")
    parser.add_argument("--format", choices=["json", "text"], default="json")
    args = parser.parse_args(argv)

    ref = parse_date(args.reference_date) if args.reference_date else date.today()
    if ref is None:
        print(f"Cannot parse --reference-date: {args.reference_date}", file=sys.stderr)
        return 2
    path = Path(args.file)
    if not path.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    res = sort_coupons(json.loads(path.read_text(encoding="utf-8")), ref, within_days=args.within_days, merchant_filter=args.merchant)
    print(render_text(res) if args.format == "text" else json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
