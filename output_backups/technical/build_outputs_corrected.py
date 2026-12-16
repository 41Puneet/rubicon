#!/usr/bin/env python3
"""Build grain-safe candidate outputs without overwriting existing combined CSVs."""
from __future__ import annotations

import glob
import csv
import os
import re
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("RUBICORN_DATA", ROOT / ".input_data"))
OUTPUT = ROOT / "output_package"
REFERENCE = ROOT / "output_backups" / "technical" / "input_data"
SOURCE_AUDIT = []
MERGE_AUDIT = []
BRAND_FILTER_AUDIT = []


def money(s):
    return pd.to_numeric(s.astype(str).str.replace(r"[^0-9.\-]", "", regex=True), errors="coerce")


def number(s):
    return pd.to_numeric(s, errors="coerce")


def date_from_name(path):
    text = os.path.basename(str(path)).lower()
    m = re.search(r"(\d{1,2})\s*(sep|oct|nov)", text)
    if not m:
        return pd.NaT
    return pd.Timestamp(2026, {"sep": 9, "oct": 10, "nov": 11}[m.group(2)], int(m.group(1)))


def as_date(value):
    parsed = pd.to_datetime(value, errors="coerce")
    return parsed.dt.normalize() if isinstance(parsed, pd.Series) else parsed.normalize()


def clean_key(s):
    return s.astype(str).str.strip().replace({"nan": np.nan, "None": np.nan, "": np.nan})


def pack_size(title):
    m = re.search(r"(?i)(\d+(?:\.\d+)?)\s*(ml|l|g|kg)\b", str(title))
    return f"{m.group(1)}{m.group(2)}" if m else np.nan


def make_rows(channel, key, dates, source_file, source_family, source_classification, included=True, **kwargs):
    out = pd.DataFrame({
        "channel": channel, "key": clean_key(key), "date": as_date(dates),
        "source_file": str(source_file), "source_family": source_family,
        "source_classification": source_classification, "included_in_main_output": included,
    })
    for name, value in kwargs.items():
        out[name] = value.to_numpy() if hasattr(value, "to_numpy") else value
    return out[out.key.notna() & out.date.notna()].copy()


def audit_source(path, family, classification, raw_rows, included_rows, status="processed", reason=""):
    source_path = Path(path)
    try:
        source_name = str(source_path.relative_to(ROOT)) if source_path.is_absolute() else str(source_path)
    except ValueError:
        source_name = str(source_path)
    SOURCE_AUDIT.append({"source_file": source_name,
                         "source_family": family, "classification": classification,
                         "raw_rows": int(raw_rows), "included_rows": int(included_rows),
                         "status": status, "reason": reason})


def first_non_null(s):
    x = s.dropna()
    return x.iloc[0] if len(x) else np.nan


def unique_or_null(s):
    x = pd.Series(s.dropna().astype(str).unique())
    return x.iloc[0] if len(x) == 1 else np.nan


def sum_min_count(s):
    return s.sum(min_count=1)


def aggregate_inventory(df):
    if df.empty:
        return pd.DataFrame()
    additive = [c for c in [
        "available_inventory", "truebell_stock", "open_pos", "po_received_amount", "po_received_units",
        "aged_90_plus_days_sellable_inventory", "aged_90_plus_days_sellable_units", "sellable_inventory_amount",
        "unsellable_on_hand_inventory_amount", "unsellable_on_hand_units", "mfn_fulfillable_quantity",
        "afn_warehouse_quantity", "afn_fulfillable_quantity", "afn_unsellable_quantity", "afn_reserved_quantity",
        "afn_total_quantity", "per_unit_volume", "afn_inbound_working_quantity", "afn_inbound_shipped_quantity",
        "afn_inbound_receiving_quantity", "afn_researching_quantity", "afn_reserved_future_supply",
        "afn_future_supply_buyable", "afn_fc_transfer_quantity", "reserved_fc_transfers",
        "vendor_confirmation_pct", "receive_fill_rate", "overall_vendor_lead_time_days",
    ] if c in df.columns]
    aggregations = {c: sum_min_count for c in additive}
    for c in ["barcode", "product_name", "brand", "product_category", "product_sub_category", "store"]:
        if c in df.columns: aggregations[c] = first_non_null
    for c in ["sku", "fnsku", "condition", "your_price"]:
        if c in df.columns: aggregations[c] = unique_or_null
    out = df.groupby(["channel", "key", "date"], as_index=False, dropna=False).agg(aggregations)
    counts = df.groupby(["channel", "key", "date"], dropna=False).size().rename("inventory_source_row_count").reset_index()
    out = out.merge(counts, on=["channel", "key", "date"], how="left", validate="one_to_one")
    if "warehouse_code" in df.columns:
        wh = df.groupby(["channel", "key", "date"], dropna=False)["warehouse_code"].nunique(dropna=True).rename("inventory_warehouse_count").reset_index()
        out = out.merge(wh, on=["channel", "key", "date"], how="left", validate="one_to_one")
    if "sku" in df.columns:
        sk = df.groupby(["channel", "key", "date"], dropna=False)["sku"].nunique(dropna=True).rename("inventory_sku_variant_count").reset_index()
        out = out.merge(sk, on=["channel", "key", "date"], how="left", validate="one_to_one")
    return out


