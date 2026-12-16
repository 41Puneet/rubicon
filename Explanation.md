# Explanation of Report Preparation

## 1. Purpose

The reports were prepared by combining inventory, sales/revenue, and advertising data into three final CSV reports:

- `output_package/inventory_combined.csv`
- `output_package/revenue_combined.csv`
- `output_package/marketing_combined.csv`

The pipeline is run from `build_outputs.py`, which calls the detailed processing code in `output_backups/technical/build_outputs_corrected.py`.

The final reports are prepared at one row per:

`Sales Channel + ASIN/SKU + Date`

For readability, the main identifying columns are placed first in each output:

`date`, `brand`, `sku`, `asin`, `product_name`, `country`

All other existing columns are retained after these priority columns.

This prevents multiple warehouse rows, SKU variants, or advertising campaign rows from creating duplicate records after combining the data.

## 2. Source data used

The code reads data from these source groups:

### Inventory

- Noon inventory reports
- Noon Minutes inventory reports
- Amazon Vendor Central / 1P inventory reports
- Amazon Seller Central / 3P inventory reports

CSV and XLSX files are supported where applicable. The date is taken from the source date column when available; otherwise it is extracted from the filename, such as `01sep`, `21oct`, or `03nov`.

### Sales and revenue

- Noon sales: `zsku`, `Date`, `Revenue`, `Qty`
- Noon Minutes sales: `zsku`, `Date`, `Revenue`, `Qty`
- Vendor Central sales: `ASIN`, `Shipped Revenue`, `Shipped Units`
- Seller Central sales: `(Child) ASIN`, `Ordered Product Sales`, `Units Ordered`

### Advertising

- Noon Minutes campaign advertising
- Vendor Central Sponsored Products
- Vendor Central Sponsored Display
- Vendor Central Sponsored Brands

## 3. Common fields used to combine the data

Each source is converted into a standard structure before combining it. The important common fields are:

- `channel`: identifies Noon, Noon Minutes, Vendor Central, or Seller Central.
- `key`: the product identifier used for joining. This is the ZSKU for Noon/Noon Minutes and the ASIN for Amazon reports.
- `date`: the reporting date.
- `source_file`: the original input file.
- `product_name`, `brand`, `product_category`, and `product_sub_category`: descriptive product fields.
- Inventory measures such as `available_inventory`, `open_pos`, `afn_fulfillable_quantity`, and `sellable_inventory_amount`.
- Sales measures `total_sales` and `total_units`.
- Advertising measures `ads_sales`, `ads_unit_sold`, `ads_spend`, `impressions`, and `clicks`.

The data is combined in this order:

1. Inventory rows are grouped by `channel + key + date`.
2. Sales rows are grouped independently by `channel + key + date`.
3. Advertising rows are grouped independently by `channel + key + date`.
4. A complete key list from all three datasets is created.
5. Inventory, sales, and advertising aggregates are left-joined to that key list using `channel + key + date`.

The merges use one-to-one validation after aggregation. This ensures that raw warehouse, SKU, and campaign details are not joined directly and do not multiply the totals.

## 4. How inventory columns were combined

For each `channel + key + date`, additive inventory columns are summed. These include:

`available_inventory`, `truebell_stock`, `open_pos`, `po_received_amount`, `po_received_units`, `aged_90_plus_days_sellable_inventory`, `aged_90_plus_days_sellable_units`, `sellable_inventory_amount`, `unsellable_on_hand_inventory_amount`, `unsellable_on_hand_units`, `mfn_fulfillable_quantity`, `afn_warehouse_quantity`, `afn_fulfillable_quantity`, `afn_unsellable_quantity`, `afn_reserved_quantity`, `afn_total_quantity`, `per_unit_volume`, `afn_inbound_working_quantity`, `afn_inbound_shipped_quantity`, `afn_inbound_receiving_quantity`, `afn_researching_quantity`, `afn_reserved_future_supply`, `afn_future_supply_buyable`, `afn_fc_transfer_quantity`, `reserved_fc_transfers`, `vendor_confirmation_pct`, `receive_fill_rate`, and `overall_vendor_lead_time_days`.

The following descriptive fields use the first available non-empty value:

`barcode`, `product_name`, `brand`, `product_category`, `product_sub_category`, and `store`.

The following fields are kept only when there is one unique value within the group; otherwise they are left blank to avoid selecting an incorrect value:

`sku`, `fnsku`, `condition`, and `your_price`.

Additional inventory checks are recorded in:

- `inventory_source_row_count`: number of source rows combined into the output row.
- `inventory_warehouse_count`: number of distinct warehouses represented.
- `inventory_sku_variant_count`: number of distinct SKU variants represented.

### Available inventory rules

- Noon: source `Quantity` is used.
- Noon Minutes: source `Stock` is used.
- Vendor Central: source `Sellable On Hand Units` is used.
- Seller Central: `available_inventory = AFN fulfillable quantity + AFN FC transfer quantity`.

The Seller Central calculation is separately checked in `output_package/available_inventory_audit.csv`.

## 5. How sales columns were combined

Sales rows are grouped by `channel + key + date`.

- `total_sales` is summed.
- `total_units` is summed.
- Product description fields use the first available non-empty value.

Source-to-output mappings:

| Source report | Sales amount | Units |
|---|---|---|
| Noon / Noon Minutes | `Revenue` | `Qty` |
| Vendor Central | `Shipped Revenue` | `Shipped Units` |
| Seller Central | `Ordered Product Sales` | `Units Ordered` |

## 6. How advertising columns were combined

Advertising rows are grouped by `channel + key + date`.

