"""Phase 2 step 1: export the measure catalogue and DAX reference results from the live model.

Run with Power BI Desktop open on PBIReport.pbip:
    ..\\.venv\\Scripts\\python.exe extract_reference.py

Outputs (all under _DaxValidation):
    measures_catalog.json / .csv      every measure: table, name, folder, format, description, expression
    reference/queries/<grain>.dax     the exact DAX used for each grain
    reference/<grain>.csv             long format: grain, key (JSON), measure, value, value_type
    reference/_manifest.csv           rows, cells, seconds, SHA-256 per grain file
"""
from __future__ import annotations

import decimal
import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from pbi_client import PbiClient

HERE = Path(__file__).parent
REF = HERE / "reference"
(REF / "queries").mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- measure groups by folder
FOLDERS = {
    "base": ["00 Base"], "narr": ["01 Narrative"], "perf": ["02 Performance"], "cust": ["03 Customers"],
    "acq": ["04 Acquisition"], "basket": ["05 Basket"], "timing": ["06 Timing"], "geo": ["07 Geography"],
    "trend": ["08 Trend"], "surv": ["09 Survival"], "gov": ["10 Governance"], "stats": ["11 Statistics"],
    "help": ["12 Helpers"],
}


def tvalue(v):
    """(text, type) with full precision."""
    if v is None:
        return "", "blank"
    if isinstance(v, bool):
        return str(v), "bool"
    if isinstance(v, decimal.Decimal):
        return format(v, "f"), "decimal"
    if isinstance(v, int):
        return str(v), "int"
    if isinstance(v, float):
        return repr(v), "double"
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%dT%H:%M:%S"), "datetime"
    return str(v), "text"


def dax_list(values, quote=True):
    if quote:
        return "{ " + ", ".join('"' + str(v).replace('"', '""') + '"' for v in values) + " }"
    return "{ " + ", ".join(str(v) for v in values) + " }"


ERRORS: list[dict] = []


def dax_literal(v):
    if v is None:
        return "BLANK ()"
    if isinstance(v, bool):
        return "TRUE ()" if v else "FALSE ()"
    if isinstance(v, (int, float, decimal.Decimal)):
        return str(v)
    if isinstance(v, pd.Timestamp):
        return f"DATE ( {v.year}, {v.month}, {v.day} )"
    return '"' + str(v).replace('"', '""') + '"'


def isolate_errors(c, rows_expr, cols):
    """Query each measure alone; for a measure that still fails, query it row by row. Error cells -> '#ERROR'."""
    keys = c.query(f"EVALUATE {rows_expr}") if rows_expr else pd.DataFrame([{}])
    out = keys.copy()
    key_cols = list(keys.columns)
    for k, m in cols.items():
        try:
            q = f'EVALUATE ADDCOLUMNS ( {rows_expr}, "{k}", [{m}] )' if rows_expr else f'EVALUATE ROW ( "{k}", [{m}] )'
            part = c.query(q)
            out = out.merge(part, on=key_cols, how="left") if key_cols else pd.concat([out, part], axis=1)
        except Exception:
            vals = []
            for _, r in keys.iterrows():
                if key_cols:
                    tup = ", ".join(dax_literal(r[col]) for col in key_cols)
                    cols_ref = ", ".join(key_cols)
                    q = f'EVALUATE ROW ( "v", CALCULATE ( [{m}], TREATAS ( {{ ( {tup} ) }}, {cols_ref} ) ) )'
                else:
                    q = f'EVALUATE ROW ( "v", [{m}] )'
                try:
                    vals.append(c.query(q).iloc[0, 0])
                except Exception as e:
                    vals.append("#ERROR")
                    ERRORS.append({"measure": m, "key": {col: str(r[col]) for col in key_cols}, "error": str(e).splitlines()[0][:200]})
            out[f"[{k}]"] = vals
    return out