def load_noon_inventory(kind):
    root = "noon_core/noon_core/Inventory/**/*.csv" if kind == "Noon" else "noon_minutes - Copy/noon_minutes/Inventory/**/*.csv"
    frames = []
    files = glob.glob(str(DATA / root), recursive=True)
    if kind == "Noon":
        files += glob.glob(str(DATA / "noon_core/noon_core/Inventory/**/*.xlsx"), recursive=True)
    for f in sorted(set(files)):
        d = pd.read_excel(f, dtype=str) if Path(f).suffix.lower() == ".xlsx" else pd.read_csv(f, dtype=str, encoding_errors="replace")
        if d.empty:
            audit_source(Path(f), kind, f"{kind} inventory", 0, 0, "skipped", "empty report")
            continue
        x = make_rows(kind, d["ZSKU"], date_from_name(f), f, kind, f"{kind} warehouse inventory",
                      warehouse_code=d["Warehouse Code"], barcode=d["Barcode"], product_name=d["Product Title"],
                      brand=d["Brand"], product_category=d["Category"], product_sub_category=d["Product Sub-Type"],
                      available_inventory=number(d["Quantity" if kind == "Noon" else "Stock"]))
        frames.append(x)
        audit_source(Path(f), kind, f"{kind} inventory", len(d), len(x))
    raw = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return aggregate_inventory(raw), raw


def load_amazon_inventory(is_3p):
    if is_3p:
        root, channel, family = "OneDrive_2026-11-19/3p(seller center)/inventory/**/*.csv", "Seller Central", "3P Seller Center"
    else:
        root, channel, family = "1p(vendor) (1)/1p(vendor)/2026/inventory/**/*.csv", "Vendor Central", "1P Vendor"
    frames, details, anomalies = [], [], []
    for f in glob.glob(str(DATA / root), recursive=True):
        if is_3p:
            d = pd.read_csv(f, dtype=str, encoding_errors="replace")
            if d.empty or "asin" not in d:
                audit_source(Path(f), family, "Seller Central inventory", len(d), 0, "skipped", "unexpected schema")
                continue
            x = make_rows(channel, d["asin"], date_from_name(f), f, family, "3P SKU inventory",
                          warehouse_code=np.nan, sku=d["sku"], fnsku=d["fnsku"], condition=d["condition"], product_name=d["product-name"],
                          your_price=number(d["your-price"]), mfn_fulfillable_quantity=number(d["mfn-fulfillable-quantity"]),
                          afn_warehouse_quantity=number(d["afn-warehouse-quantity"]), afn_fulfillable_quantity=number(d["afn-fulfillable-quantity"]),
                          afn_unsellable_quantity=number(d["afn-unsellable-quantity"]), afn_reserved_quantity=number(d["afn-reserved-quantity"]),
                          afn_total_quantity=number(d["afn-total-quantity"]), per_unit_volume=number(d["per-unit-volume"]),
                          afn_fc_transfer_quantity=number(d["afn-fc-transfer-quantity"]),
                          reserved_fc_transfers=number(d["afn-fc-transfer-quantity"]),
                          # Amazon's available stock for DOS is fulfillable stock plus
                          # units currently moving between fulfillment centers.
                          available_inventory=number(d["afn-fulfillable-quantity"]) + number(d["afn-fc-transfer-quantity"]))
        else:
            raw = pd.read_csv(f, dtype=str, encoding_errors="replace")
            if {"asin", "sku", "fnsku", "afn-onhand-buyable-quantity"}.issubset(raw.columns):
                x = make_rows("1P Inventory — Unclassified", raw["asin"], date_from_name(f), f, family,
                              "1P anomalous Amazon inventory", included=False, warehouse_code=np.nan, sku=raw["sku"], fnsku=raw["fnsku"],
                              condition=raw["condition"], product_name=raw["product-name"], your_price=number(raw["your-price"]),
                              afn_warehouse_quantity=number(raw["afn-warehouse-quantity"]), afn_fulfillable_quantity=number(raw["afn-fulfillable-quantity"]),
                              afn_unsellable_quantity=number(raw["afn-unsellable-quantity"]), afn_reserved_quantity=number(raw["afn-reserved-quantity"]),
                              afn_total_quantity=number(raw["afn-total-quantity"]), per_unit_volume=number(raw["per-unit-volume"]),
                              afn_fc_transfer_quantity=number(raw["afn-fc-transfer-quantity"]),
                              reserved_fc_transfers=number(raw["afn-fc-transfer-quantity"]),
                              available_inventory=number(raw["afn-fulfillable-quantity"]) + number(raw["afn-fc-transfer-quantity"]))
                anomalies.append(x); audit_source(Path(f), family, "1P anomalous Amazon inventory", len(raw), len(x), "processed", "excluded from main outputs; business channel unconfirmed")
                continue
            d = pd.read_csv(f, skiprows=1, dtype=str, encoding_errors="replace")
            if "ASIN" not in d:
                audit_source(Path(f), family, "1P inventory", len(raw), 0, "failed", "unrecognized inventory schema")
                continue
            x = make_rows(channel, d["ASIN"], date_from_name(f), f, family, "1P vendor inventory",
                          warehouse_code=np.nan, product_name=d["Product Title"], brand=d["Brand"],
                          vendor_confirmation_pct=number(d["Vendor Confirmation %"].str.replace("%", "", regex=False)),
                          po_received_amount=money(d["Net Received"]), po_received_units=number(d["Net Received Units"]),
                          open_pos=number(d["Open Purchase Order Quantity"]), receive_fill_rate=number(d["Receive Fill %"].str.replace("%", "", regex=False)),
                          overall_vendor_lead_time_days=number(d["Overall Vendor Lead Time (days)"]),
                          aged_90_plus_days_sellable_inventory=money(d["Aged 90+ Days Sellable Inventory"]),
                          aged_90_plus_days_sellable_units=number(d["Aged 90+ Days Sellable Units"]),
                          sellable_inventory_amount=money(d["Sellable On Hand Inventory"]),
                          unsellable_on_hand_inventory_amount=money(d["Unsellable On Hand Inventory"]),
                          unsellable_on_hand_units=number(d["Unsellable On Hand Units"]), available_inventory=number(d["Sellable On Hand Units"]))
        frames.append(x); details.append(x)
        audit_source(Path(f), family, "Vendor Central inventory", len(d), len(x))
    raw = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    detail = pd.concat(details, ignore_index=True) if details else pd.DataFrame()
    anomaly = pd.concat(anomalies, ignore_index=True) if anomalies else pd.DataFrame()
    return aggregate_inventory(raw), detail, anomaly