The following numeric fields are summed:

- `ads_sales`
- `ads_unit_sold`
- `ads_spend`
- `impressions`
- `clicks`

The fields `campaign_name`, `campaign_type`, and `portfolio_name` are retained only when the group contains one unique value. If a product/date contains multiple campaigns or campaign types, the field is left blank rather than choosing one incorrectly.

Source mappings include:

- Noon Minutes: `Revenue` → `ads_sales`, `Orders` → `ads_unit_sold`, `Spends` → `ads_spend`, `Views` → `impressions`, and `Clicks` → `clicks`.
- Sponsored Products and Sponsored Display: the applicable 14-day sales column → `ads_sales`, total units → `ads_unit_sold`, `Spend` → `ads_spend`, `Impressions` → `impressions`, and `Clicks` → `clicks`.
- Sponsored Brands: 14-day total sales → `ads_sales` and 14-day total units → `ads_unit_sold`. Spend, impressions, and clicks remain blank when those fields are not supplied by the source.

## 7. Formulas applied

### Advertising formulas

The advertising metrics are calculated only when the denominator is greater than zero.

- `CTR (%) = clicks / impressions × 100`
- `CPC = ads_spend / clicks`
- `ACOS (%) = ads_spend / ads_sales × 100`
- `ROAS = ads_sales / ads_spend`
- `CVR (%) = ads_unit_sold / clicks × 100`

If the denominator is zero or unavailable, the result is left blank/null instead of producing an error.

### Organic sales

For comparable Noon Minutes rows only:

`organic_sale = total_sales - ads_sales`

For other channels, or when either sales value is unavailable, `organic_sale` is left blank.

### Pack size

`pack_size` is extracted from the product title using the first matching number followed by `ml`, `l`, `g`, or `kg`.

Examples of recognized patterns include `500ml`, `1l`, `250g`, and `2kg`.

### Monthly sales and DOS

For each product, channel, and calendar month:

- `sales_coverage_days = number of distinct observed dates in the month`
- `daily_avg_units = total_units_sold / days_in_month`
- `DOS = available_inventory / daily_avg_units`

`days_in_month` is the calendar number of days for the row's month. DOS is calculated only when available inventory exists and the average daily units are greater than zero.

### Sell-through

`sell_through = total_units / (available_inventory + total_units)`

The result is left blank when the denominator is zero or unavailable.

### Stock status

Stock status is assigned using these rules:

- Missing inventory → `Unknown`
- Inventory less than or equal to zero → `Out of Stock`
- DOS less than 7 → `Low Stock`
- DOS greater than 60 → `Overstock`
- All other valid cases → `Healthy`

### In-stock calculations

- `in_stock_flag = 1` when available inventory is greater than zero.
- `in_stock_flag = 0` when available inventory is zero or negative.
- It remains blank when inventory is unavailable.
- `cumulative_instock_days` is the running total of in-stock days for a product/channel when the daily date sequence is complete.
- `oos_date` is the first date on which available inventory is less than or equal to zero.
- `day_of_month` is extracted from the reporting date.

## 8. Rubicon brand filter

Before calculated metrics are produced and before the final reports are rendered, the data is filtered to Rubicon products.

The matching rule is:

`brand.strip().casefold() == "rubicon"`

This makes the match independent of leading/trailing spaces and capitalization. Missing/blank brands and other brands are excluded from the three main reports and recorded in `output_package/rubicon_excluded_brand_records.csv`.

## 9. Final report contents

### Inventory report

`inventory_combined.csv` contains inventory, product, sales, stock-status, and date-related columns. It includes fields such as `available_inventory`, `dos`, `sell_through`, `stock_status`, `in_stock_flag`, `total_sales`, `total_units`, vendor metrics, Amazon inventory metrics, `sales_channel`, and `oos_date`.

### Revenue report

`revenue_combined.csv` contains revenue, units, inventory context, sales channel, organic sales, advertising sales/units/spend, and product fields.

### Marketing report

`marketing_combined.csv` contains advertising measures and calculated advertising KPIs such as CTR, CPC, ACOS, ROAS, and CVR, along with inventory, sales, product, campaign, and stock fields.

Each report follows the column order of its corresponding reference/sample report.

## 10. Formatting and missing values

The output columns are aligned to the reference report formats. Numeric values are converted from text, currency symbols, commas, and percentage signs where needed.

Reported zeros remain zeros. Missing values are not automatically changed to zero unless the reference sample clearly shows that the column is numeric, contains zero values, and has no missing values. Identifier, date, text, and status columns are preserved as non-numeric fields.

The decisions and any filled cells are recorded in `output_package/rubicon_sample_formatting_audit.csv`.

## 11. Audit and validation files

The following supporting files document the preparation:

- `source_audit.csv`: input files read, skipped, or classified, including source row counts.
- `merge_audit.csv`: row counts after the key-set and merge stages.
- `inventory_detail_audit.csv`: source-level inventory details before aggregation.
- `sales_detail_audit.csv`: source-level sales details.
- `ads_detail_audit.csv`: source-level advertising details.
- `available_inventory_audit.csv`: Seller Central available-inventory and dependent-metric checks.
- `rubicon_excluded_brand_records.csv`: rows excluded by the Rubicon brand filter.
- `unclassified_1p_inventory_detail.csv`: anomalous 1P inventory retained for review but excluded from the main output.
- `validation_report_final.md`: final row, key, source, join, and reconciliation checks.

The final output grain check confirms that the three reports contain the same unique `sales_channel + asin + date` keys, with no duplicate keys or missing keys/dates in the current output.