def main():
    t0 = time.time()
    c = PbiClient()
    cat = c.query("""EVALUATE SELECTCOLUMNS ( INFO.VIEW.MEASURES (), "Table", [Table], "Name", [Name],
        "DisplayFolder", [DisplayFolder], "FormatString", [FormatStringDefinition], "Description", [Description],
        "Expression", [Expression] ) ORDER BY [DisplayFolder], [Name]""")
    cat.columns = [x.strip("[]") for x in cat.columns]
    cat.to_csv(HERE / "measures_catalog.csv", index=False, encoding="utf-8")
    (HERE / "measures_catalog.json").write_text(json.dumps(cat.to_dict("records"), indent=1, default=str), encoding="utf-8")
    measures = list(cat["Name"])
    by_folder = {k: [m for m, f in zip(cat["Name"], cat["DisplayFolder"]) if f in v] for k, v in FOLDERS.items()}

    def pick(*groups):
        out = []
        for g in groups:
            out += by_folder[g]
        return out

    ALL = measures
    ORDERS = pick("base", "perf", "cust", "acq", "basket", "timing", "geo", "gov", "stats")
    SURV = pick("surv") + ["Subscribers Outside Survival Scope", "Invalid Tenure Subscribers", "Headline Subscribers"]

    # deterministic samples drawn from the model itself
    zips_top = c.query("""EVALUATE TOPN ( 100, ADDCOLUMNS ( FILTER ( VALUES ( ZipCensus[zcta5] ), NOT ISBLANK ( ZipCensus[zcta5] ) ), "@o", [Orders] ), [@o], DESC, ZipCensus[zcta5], ASC )""")
    zips_all = c.query("""EVALUATE FILTER ( VALUES ( Orders[ZipKey] ), NOT ISBLANK ( Orders[ZipKey] ) ) ORDER BY Orders[ZipKey]""")
    top = list(zips_top.iloc[:, 0])
    others = [z for z in zips_all.iloc[:, 0] if z not in set(top)]
    zip_sample = top + others[:: max(1, len(others) // 60)][:60]
    hh_all = c.query("""EVALUATE FILTER ( VALUES ( Households[HouseholdId] ), Households[HouseholdId] <> 0 ) ORDER BY Households[HouseholdId]""")
    hh = list(hh_all.iloc[:, 0])
    hh_multi = c.query("""EVALUATE TOPN ( 100, ADDCOLUMNS ( FILTER ( VALUES ( Orders[HouseholdId] ), Orders[HouseholdId] <> 0 ), "@o", [Orders] ), [@o], DESC, Orders[HouseholdId], ASC )""")
    hh_sample = sorted(set(hh[:: len(hh) // 300][:300] + list(hh_multi.iloc[:, 0]) + [0]))
    tenure_grid = sorted(set(list(range(0, 1096, 5)) + [1, 2, 30, 89, 90, 91, 180, 364, 365, 366, 729, 730, 731, 1095]))

    grains = [
        # name, row table expression (None = single row), measures
        ("total", None, ALL),
        ("year", "VALUES ( 'Calendar'[Year] )", ALL),
        ("year_month", "FILTER ( VALUES ( 'Calendar'[YearMonth] ), 'Calendar'[YearMonth] >= \"2009-09\" && 'Calendar'[YearMonth] <= \"2016-12\" )", pick("base", "perf", "cust")),
        ("month_of_year", "VALUES ( 'Calendar'[MonthAbbr] )", ORDERS),
        ("day_of_week", "VALUES ( 'Calendar'[DOW] )", ORDERS),
        ("season", "VALUES ( 'Calendar'[Season] )", ORDERS),
        ("holiday_window", "VALUES ( 'Calendar'[IsHolidayWindow] )", ORDERS),
        ("channel_group", "VALUES ( Campaigns[ChannelGroup] )", ALL),
        ("channel", "VALUES ( Campaigns[Channel] )", ORDERS),
        ("free_shipping", "VALUES ( Campaigns[FreeShippingFlag] )", ORDERS),
        ("payment_method", "VALUES ( Orders[PaymentMethod] )", ALL),
        ("spend_band", "VALUES ( Orders[SpendBand] )", ORDERS),
        ("product_group", "VALUES ( Products[GroupName] )", ALL),
        ("ship_delay_band", "VALUES ( OrderLines[ShipDelayBand] )", ORDERS),
        ("gender", "VALUES ( Customers[Gender] )", ALL),
        ("first_channel", "VALUES ( Households[FirstChannelGroup] )", ALL),
        ("first_spend_band", "VALUES ( Households[FirstSpendBand] )", ALL),
        ("first_payment", "VALUES ( Households[FirstPaymentMethod] )", ORDERS),
        ("household_size", "VALUES ( Households[HouseholdSize] )", ORDERS),
        ("start_season", "VALUES ( Households[StartSeason] )", ORDERS),
        ("first_order_year", "VALUES ( Households[FirstOrderYear] )", ORDERS),
        ("state", "VALUES ( Orders[State] )", pick("base", "cust", "geo", "gov")),
        ("income_band", "VALUES ( ZipCensus[IncomeBand] )", ORDERS + pick("trend")),
        ("zip_sample", f"TREATAS ( {dax_list(zip_sample)}, ZipCensus[zcta5] )", pick("base", "cust", "geo", "trend", "help")),
        ("cutoff", "VALUES ( 'Cutoff Date'[Cutoff Label] )", ALL),
        ("cutoff_x_relative_year", "CROSSJOIN ( VALUES ( 'Cutoff Date'[Cutoff Label] ), VALUES ( 'Relative Year'[Relative Year] ) )", pick("trend") + ["Selected Cutoff"]),
        ("relative_year", "VALUES ( 'Relative Year'[Relative Year] )", pick("trend")),
        ("year_x_channel_group", "CROSSJOIN ( VALUES ( 'Calendar'[Year] ), VALUES ( Campaigns[ChannelGroup] ) )", pick("base", "perf", "cust", "acq")),
        ("household_sample", f"TREATAS ( {dax_list(hh_sample, quote=False)}, Households[HouseholdId] )", pick("base", "perf", "cust", "acq", "basket", "timing", "geo", "stats")),
        ("market", "VALUES ( Subscribers[Market] )", ALL),
        ("subscriber_channel", "VALUES ( Subscribers[Channel] )", SURV),
        ("rate_plan", "VALUES ( Subscribers[RatePlan] )", SURV),
        ("stop_type", "VALUES ( Subscribers[StopTypeName] )", SURV),
        ("tenure_band", "VALUES ( Subscribers[TenureBand] )", SURV),
        ("survival_scope", "VALUES ( Subscribers[InSurvivalScope] )", SURV),
        ("tenure_grid", f"TREATAS ( {dax_list(tenure_grid, quote=False)}, 'Tenure Days'[Tenure Day] )", SURV),
        ("tenure_x_market", f"CROSSJOIN ( TREATAS ( {dax_list(list(range(0, 1096, 30)) + [365], quote=False)}, 'Tenure Days'[Tenure Day] ), VALUES ( Subscribers[Market] ) )", SURV),
        ("tenure_window", "VALUES ( 'Tenure Days'[Tenure Window] )", SURV),
        ("start_year_x_market", "CROSSJOIN ( FILTER ( VALUES ( 'Calendar'[Year] ), 'Calendar'[Year] >= 2004 && 'Calendar'[Year] <= 2006 ), VALUES ( Subscribers[Market] ) )", SURV),
        ("start_month_2005", "FILTER ( VALUES ( 'Calendar'[YearMonth] ), LEFT ( 'Calendar'[YearMonth], 4 ) = \"2005\" )", SURV),
    ]

    manifest = []
    for name, rows_expr, ms in grains:
        cols = {f"m{i:03d}": m for i, m in enumerate(ms)}
        body = ",\n    ".join(f'"{k}", [{m}]' for k, m in cols.items())
        if rows_expr is None:
            dax = f"EVALUATE ROW (\n    {body}\n)"
        else:
            dax = f"EVALUATE ADDCOLUMNS (\n    {rows_expr},\n    {body}\n)"
        s = time.time()
        try:
            df = c.query(dax, timeout_s=1800)
        except Exception as e:  # a measure raised a DAX error: isolate it per measure, then per row
            print(f"  {name}: query error ({str(e).splitlines()[0][:80]}); isolating per measure / row", flush=True)
            df = isolate_errors(c, rows_expr, cols)
            dax += "\n-- grain re-run per measure and per row because a measure raised an error (see _errors.csv)"
        (REF / "queries" / f"{name}.dax").write_text(dax, encoding="utf-8")
        secs = round(time.time() - s, 2)
        key_cols = [col for col in df.columns if col.strip("[]") not in cols]
        recs = []
        for _, r in df.iterrows():
            key = {k: (None if r[k] is None else tvalue(r[k])[0]) for k in key_cols}  # BLANK -> JSON null; "" stays ""
            for col in df.columns:
                cc = col.strip("[]")
                if cc in cols:
                    v, t = tvalue(r[col])
                    if v == "#ERROR" and t == "text":
                        v, t = "", "error"
                    recs.append({"grain": name, "key": json.dumps(key, sort_keys=True), "measure": cols[cc], "value": v, "value_type": t})
        out = pd.DataFrame(recs)
        path = REF / f"{name}.csv"
        out.to_csv(path, index=False, encoding="utf-8")
        manifest.append({"grain": name, "file": path.name, "rows": len(df), "measures": len(ms), "cells": len(out),
                         "query_seconds": secs, "sha256": hashlib.sha256(path.read_bytes()).hexdigest().upper()})
        print(f"{name:<26}{len(df):>6} rows {len(ms):>4} measures {len(out):>7} cells {secs:>8}s", flush=True)
    pd.DataFrame(manifest).to_csv(REF / "_manifest.csv", index=False)
    pd.DataFrame(ERRORS, columns=["measure", "key", "error"]).to_csv(REF / "_errors.csv", index=False)
    meta = {"extracted": pd.Timestamp.now().isoformat(timespec="seconds"), "port": c.port, "measures": len(measures),
            "zip_sample": zip_sample, "household_sample": hh_sample, "tenure_grid": tenure_grid}
    (REF / "_samples.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    c.close()
    print(f"done in {time.time() - t0:.0f}s; {sum(m['cells'] for m in manifest):,} reference cells")


if __name__ == "__main__":
    main()