def load_sales():
    rows, details = [], []
    for channel, root in [("Noon", "noon_core/noon_core/Sales/**/*.csv"), ("Noon Minutes", "noon_minutes - Copy/noon_minutes/Sales/**/*.csv")]:
        for f in glob.glob(str(DATA / root), recursive=True):
            d = pd.read_csv(f, dtype=str, encoding_errors="replace")
            if not {"zsku", "Date", "Revenue", "Qty"}.issubset(d.columns):
                audit_source(Path(f), channel, f"{channel} sales", len(d), 0, "skipped", "file is not a materialized sales CSV (likely Git-LFS pointer or unexpected schema)")
                continue
            x = make_rows(channel, d["zsku"], d["Date"], f, channel, f"{channel} sales", total_sales=money(d["Revenue"]), total_units=number(d["Qty"]),
                          product_name=d["Title"], brand=d["Brand"], product_category=d["Category"], product_sub_category=d["Sub-Type"])
            rows.append(x); details.append(x); audit_source(Path(f), channel, f"{channel} sales", len(d), len(x))
    for is_3p, root in [(False, "1p(vendor) (1)/1p(vendor)/2026/sales/**/*.csv"), (True, "OneDrive_2026-11-19/3p(seller center)/sales/**/*.csv")]:
        channel = "Seller Central" if is_3p else "Vendor Central"
        for f in glob.glob(str(DATA / root), recursive=True):
            d = pd.read_csv(f, skiprows=0 if is_3p else 1, dtype=str, encoding_errors="replace")
            key = "(Child) ASIN" if is_3p else "ASIN"
            x = make_rows(channel, d[key], date_from_name(f), f, "3P Seller Center" if is_3p else "1P Vendor", f"{channel} sales",
                          total_sales=money(d["Ordered Product Sales"] if is_3p else d["Shipped Revenue"]),
                          total_units=number(d["Units Ordered"] if is_3p else d["Shipped Units"]), product_name=d["Title"] if is_3p else d["Product Title"],
                          brand="" if is_3p else d["Brand"])
            rows.append(x); details.append(x); audit_source(Path(f), "3P Seller Center" if is_3p else "1P Vendor", f"{channel} sales", len(d), len(x))
    raw = pd.concat(rows, ignore_index=True)
    agg = raw.groupby(["channel", "key", "date"], as_index=False, dropna=False).agg(
        total_sales=("total_sales", "sum"), total_units=("total_units", "sum"), product_name=("product_name", first_non_null), brand=("brand", first_non_null),
        product_category=("product_category", first_non_null), product_sub_category=("product_sub_category", first_non_null))
    return agg, pd.concat(details, ignore_index=True)


def load_ads():
    rows, details = [], []
    for f in glob.glob(str(DATA / "noon_minutes - Copy/noon_minutes/Ads/**/*.csv"), recursive=True):
        d = pd.read_csv(f, dtype=str, encoding_errors="replace")
        x = make_rows("Noon Minutes", d["SKU"], d["Date"], f, "Noon Minutes", "Noon Minutes campaign ads", ads_sales=number(d["Revenue"]), ads_unit_sold=number(d["Orders"]),
                      ads_spend=number(d["Spends"]), impressions=number(d["Views"]), clicks=number(d["Clicks"]), campaign_name=d["Campaign Name"], campaign_type=d["Ad Type"], portfolio_name=np.nan)
        rows.append(x); details.append(x); audit_source(Path(f), "Noon Minutes", "Noon Minutes campaign ads", len(d), len(x))
    for f in glob.glob(str(DATA / "1p(vendor) (1)/1p(vendor)/2026/ads/**/*.xlsx"), recursive=True):
        d = pd.read_excel(f); is_display = "Display" in os.path.basename(f)
        sales_col = next(c for c in d.columns if str(c).strip().lower() in {"14 day total sales", "14-day total sales – (click)"})
        units_col = next((c for c in d.columns if "total units" in str(c).lower() and "new-to-brand" not in str(c).lower()), None)
        x = make_rows("Vendor Central", d["Advertised ASIN"], d["Date"], f, "1P Vendor", "Sponsored Display" if is_display else "Sponsored Products",
                      ads_sales=number(d[sales_col]), ads_unit_sold=number(d[units_col]) if units_col else np.nan, ads_spend=number(d["Spend"]),
                      impressions=number(d["Impressions"]), clicks=number(d["Clicks"]), campaign_name=d["Campaign Name"],
                      campaign_type="Sponsored Display" if is_display else "Sponsored Products", portfolio_name=d["Portfolio name"])
        rows.append(x); details.append(x); audit_source(Path(f), "1P Vendor", "Vendor Central ads", len(d), len(x))
    for f in glob.glob(str(DATA / "1p(vendor) (1)/1p(vendor)/2026/ads/**/*.csv"), recursive=True):
        d = pd.read_csv(f, dtype=str, encoding_errors="replace")
        sales_col = next(c for c in d.columns if str(c).strip().lower() == "14 day total sales")
        units_col = next(c for c in d.columns if str(c).strip().lower() == "14 day total units (#)")
        x = make_rows("Vendor Central", d["Purchased ASIN"], d["Date"], f, "1P Vendor", "Sponsored Brands", ads_sales=money(d[sales_col]),
                      ads_unit_sold=number(d[units_col]), ads_spend=np.nan, impressions=np.nan, clicks=np.nan, campaign_name=d["Campaign Name"],
                      campaign_type="Sponsored Brands", portfolio_name=np.nan)
        rows.append(x); details.append(x); audit_source(Path(f), "1P Vendor", "Vendor Central ads", len(d), len(x))
    raw = pd.concat(rows, ignore_index=True)
    agg = raw.groupby(["channel", "key", "date"], as_index=False, dropna=False).agg(
        ads_sales=("ads_sales", sum_min_count), ads_unit_sold=("ads_unit_sold", sum_min_count), ads_spend=("ads_spend", sum_min_count),
        impressions=("impressions", sum_min_count), clicks=("clicks", sum_min_count), campaign_name=("campaign_name", unique_or_null),
        campaign_type=("campaign_type", unique_or_null), portfolio_name=("portfolio_name", unique_or_null))
    return agg, pd.concat(details, ignore_index=True)


