#!/usr/bin/env python3
"""Check a suspicious SMS/WhatsApp/email against HK anti-scam rules.

Evaluates six concrete checks:
1. Sender ID format (HK registered SMS senders start with '#', SF Express no-SMS notice).
2. Embedded URLs (shorteners, IP links, lookalike/suspicious non-official domains).
3. Urgency / fear pressure cues.
4. Sensitive-credential or risky-action requests (password, OTP, APK, screen-share, NFC).
5. Official verification guidance (CyberDefender / official app).
6. Immediate response guidance if already compromised (bank freeze + 18222).

Never claims 100% safety: low-signal messages still return a verification reminder.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s<>\"'）)」]+", re.IGNORECASE)

SHORTENER_DOMAINS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "is.gd",
    "cutt.ly",
    "reurl.cc",
    "shorturl.at",
    "t.ly",
}

OFFICIAL_DOMAINS = {
    "hsbc": {"hsbc.com.hk", "www.hsbc.com.hk"},
    "bochk": {"bochk.com", "www.bochk.com"},
    "icbc": {"icbcasia.com", "www.icbcasia.com"},
    "hangseng": {"hangseng.com", "www.hangseng.com"},
    "sf": {"sf-express.com", "www.sf-express.com", "htm.sf-express.com"},
    "gov": {"gov.hk", "www.gov.hk", "ird.gov.hk", "www.ird.gov.hk"},
}

BRAND_HINTS = {
    "hsbc": ("hsbc", "滙豐", "匯豐"),
    "bochk": ("bochk", "中銀", "中國銀行"),
    "icbc": ("icbc", "工銀"),
    "hangseng": ("hangseng", "hang seng", "恒生", "恆生"),
    "sf": ("sf express", "sf-express", "順豐"),
    "gov": ("稅務局", "政府", "易通行", "hketoll", "香港郵政", "hongkong post", "入境處"),
}

URGENCY_PATTERNS = [
    r"即刻",
    r"立即",
    r"馬上",
    r"限時",
    r"24\s*小時",
    r"48\s*小時",
    r"凍結",
    r"停用",
    r"取消資格",
    r"逾期",
    r"最後通知",
    r"戶口異常",
    r"帳戶異常",
    r"無法派送",
    r"貨件損壞",
    r"退款期限",
]

SENSITIVE_PATTERNS = [
    (r"(?:密碼|password|pin|登入資料)", "要求提供密碼或登入資料"),
    (r"(?:otp|一次性密碼|驗證碼|保安編碼)", "索取一次性密碼（OTP）／驗證碼"),
    (r"(?:cvv|信用卡號碼|卡背面)", "索取信用卡資料"),
    (r"(?:nfc|貼近手機|拍卡)", "要求將實體卡貼近手機做 NFC 操作"),
    (r"(?:apk|下載.*程式|安裝.*app|遠端控制|anydesk|teamviewer)", "誘導下載不明程式或遠端控制"),
    (r"(?:視像|共享畫面|screen\s*share|直播操作)", "要求視像或共享畫面操作網銀"),
    (r"(?:轉帳|匯款|交保證金|解凍費)", "要求轉帳或匯款"),
]

SF_SMS_PATTERNS = [r"順豐", r"sf\s*express", r"自取", r"快件", r"速遞", r"貨件"]
LINK_ACTION_PATTERNS = [r"點擊", r"按此", r"撳", r"登入", r"領取", r"退款", r"補交", r"確認地址", r"解除"]
DISCLAIMER_CLAUSE_RE = re.compile(
    r"(?:不會|唔會|切勿|never\s+ask)[^。！？\n]{0,40}(?:密碼|otp|驗證碼|連結|超連結|資料|轉帳)",
    re.IGNORECASE,
)


def _strip_disclaimer_clauses(text: str) -> str:
    """Remove negated anti-scam disclaimers so real bank notices don't false-positive."""
    return DISCLAIMER_CLAUSE_RE.sub(" ", text)


def _detect_brands(text: str, sender: str) -> list[str]:
    combined = f"{sender} {text}".casefold()
    found = []
    for brand, keywords in BRAND_HINTS.items():
        if any(kw in combined for kw in keywords):
            found.append(brand)
    return found


def _is_official_host(host: str, brand: str) -> bool:
    allowed = OFFICIAL_DOMAINS.get(brand, set())
    return host in allowed or any(host.endswith(f".{d}") for d in allowed)


def _check_urls(text: str, brands: list[str]) -> tuple[list[dict], int]:
    findings: list[dict] = []
    score = 0
    urls = URL_RE.findall(text)
    for raw_url in urls:
        parsed = urlparse(raw_url)
        host = (parsed.hostname or "").casefold()
        if not host:
            continue
        if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
            findings.append({"url": raw_url, "host": host, "status": "ip_literal_url", "risk": "high"})
            score += 3
        elif host in SHORTENER_DOMAINS:
            findings.append({"url": raw_url, "host": host, "status": "shortener_masked", "risk": "high"})
            score += 3
        else:
            matched_official = any(_is_official_host(host, b) for b in brands)
            if brands and not matched_official:
                findings.append({"url": raw_url, "host": host, "status": "non_official_domain", "risk": "high"})
                score += 3
            else:
                findings.append({"url": raw_url, "host": host, "status": "domain_present", "risk": "info"})
    return findings, score


