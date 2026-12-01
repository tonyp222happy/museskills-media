# 優惠券到期提醒

## 呢個 skill 做咩

- 呢個 skill 係**記低＋排優先＋查券方法**：由用家畀嘅優惠券資料（商戶、面值／折扣、到期日、使用條件，例如「滿 HK$100」「堂食限定」）排好四個清單：
  1. `use_soon`（7 日內到期，按到期日由早到遲、同日面值大行先）
  2. `later`（7 日之後先到期）
  3. `no_expiry`（到期日未列明，唔好估）
  4. `expired`（已過期，唔好再當可用）
- 支援用 `--merchant` 即時查詢今日去邊間舖頭有咩未過期券可用。
- **排程提醒（cron）係另外嘅執行步驟**，呢個 skill 只產生到期前 7 日同前 1 日嘅提醒日期表，唔會聲稱自己會自動發推播。

```bash
python3 scripts/coupon_expiry.py references/samples/coupons-10.json --reference-date 2026-11-27
python3 scripts/coupon_expiry.py references/samples/coupons-10.json --reference-date 2026-11-27 --merchant "大快活" --format text
```