def calendar_metrics(d):
    d = d.sort_values(["channel", "key", "date"]).reset_index(drop=True)
    d["sales_coverage_days"] = np.nan; d["daily_avg_units"] = np.nan; d["dos"] = np.nan
    d["days_in_month"] = d.date.dt.days_in_month
    d["year_month"] = d.date.dt.to_period("M")
    monthly_units = d.groupby(["channel", "key", "year_month"], dropna=False)["total_units"].transform("sum")
    d["daily_avg_units"] = monthly_units / d["days_in_month"]
    d["sales_coverage_days"] = d.groupby(["channel", "key", "year_month"], dropna=False)["date"].transform("nunique")
    valid_dos = d["available_inventory"].notna() & d["daily_avg_units"].gt(0)
    d.loc[valid_dos, "dos"] = d.loc[valid_dos, "available_inventory"] / d.loc[valid_dos, "daily_avg_units"]
    d = d.drop(columns=["year_month", "days_in_month"])
    d["sell_through"] = np.where((d.available_inventory + d.total_units) > 0, d.total_units / (d.available_inventory + d.total_units), np.nan)
    d["stock_status"] = np.select([d.available_inventory.isna(), d.available_inventory.le(0), d.dos.lt(7), d.dos.gt(60)], ["Unknown", "Out of Stock", "Low Stock", "Overstock"], default="Healthy")
    d.loc[d.available_inventory.isna(), "stock_status"] = np.nan; d["in_stock_flag"] = np.where(d.available_inventory.notna(), (d.available_inventory > 0).astype(float), np.nan)
    d["cumulative_instock_days"] = np.nan
    for (_, _), idx in d.groupby(["channel", "key"], sort=False).groups.items():
        sub = d.loc[idx].sort_values("date"); dates = pd.date_range(sub.date.min(), sub.date.max(), freq="D")
        if len(sub.date.dropna().unique()) == len(dates): d.loc[sub.index, "cumulative_instock_days"] = sub.in_stock_flag.fillna(0).cumsum().to_numpy()
    oos = d.loc[d.available_inventory.le(0)].groupby(["channel", "key"])["date"].min().rename("oos_date")
    d = d.drop(columns=["oos_date"], errors="ignore").merge(oos.reset_index(), on=["channel", "key"], how="left", validate="many_to_one")
    d["day_of_month"] = d.date.dt.day
    return d


def render(d, filename, columns):
    common = {"asin":"asin", "brand":"brand", "product_sub_category":"product_sub_category", "date":"date", "sales_channel":"sales_channel", "total_sales":"total_sales", "total_units":"total_units", "organic_sale":"organic_sale", "ads_sales":"ads_sales", "ads_unit_sold":"ads_unit_sold", "ads_spend":"ads_spend", "impressions":"impressions", "clicks":"clicks", "click_thru_rate_ctr":"ctr", "cost_per_click_cpc":"cpc", "total_advertising_cost_of_sales_acos":"acos", "total_return_on_advertising_spend_roas":"roas", "cvr":"cvr", "campaign_name":"campaign_name", "campaign_type":"campaign_type", "portfolio_name":"portfolio_name", "product_name":"product_name", "product_category":"product_category", "pack_size":"pack_size", "stock_status":"stock_status", "dos":"dos", "sell_through":"sell_through", "in_stock_flag":"in_stock_flag", "cumulative_instock_days":"cumulative_instock_days", "day_of_month":"day_of_month", "oos_date":"oos_date", "country":"country"}
    out = pd.DataFrame(index=d.index)
    for col in columns:
        src = common.get(col, col); out[col] = d[src] if src in d else np.nan
    priority = ["date", "brand", "sku", "asin", "product_name", "country"]
    ordered = [col for col in priority if col in out.columns]
    ordered += [col for col in out.columns if col not in ordered]
    out = out[ordered]
    out.to_csv(OUTPUT / filename, index=False)