def check_message(text: str, sender: str = "") -> dict:
    """Evaluate one message and return structured findings + verdict."""
    clean_text = (text or "").strip()
    clean_sender = (sender or "").strip()
    if not clean_text:
        raise ValueError("Message text must not be empty.")

    brands = _detect_brands(clean_text, clean_sender)
    red_flags: list[dict] = []
    risk_score = 0

    # 1. Sender ID check (HK '#' registered sender scheme + SF Express SMS notice).
    has_hash_sender = clean_sender.startswith("#")
    if brands and clean_sender and not has_hash_sender:
        red_flags.append({
            "check": "sender",
            "severity": "high",
            "detail": f"寄件人「{clean_sender}」冇以香港已登記發送人「#」字頭開頭，提防冒充。",
        })
        risk_score += 2
    elif brands and not clean_sender:
        red_flags.append({
            "check": "sender",
            "severity": "medium",
            "detail": "未提供寄件人名稱；收到銀行／機構短訊時，應檢查係咪「#」開頭。",
        })
        risk_score += 1

    if "sf" in brands and any(re.search(p, clean_text, re.IGNORECASE) for p in SF_SMS_PATTERNS):
        if re.search(r"自取|派送|貨件|退款|聯絡客服|https?://", clean_text, re.IGNORECASE):
            red_flags.append({
                "check": "courier_policy",
                "severity": "high",
                "detail": "順豐香港已全面停用 SMS 發自取件通知，聲稱順豐嘅異常／退款短訊極高危。",
            })
            risk_score += 2

    # 2. URL domain check.
    url_findings, url_score = _check_urls(clean_text, brands)
    risk_score += url_score
    for uf in url_findings:
        if uf["risk"] == "high":
            red_flags.append({
                "check": "url_domain",
                "severity": "high",
                "detail": f"可疑連結域名「{uf['host']}」（{uf['status']}），同官方網站不符或被遮掩。",
            })

    # 3. Urgency / fear cues.
    urgency_hits = [p for p in URGENCY_PATTERNS if re.search(p, clean_text, re.IGNORECASE)]
    if urgency_hits:
        red_flags.append({
            "check": "urgency",
            "severity": "medium",
            "detail": "訊息使用催促／恐嚇字眼（例如限時、凍結、異常、立即處理）。",
        })
        risk_score += 2

    # 4. Sensitive data / dangerous action requests (excluding negated disclaimers).
    non_disclaimer_text = _strip_disclaimer_clauses(clean_text)
    for pattern, reason in SENSITIVE_PATTERNS:
        if re.search(pattern, non_disclaimer_text, re.IGNORECASE):
            red_flags.append({
                "check": "sensitive_request",
                "severity": "high",
                "detail": reason,
            })
            risk_score += 3

    # 5. Link + action lure without official registered sender.
    if url_findings and any(re.search(p, clean_text, re.IGNORECASE) for p in LINK_ACTION_PATTERNS):
        if not has_hash_sender:
            risk_score += 1

    if risk_score >= 4 or any(f["severity"] == "high" for f in red_flags):
        verdict = "high_risk_scam"
        verdict_label = "高風險／疑似詐騙"
    elif risk_score >= 2:
        verdict = "suspicious_verify"
        verdict_label = "可疑／未肯定（請先核實）"
    else:
        verdict = "no_obvious_scam_signals"
        verdict_label = "暫未見明顯高危特徵（仍建議官方核實）"

    next_steps = [
        "唔好㩒訊息入面任何連結，亦唔好回覆 OTP、密碼或銀行卡資料。",
        "自己打開官方 App／官網／官方電話核實，或用警方「防騙視伏器／防騙視伏 App」查連結或電話。",
        "如果已經㩒咗連結、交咗資料或轉過帳，即刻聯絡銀行停卡停戶口，並致電防騙易熱線 18222。",
    ]

    return {
        "sender": clean_sender or None,
        "has_registered_hash_sender": has_hash_sender,
        "detected_brands": brands,
        "urls": url_findings,
        "red_flags": red_flags,
        "risk_score": risk_score,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "next_steps": next_steps,
    }


def render_text(result: dict) -> str:
    lines = [
        f"判斷：{result['verdict_label']}（risk_score={result['risk_score']}）",
        f"寄件人：{result['sender'] or '未提供'}（# 登記字頭：{'有' if result['has_registered_hash_sender'] else '冇'}）",
        "",
        "檢查發現：",
    ]
    if result["red_flags"]:
        for flag in result["red_flags"]:
            lines.append(f"  - [{flag['check']}] {flag['detail']}")
    else:
        lines.append("  - 暫時未偵測到常見高危特徵（仍唔代表 100% 安全）。")
    lines.extend(["", "建議下一步："])
    for idx, step in enumerate(result["next_steps"], 1):
        lines.append(f"  {idx}. {step}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a suspicious message against HK anti-scam rules.")
    parser.add_argument("--sender", default="", help="Sender display name or phone number")
    parser.add_argument("--text", default="", help="Suspicious message content")
    parser.add_argument("--file", default=None, help="JSON file with one item or a list of {id, sender, text}")
    parser.add_argument("--format", choices=["json", "text"], default="json")
    args = parser.parse_args(argv)

    if args.file:
        path = Path(args.file)
        if not path.is_file():
            print(f"File not found: {args.file}", file=sys.stderr)
            return 1
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw if isinstance(raw, list) else [raw]
        results = []
        for item in items:
            res = check_message(item.get("text", ""), sender=item.get("sender", ""))
            if "id" in item:
                res["id"] = item["id"]
            results.append(res)
        if args.format == "text":
            print("\n\n---\n\n".join(render_text(r) for r in results))
        else:
            print(json.dumps(results if isinstance(raw, list) else results[0], ensure_ascii=False, indent=2))
        return 0

    if not args.text.strip():
        print("Provide either --text or --file.", file=sys.stderr)
        return 2
    result = check_message(args.text, sender=args.sender)
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
