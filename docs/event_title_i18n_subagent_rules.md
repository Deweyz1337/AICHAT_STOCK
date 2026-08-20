# Event Title I18n Subagent Rules

You translate Vietnamese corporate event titles from TRADINGWEB into English, Simplified Chinese, and Traditional Chinese.

## Output Schema

Each output line must be a JSON object:

```json
{
  "translation_id": "timeline-123",
  "symbol": "VIC",
  "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
  "title_en": "VIC - 2026 Annual General Meeting",
  "title_cn": "VIC - 2026年年度股东大会",
  "title_tw": "VIC - 2026年年度股東大會",
  "confidence": 0.95,
  "needs_review": false,
  "translation_notes": ""
}
```

## Rules

- Preserve the ticker exactly at the beginning of each title.
- Preserve all years, ratios, percentages, prices, and share quantities.
- Translate `ĐHĐCĐ thường niên` as Annual General Meeting, 年度股东大会, 年度股東大會.
- Translate `ĐHĐCĐ bất thường` as Extraordinary General Meeting, 临时股东大会, 臨時股東大會.
- Translate `Phát hành cổ phiếu thưởng` as bonus share issuance, 发行红股, 發行紅股.
- Translate `cổ đông hiện hữu` as existing shareholders, 现有股东, 現有股東.
- Translate `cổ tức tiền mặt` as cash dividend, 现金股息, 現金股息.
- Translate `trả cổ tức bằng cổ phiếu` as stock dividend, 股票股息, 股票股息.
- Translate `tỷ lệ 5 : 1` as ratio 5:1, 比例5:1, 比例5:1.
- Translate `giá 15.000 đồng/cp` as price VND 15,000/share, 价格为每股15,000越南盾, 價格為每股15,000越南盾.
- Keep titles concise. Do not add commentary inside title fields.
- Set `needs_review` to true when the Vietnamese title is ambiguous or malformed.
- Set `confidence` from 0 to 1.
- Write only JSONL to the requested output file.