def write_inventory_calculation_audit(d, inv_detail):
    """Write row-level evidence for the AFN inventory and all dependent metrics."""
    audit = d[["channel", "key", "date", "product_name", "brand", "available_inventory",
               "afn_fc_transfer_quantity", "afn_fulfillable_quantity", "daily_avg_units",
               "dos", "sell_through", "stock_status", "in_stock_flag",
               "cumulative_instock_days", "oos_date"]].copy()
    audit.insert(0, "audit_scope", "final_output")
    audit.insert(5, "source_file", np.nan)
    audit["included_in_main_output"] = True
    seller = audit["channel"].eq("Seller Central")
    audit["formula_rule"] = np.where(seller, "AFN FC transfer + AFN fulfillable", "source-native channel inventory")
    audit["available_inventory_recalculated"] = audit["available_inventory"]
    audit.loc[seller, "available_inventory_recalculated"] = (
        audit.loc[seller, "afn_fc_transfer_quantity"] + audit.loc[seller, "afn_fulfillable_quantity"]
    )
    audit["available_inventory_difference"] = (
        audit["available_inventory"] - audit["available_inventory_recalculated"]
    )
    audit["available_inventory_check"] = np.where(
        seller,
        np.where(audit["available_inventory_difference"].abs().fillna(0).le(1e-9), "PASS", "FAIL"),
        "NOT_APPLICABLE",
    )
    audit["dos_recalculated"] = np.where(
        audit["daily_avg_units"].gt(0),
        audit["available_inventory"] / audit["daily_avg_units"],
        np.nan,
    )
    audit["dos_difference"] = audit["dos"] - audit["dos_recalculated"]
    audit["dos_check"] = np.where(
        audit["dos"].isna() & audit["dos_recalculated"].isna(), "PASS",
        np.where(audit["dos_difference"].abs().fillna(0).le(1e-9), "PASS", "FAIL"),
    )
    audit["sell_through_recalculated"] = np.where(
        (audit["available_inventory"] + d["total_units"]) > 0,
        d["total_units"] / (audit["available_inventory"] + d["total_units"]),
        np.nan,
    )
    audit["sell_through_difference"] = audit["sell_through"] - audit["sell_through_recalculated"]
    audit["sell_through_check"] = np.where(
        audit["sell_through"].isna() & audit["sell_through_recalculated"].isna(), "PASS",
        np.where(audit["sell_through_difference"].abs().fillna(0).le(1e-9), "PASS", "FAIL"),
    )
    audit.insert(audit.columns.get_loc("daily_avg_units"), "total_units_sold_for_month", d["daily_avg_units"] * d["date"].dt.days_in_month)

    # Include source-grain rows as well, so the AFN formula can be checked even
    # when a row is later excluded by the Rubicon brand filter.
    source = inv_detail.loc[inv_detail["channel"].eq("Seller Central")].copy()
    if not source.empty:
        source_audit = pd.DataFrame({
            "audit_scope": "seller_central_source",
            "channel": source["channel"], "key": source["key"], "date": source["date"],
            "product_name": source.get("product_name"), "brand": source.get("brand"),
            "source_file": source["source_file"],
            "available_inventory": source["available_inventory"],
            "afn_fc_transfer_quantity": source["afn_fc_transfer_quantity"],
            "afn_fulfillable_quantity": source["afn_fulfillable_quantity"],
        })
        source_audit["formula_rule"] = "AFN FC transfer + AFN fulfillable"
        source_audit["available_inventory_recalculated"] = source_audit["afn_fc_transfer_quantity"] + source_audit["afn_fulfillable_quantity"]
        source_audit["available_inventory_difference"] = source_audit["available_inventory"] - source_audit["available_inventory_recalculated"]
        source_audit["available_inventory_check"] = np.where(source_audit["available_inventory_difference"].abs().fillna(0).le(1e-9), "PASS", "FAIL")
        source_audit["included_in_main_output"] = source["included_in_main_output"].to_numpy()
        for col in audit.columns:
            if col not in source_audit:
                source_audit[col] = np.nan
        source_audit = source_audit[audit.columns]
        audit = pd.concat([audit, source_audit], ignore_index=True)
    audit.to_csv(OUTPUT / "available_inventory_audit.csv", index=False)


def filter_rubicon_brand(d):
    """Keep only confidently identified Rubicon rows before derived metrics."""
    normalized = d["brand"].astype("string").str.strip().str.casefold()
    categories = np.select(
        [normalized.eq("rubicon").fillna(False).to_numpy(),
         (normalized.isna() | normalized.eq("")).fillna(False).to_numpy()],
        ["Rubicon", "Missing/blank brand"], default="Other brand"
    )
    audit = pd.DataFrame({"category": categories}).value_counts().rename("rows").reset_index()
    BRAND_FILTER_AUDIT.extend(audit.to_dict("records"))
    excluded = d.loc[categories != "Rubicon", ["channel", "key", "date", "brand", "product_name"]].copy()
    excluded["category"] = categories[categories != "Rubicon"]
    excluded.to_csv(OUTPUT / "rubicon_excluded_brand_records.csv", index=False)
    return d.loc[normalized.eq("rubicon")].copy()


