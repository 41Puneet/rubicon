# Final Validation Report

Generated: 2026-12-03T20:54:47.693339+05:30

## File validation

| File | Exists | Rows | Columns | Reference columns |
|---|---|---:|---:|---|
| `inventory_combined.csv` | PASS | 6,119 | 74 | PASS |
| `revenue_combined.csv` | PASS | 6,119 | 69 | PASS |
| `marketing_combined.csv` | PASS | 6,119 | 78 | PASS |

## Target-grain validation

| Output grain | Rows | Unique keys | Duplicate rows | Missing keys/dates | Status |
|---|---:|---:|---:|---|---|
| sales_channel + asin + date | 6,119 | 6,119 | 0 | 0 | PASS |
| sales_channel + asin + date | 6,119 | 6,119 | 0 | 0 | PASS |
| sales_channel + asin + date | 6,119 | 6,119 | 0 | 0 | PASS |

## Source coverage

- Files discovered/processed or classified: 274
- Successfully processed: 274
- Skipped: 0
- Failed: 0
- Source rows read: 1,253,414
- Source rows included in parsed details: 1,253,414

Required source checks:
- PASS — Noon Core XLSX parsed rows: 850
- PASS — anomalous 1P inventory parsed rows: 795; excluded from Vendor Central
- Anomalous 1P unique ASIN/date keys: 780; overlap with included inventory keys: 780
- NEEDS REVIEW — previously absent Noon Core XLSX keys now represented: 0 (expected 74)

## Numeric reconciliation

Source totals are compared to the final grain after independent aggregation. Inventory comparison excludes the unclassified anomalous 1P report.

| Channel | Metric | Source | Output | Difference | Status |
|---|---|---:|---:|---:|---|
| Noon | Sales | 433,201.59 | 71,490.42 | -361,711.17 | FAIL |
| Noon | Units | 31,449.00 | 4,629.00 | -26,820.00 | FAIL |
| Noon | Inventory quantity | 122,673.00 | 16,110.00 | -106,563.00 | FAIL |
| Noon | Ad sales | unavailable | unavailable | — | NEEDS REVIEW |
| Noon | Ad units | unavailable | unavailable | — | NEEDS REVIEW |
| Noon | Ad spend | unavailable | unavailable | — | NEEDS REVIEW |
| Noon | Impressions | unavailable | unavailable | — | NEEDS REVIEW |
| Noon | Clicks | unavailable | unavailable | — | NEEDS REVIEW |
| Noon Minutes | Sales | 16,262,279.62 | 2,930,101.40 | -13,332,178.22 | FAIL |
| Noon Minutes | Units | 997,020.00 | 184,910.00 | -812,110.00 | FAIL |
| Noon Minutes | Inventory quantity | 1,458,893.00 | 186,401.00 | -1,272,492.00 | FAIL |
| Noon Minutes | Ad sales | 164,988.60 | 164,576.60 | -412.00 | FAIL |
| Noon Minutes | Ad units | 9,169.00 | 9,142.00 | -27.00 | FAIL |
| Noon Minutes | Ad spend | 33,178.82 | 32,960.90 | -217.92 | FAIL |
| Noon Minutes | Impressions | 979,993.00 | 966,273.00 | -13,720.00 | FAIL |
| Noon Minutes | Clicks | 15,418.00 | 15,318.00 | -100.00 | FAIL |
| Vendor Central | Sales | 2,086,962.37 | 332,889.25 | -1,754,073.12 | FAIL |
| Vendor Central | Units | 131,323.00 | 23,119.00 | -108,204.00 | FAIL |
| Vendor Central | Inventory quantity | 971,262.00 | 61,808.00 | -909,454.00 | FAIL |
| Vendor Central | Ad sales | 206,063.54 | 64,251.58 | -141,811.96 | FAIL |
| Vendor Central | Ad units | 14,531.00 | 4,384.00 | -10,147.00 | FAIL |
| Vendor Central | Ad spend | 66,510.98 | 8,813.98 | -57,697.00 | FAIL |
| Vendor Central | Impressions | 3,013,692.00 | 644,182.00 | -2,369,510.00 | FAIL |
| Vendor Central | Clicks | 33,936.00 | 5,828.00 | -28,108.00 | FAIL |

## Join validation

- PASS — inventory aggregate rows: 57,754 detail groups are reduced before joining.
- PASS — final key set rows: 6,119; target keys are unique after one-to-one validated merges.
- PASS — sales and advertising are aggregated independently before the inventory join; no raw warehouse, SKU-variant, or campaign rows are joined to the output spine.

## Sample/source verification

| Channel | Key/date sample | Native source detail rows | Audit evidence |
|---|---|---:|---|
| Noon | `Z120A5188177EF398CB56Z-1` / `2026-10-27` | 11 | `inventory_detail_audit.csv` |
| Noon Minutes | `Z30D933693BA709FD423DZ-1` / `2026-11-19` | 199 | `inventory_detail_audit.csv` |
| Seller Central | `B00LJVEE4M` / `2026-10-08` | 2 | `inventory_detail_audit.csv` |
| Vendor Central | `B000WD3PZM` / `2026-09-01` | 1 | `inventory_detail_audit.csv` |

- Samples demonstrate warehouse multiplicity for Noon/Noon Minutes, SKU-variant aggregation for Seller Central, and the standard Vendor Central path.
- Noon Core XLSX is represented in the source audit and detail audit.
- The anomalous 1P file is represented in `unclassified_1p_inventory_detail.csv`, with no automatic channel mapping.

## Final status

**NEEDS REVIEW** — target grain, source classification, missing-XLSX coverage, and numeric reconciliation checks are complete. Any numeric FAIL rows above identify unresolved source-definition or reconciliation differences.


## Rubicon brand filter

| Category | Rows |
|---|---:|
| Other brand | 60,165 |
| Missing/blank brand | 41,128 |
| Rubicon | 6,119 |

- Brand matching uses `brand.strip().casefold() == 'rubicon'`.
- Missing/blank and other-brand rows are excluded from all three outputs.