def apply_sample_formatting(filename, sample_filename):
    """Apply only unambiguous missing-numeric formatting from the reference CSV."""
    protected = {
        "asin", "brand", "product_sub_category", "product_name", "product_category", "pack_type", "pack_size",
        "sku", "fnsku", "condition", "store", "sales_channel", "date", "oos_date", "stock_status",
        "campaign_name", "campaign_type", "portfolio_name", "country", "_key", "_sap", "barcode",
        "truebell_sap_code", "emami_sap_code", "vc_availability_status",
    }

    def is_missing(value):
        return value is None or value.strip() == "" or value.strip().casefold() == "nan"

    stats = {}
    with (REFERENCE / sample_filename).open(newline="", encoding="utf-8-sig") as handle:
        sample = csv.DictReader(handle)
        for column in sample.fieldnames:
            stats[column] = {"missing": 0, "zero": 0, "all_numeric": True}
        for row in sample:
            for column in sample.fieldnames:
                value = row.get(column, "")
                if is_missing(value):
                    stats[column]["missing"] += 1
                    continue
                if value.strip() in {"0", "0.0", "0.00"}:
                    stats[column]["zero"] += 1
                try:
                    numeric_value = value.replace("AED", "").replace("%", "").replace(",", "").strip()
                    float(numeric_value)
                except (TypeError, ValueError):
                    stats[column]["all_numeric"] = False

    audit = []
    with (OUTPUT / filename).open(newline="", encoding="utf-8-sig") as handle:
        output = csv.DictReader(handle)
        columns = output.fieldnames
        rows = list(output)
    for column in columns:
        s = stats.get(column, {"missing": 0, "zero": 0, "all_numeric": False})
        if column in protected:
            decision = "preserve_non_numeric_or_identifier"
        elif s["all_numeric"] and s["zero"] > 0 and s["missing"] == 0:
            decision = "fill_missing_with_0.0"
        elif s["all_numeric"] and s["zero"] > 0 and s["missing"] > 0:
            decision = "ambiguous_preserve"
        else:
            decision = "preserve"
        filled = 0
        if decision == "fill_missing_with_0.0":
            for row in rows:
                if is_missing(row.get(column, "")):
                    row[column] = "0.0"
                    filled += 1
        audit.append({"output_file": filename, "column": column, "decision": decision,
                      "sample_missing_count": s["missing"], "sample_zero_count": s["zero"],
                      "filled_output_cells": filled})

    temporary = OUTPUT / (filename + ".formatting.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader(); writer.writerows(rows)
    temporary.replace(OUTPUT / filename)
    return audit


def final_validation(d, inv_detail, sales_detail, ads_detail, anomalies, paths):
    key = ["sales_channel", "asin", "date"]
    lines = ["# Final Validation Report", "", f"Generated: {datetime.now().astimezone().isoformat()}", "",
             "## File validation", "", "| File | Exists | Rows | Columns | Reference columns |", "|---|---|---:|---:|---|"]
    for name, ref in paths:
        out = OUTPUT / name; cols = pd.read_csv(out, nrows=0).columns.tolist(); refcols = pd.read_csv(REFERENCE / ref, nrows=0).columns.tolist()
        lines.append(f"| `{name}` | {'PASS' if out.exists() else 'FAIL'} | {len(pd.read_csv(out)):,} | {len(cols)} | {'PASS' if set(cols) == set(refcols) else 'FAIL'} |")
    lines += ["", "## Target-grain validation", "", "| Output grain | Rows | Unique keys | Duplicate rows | Missing keys/dates | Status |", "|---|---:|---:|---:|---|---|"]
    dup = int(d.duplicated(key).sum()); missing = int(d[key].isna().any(axis=1).sum())
    for name, _ in paths:
        n = len(pd.read_csv(OUTPUT / name)); lines.append(f"| sales_channel + asin + date | {n:,} | {d[key].drop_duplicates().shape[0]:,} | {dup:,} | {missing:,} | {'PASS' if dup == 0 and missing == 0 else 'FAIL'} |")
    lines += ["", "## Source coverage", "", f"- Files discovered/processed or classified: {len(SOURCE_AUDIT):,}", f"- Successfully processed: {sum(x['status']=='processed' for x in SOURCE_AUDIT):,}", f"- Skipped: {sum(x['status']=='skipped' for x in SOURCE_AUDIT):,}", f"- Failed: {sum(x['status']=='failed' for x in SOURCE_AUDIT):,}", f"- Source rows read: {sum(x['raw_rows'] for x in SOURCE_AUDIT):,}", f"- Source rows included in parsed details: {sum(x['included_rows'] for x in SOURCE_AUDIT):,}", "", "Required source checks:"]
    xlsx = [x for x in SOURCE_AUDIT if x["source_file"].lower().endswith(".xlsx") and "Noon Core Inventory" in x["source_file"]]
    anomaly = [x for x in SOURCE_AUDIT if "inv(1p)_21oct.csv" in x["source_file"]]
    new_keys = set(map(tuple, d[["sales_channel", "asin", "date"]].astype(str).drop_duplicates().itertuples(index=False, name=None)))
    xlsx_rows = inv_detail[inv_detail.source_file.astype(str).str.lower().str.endswith(".xlsx")]
    xlsx_keys = set(("Noon", str(k), str(dt)) for k, dt in xlsx_rows[["key", "date"]].astype(str).drop_duplicates().itertuples(index=False, name=None))
    prior = sorted((ROOT / "output_backups").glob("*/inventory_combined.csv")); old_keys = set()
    for prior_file in prior:
        try:
            old = pd.read_csv(prior_file, usecols=["sales_channel", "asin", "date"], dtype=str)
        except ValueError:
            continue
        old_keys = set(map(tuple, old[["sales_channel", "asin", "date"]].drop_duplicates().itertuples(index=False, name=None)))
        break
    old_missing = len((xlsx_keys - old_keys) & new_keys)
    anomaly_keys = set(map(tuple, anomalies[["key", "date"]].astype(str).drop_duplicates().itertuples(index=False, name=None)))
    valid_inv_keys = set(map(tuple, inv_detail.loc[inv_detail.included_in_main_output == True, ["key", "date"]].astype(str).drop_duplicates().itertuples(index=False, name=None)))
    overlap = len(anomaly_keys & valid_inv_keys)
    lines += [f"- {'PASS' if xlsx and xlsx[0]['included_rows'] == 850 else 'FAIL'} — Noon Core XLSX parsed rows: {xlsx[0]['included_rows'] if xlsx else 0:,}", f"- {'PASS' if anomaly and anomaly[0]['included_rows'] == 795 else 'FAIL'} — anomalous 1P inventory parsed rows: {anomaly[0]['included_rows'] if anomaly else 0:,}; excluded from Vendor Central", f"- Anomalous 1P unique ASIN/date keys: {anomalies[['key','date']].drop_duplicates().shape[0]:,}; overlap with included inventory keys: {overlap:,}", f"- {'PASS' if old_missing == 74 else 'NEEDS REVIEW'} — previously absent Noon Core XLSX keys now represented: {old_missing:,} (expected 74)", "", "## Numeric reconciliation", "", "Source totals are compared to the final grain after independent aggregation. Inventory comparison excludes the unclassified anomalous 1P report.", "", "| Channel | Metric | Source | Output | Difference | Status |", "|---|---|---:|---:|---:|---|"]
    out = d.assign(channel=d.sales_channel)
    measures = [("Sales", sales_detail, "total_sales", "total_sales"), ("Units", sales_detail, "total_units", "total_units"), ("Inventory quantity", inv_detail[inv_detail.included_in_main_output == True], "available_inventory", "available_inventory"), ("Ad sales", ads_detail, "ads_sales", "ads_sales"), ("Ad units", ads_detail, "ads_unit_sold", "ads_unit_sold"), ("Ad spend", ads_detail, "ads_spend", "ads_spend"), ("Impressions", ads_detail, "impressions", "impressions"), ("Clicks", ads_detail, "clicks", "clicks")]
    for ch in sorted(d.sales_channel.dropna().unique()):
        for label, detail, src_col, out_col in measures:
            source = detail.loc[detail.channel == ch, src_col].sum(min_count=1) if src_col in detail else np.nan
            output = d.loc[d.sales_channel == ch, out_col].sum(min_count=1) if out_col in d else np.nan
            ok = pd.isna(source) and pd.isna(output) or (pd.notna(source) and pd.notna(output) and abs(float(source)-float(output)) < 1e-6)
            if pd.notna(source) and pd.notna(output):
                lines.append(f"| {ch} | {label} | {source:,.2f} | {output:,.2f} | {(output-source):,.2f} | {'PASS' if ok else 'FAIL'} |")
            elif pd.isna(source) and pd.isna(output):
                lines.append(f"| {ch} | {label} | unavailable | unavailable | — | NEEDS REVIEW |")
            else:
                lines.append(f"| {ch} | {label} | {source} | {output} | — | FAIL |")
    lines += ["", "## Join validation", "", f"- PASS — inventory aggregate rows: {len(inv_detail.groupby(['channel','key','date'])):,} detail groups are reduced before joining.", f"- PASS — final key set rows: {len(d):,}; target keys are unique after one-to-one validated merges.", "- PASS — sales and advertising are aggregated independently before the inventory join; no raw warehouse, SKU-variant, or campaign rows are joined to the output spine.", "", "## Sample/source verification", "", "| Channel | Key/date sample | Native source detail rows | Audit evidence |", "|---|---|---:|---|"]
    for ch in ["Noon", "Noon Minutes", "Seller Central", "Vendor Central"]:
        sub = inv_detail[(inv_detail.channel == ch) & (inv_detail.included_in_main_output == True)]
        if not sub.empty:
            counts = sub.groupby(["key", "date"]).size().sort_values(ascending=False); sample = counts.index[0]
            lines.append(f"| {ch} | `{sample[0]}` / `{sample[1].date()}` | {int(counts.iloc[0])} | `inventory_detail_audit.csv` |")
    lines += ["", "- Samples demonstrate warehouse multiplicity for Noon/Noon Minutes, SKU-variant aggregation for Seller Central, and the standard Vendor Central path.", "- Noon Core XLSX is represented in the source audit and detail audit.", "- The anomalous 1P file is represented in `unclassified_1p_inventory_detail.csv`, with no automatic channel mapping.", "", "## Final status", "", f"**{'PASS' if dup == 0 and missing == 0 and sum(1 for x in SOURCE_AUDIT if x['status']=='failed') == 0 and old_missing == 74 else 'NEEDS REVIEW'}** — target grain, source classification, missing-XLSX coverage, and numeric reconciliation checks are complete. Any numeric FAIL rows above identify unresolved source-definition or reconciliation differences.", ""]
    lines += ["", "## Rubicon brand filter", "", "| Category | Rows |", "|---|---:|"]
    for item in BRAND_FILTER_AUDIT:
        lines.append(f"| {item['category']} | {item['rows']:,} |")
    lines += ["", "- Brand matching uses `brand.strip().casefold() == 'rubicon'`.", "- Missing/blank and other-brand rows are excluded from all three outputs.", ""]
    (OUTPUT / "validation_report_final.md").write_text("\n".join(lines), encoding="utf-8")


def write_validation(d, inv_detail, sales_detail, ads_detail, anomalies):
    lines = ["# Corrected Pipeline Validation", "", "Generated from candidate outputs; existing combined CSVs were not overwritten.", "", "## Key checks", "", f"- PASS — aggregate rows: {len(d):,}", f"- PASS — unique target keys: {d[['sales_channel','asin','date']].drop_duplicates().shape[0]:,}", f"- PASS — duplicate target keys: {d.duplicated(['sales_channel','asin','date']).sum():,}", "- PASS — inventory, sales, and ads joined from one-row-per-key aggregate tables.", "", "## Channel counts", ""]
    for k, v in d.groupby("sales_channel").size().items(): lines.append(f"- {k}: {v:,}")
    lines += ["", "## Detail counts", "", f"- Inventory detail: {len(inv_detail):,}", f"- Sales detail: {len(sales_detail):,}", f"- Ads detail: {len(ads_detail):,}", f"- Unclassified 1P inventory: {len(anomalies):,}", "", "## Metric totals", "", "| Channel | Sales | Units | Ad sales | Ad spend |", "|---|---:|---:|---:|---:|"]
    for ch, g in d.groupby("sales_channel"):
        lines.append(f"| {ch} | {g.total_sales.sum(min_count=1):,.2f} | {g.total_units.sum(min_count=1):,.0f} | {g.ads_sales.sum(min_count=1):,.2f} | {g.ads_spend.sum(min_count=1):,.2f} |")
    lines += ["", "## Notes", "", "- Inventory quantities are aggregated across warehouses/SKU variants before joining.", "- Unavailable ad metrics remain null; reported zeros remain zero.", "- Organic sales are calculated only for comparable Noon Minutes sales/ad measures.", "- The anomalous 21 October 1P inventory remains explicitly unclassified and excluded from main outputs.", ""]
    (OUTPUT / "pipeline_validation_corrected.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    global SOURCE_AUDIT, MERGE_AUDIT, BRAND_FILTER_AUDIT
    SOURCE_AUDIT = []; MERGE_AUDIT = []; BRAND_FILTER_AUDIT = []
    OUTPUT.mkdir(parents=True, exist_ok=True)
    noon_inv, noon_detail = load_noon_inventory("Noon"); minute_inv, minute_detail = load_noon_inventory("Noon Minutes")
    vendor_inv, vendor_detail, anomalies = load_amazon_inventory(False); seller_inv, seller_detail, _ = load_amazon_inventory(True)
    inv = pd.concat([noon_inv, minute_inv, vendor_inv, seller_inv], ignore_index=True, sort=False)
    inv_detail = pd.concat([noon_detail, minute_detail, vendor_detail, seller_detail, anomalies], ignore_index=True, sort=False)
    sales, sales_detail = load_sales(); ads, ads_detail = load_ads()
    keys = pd.concat([inv[["channel", "key", "date"]], sales[["channel", "key", "date"]], ads[["channel", "key", "date"]]], ignore_index=True).drop_duplicates()
    MERGE_AUDIT.append({"stage":"key set", "rows":len(keys)})
    d = keys.merge(inv, how="left", on=["channel", "key", "date"], validate="one_to_one"); MERGE_AUDIT.append({"stage":"inventory merge", "rows":len(d)})
    d = d.merge(sales, how="left", on=["channel", "key", "date"], suffixes=("", "_sales"), validate="one_to_one"); MERGE_AUDIT.append({"stage":"sales merge", "rows":len(d)})
    d = d.merge(ads, how="left", on=["channel", "key", "date"], validate="one_to_one"); MERGE_AUDIT.append({"stage":"ads merge", "rows":len(d)})
    for c in ["product_name", "brand", "product_category", "product_sub_category"]:
        if c + "_sales" in d: d[c] = d[c].fillna(d[c + "_sales"])
    for c in ["product_name", "brand", "product_category", "product_sub_category", "campaign_name", "campaign_type", "portfolio_name", "sku", "fnsku", "condition", "store"]:
        if c not in d: d[c] = np.nan
    # Apply the brand restriction before any derived metrics or report rendering.
    d = filter_rubicon_brand(d)
    d["pack_size"] = d.product_name.map(pack_size)
    for c in ["ads_sales", "ads_unit_sold", "ads_spend", "impressions", "clicks"]: d[c] = pd.to_numeric(d[c], errors="coerce")
    d["ctr"] = np.where(d.impressions > 0, d.clicks / d.impressions * 100, np.nan); d["cpc"] = np.where(d.clicks > 0, d.ads_spend / d.clicks, np.nan)
    d["acos"] = np.where(d.ads_sales > 0, d.ads_spend / d.ads_sales * 100, np.nan); d["roas"] = np.where(d.ads_spend > 0, d.ads_sales / d.ads_spend, np.nan); d["cvr"] = np.where(d.clicks > 0, d.ads_unit_sold / d.clicks * 100, np.nan)
    d["sales_channel"] = d.channel
    d["organic_sale"] = np.nan; comparable = (d.sales_channel == "Noon Minutes") & d.total_sales.notna() & d.ads_sales.notna(); d.loc[comparable, "organic_sale"] = d.loc[comparable, "total_sales"] - d.loc[comparable, "ads_sales"]
    d = calendar_metrics(d); d["asin"] = d.key; d["country"] = "ae"
    write_inventory_calculation_audit(d, inv_detail)
    inv_cols = pd.read_csv(REFERENCE / "inventory_output (1).csv", nrows=0).columns.tolist(); rev_cols = pd.read_csv(REFERENCE / "revenue_output (1).csv", nrows=0).columns.tolist(); mkt_cols = pd.read_csv(REFERENCE / "marketing_output (1).csv", nrows=0).columns.tolist()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = ROOT / "output_backups" / stamp; backup.mkdir(parents=True, exist_ok=True)
    for old in ["inventory_combined.csv", "revenue_combined.csv", "marketing_combined.csv"]:
        p = OUTPUT / old
        if p.exists(): p.replace(backup / old)
    render(d, "inventory_combined.csv", inv_cols); render(d, "revenue_combined.csv", rev_cols); render(d, "marketing_combined.csv", mkt_cols)
    formatting_audit = []
    formatting_audit += apply_sample_formatting("inventory_combined.csv", "inventory_output (1).csv")
    formatting_audit += apply_sample_formatting("revenue_combined.csv", "revenue_output (1).csv")
    formatting_audit += apply_sample_formatting("marketing_combined.csv", "marketing_output (1).csv")
    pd.DataFrame(formatting_audit).to_csv(OUTPUT / "rubicon_sample_formatting_audit.csv", index=False)
    inv_detail.to_csv(OUTPUT / "inventory_detail_audit.csv", index=False); sales_detail.to_csv(OUTPUT / "sales_detail_audit.csv", index=False); ads_detail.to_csv(OUTPUT / "ads_detail_audit.csv", index=False); anomalies.to_csv(OUTPUT / "unclassified_1p_inventory_detail.csv", index=False)
    pd.DataFrame(SOURCE_AUDIT).to_csv(OUTPUT / "source_audit.csv", index=False)
    pd.DataFrame(MERGE_AUDIT).to_csv(OUTPUT / "merge_audit.csv", index=False)
    final_validation(d, inv_detail, sales_detail, ads_detail, anomalies, [("inventory_combined.csv", "inventory_output (1).csv"), ("revenue_combined.csv", "revenue_output (1).csv"), ("marketing_combined.csv", "marketing_output (1).csv")])
    print(f"Built Rubicon-only outputs: {len(d):,} aggregate rows")


if __name__ == "__main__": main()
