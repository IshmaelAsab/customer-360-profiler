"""Household customer signatures (reference chapter 13) built as of a cutoff date.

Rule: every input uses only facts dated before the cutoff (OrderDate < cutoff; ShipDate < cutoff for shipping
features); targets come from [cutoff, cutoff + 365 days). `naive=True` ignores the cutoff for inputs (lifetime
summaries) and exists only to measure leakage (H3).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import TARGET_DAYS

PAY = {"VI": "pt_vi", "MC": "pt_mc", "AE": "pt_ae", "DB": "pt_db"}
CHAN = {"PARTNER": "ca_partner", "WEB": "ca_web", "AD": "ca_ad", "MAIL": "ca_mail", "INSERT": "ca_insert_email", "EMAIL": "ca_insert_email"}
GROUPS = ["BOOK", "ARTWORK", "OCCASION", "FREEBIE", "GAME", "APPAREL", "CALENDAR"]


def enrich_orders(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Orders with household, channel, calendar and census attributes (one row per order)."""
    o = t["Orders"].copy()
    o = o.merge(t["Customers"][["CustomerId", "Gender"]], on="CustomerId", how="left")
    o = o.merge(t["Campaigns"][["CampaignId", "Channel", "ChannelGroup", "Discount", "FreeShippingFlag"]], on="CampaignId", how="left")
    cal = t["Calendar"][["Date", "DOW", "IsHolidayWindow", "Season"]].rename(columns={"Date": "OrderDate"})
    o = o.merge(cal, on="OrderDate", how="left")
    zc = t["ZipCensus"][["zcta5", "MedianHHInc", "pctBachelorsormore", "pctPoor", "pctNumHHPubAssist", "Latitude", "Longitude", "TotPop"]]
    o = o.merge(zc, left_on="ZipKey", right_on="zcta5", how="left").drop(columns=["zcta5"])
    return o


def enrich_lines(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    ol = t["OrderLines"].merge(t["Products"][["ProductId", "GroupName"]], on="ProductId", how="left")
    return ol.merge(t["Orders"][["OrderId", "HouseholdId", "OrderDate"]], on="OrderId", how="left")


def _pivot_count(df, key, col, mapping, prefix_other):
    x = df[[key, col]].copy()
    x["k"] = x[col].map(mapping).fillna(prefix_other)
    return pd.crosstab(x[key], x["k"])


def household_signature(orders: pd.DataFrame, lines: pd.DataFrame, households: pd.DataFrame,
                        cutoff: pd.Timestamp, naive: bool = False, with_target: bool = True) -> pd.DataFrame:
    """One row per household with at least one order before the cutoff (the driving table, pattern 2)."""
    o = orders[orders["HouseholdId"] != 0]
    ob = o if naive else o[o["OrderDate"] < cutoff]
    ob = ob[ob["HouseholdId"].isin(o.loc[o["OrderDate"] < cutoff, "HouseholdId"])]
    lb = lines[lines["OrderId"].isin(ob["OrderId"])]
    if not naive:
        lb = lb[lb["ShipDate"] < cutoff]
    g = ob.groupby("HouseholdId")
    s = pd.DataFrame({
        "n_orders": g.size(),
        "revenue": g["TotalPrice"].sum(),
        "units": g["NumUnits"].sum(),
        "first_order_date": g["OrderDate"].min(),
        "last_order_date": g["OrderDate"].max(),
        "max_order_value": g["TotalPrice"].max(),
        "n_orders_gt200": g["TotalPrice"].apply(lambda v: int((v > 200).sum())),
        "n_states": g["State"].nunique(),
    })
    s["aov"] = s["revenue"] / s["n_orders"]
    s["recency_days"] = (cutoff - s["last_order_date"]).dt.days
    s["tenure_days"] = (cutoff - s["first_order_date"]).dt.days
    s["orders_per_year"] = s["n_orders"] / np.maximum(s["tenure_days"], 1) * 365.25
    # pattern 5: payment, channel, relative-year pivots
    s = s.join(_pivot_count(ob, "HouseholdId", "PaymentType", PAY, "pt_other"), how="left")
    s = s.join(_pivot_count(ob, "HouseholdId", "Channel", CHAN, "ca_other"), how="left")
    ry = (cutoff.year - ob["OrderDate"].dt.year).clip(lower=0, upper=7)
    yr = pd.crosstab(ob["HouseholdId"], ry.map(lambda k: f"yr_{k}" if k < 7 else "yr_7_plus"))
    s = s.join(yr, how="left")
    # product groups: line counts and order presence
    lg = lb.copy()
    lg["grp"] = lg["GroupName"].where(lg["GroupName"].isin(GROUPS), "OTHER").str.lower()
    s = s.join(pd.crosstab(lg["HouseholdId"], lg["grp"]).add_prefix("line_"), how="left")
    pres = lg.drop_duplicates(["OrderId", "grp"])
    s = s.join(pd.crosstab(pres["HouseholdId"], pres["grp"]).add_prefix("orders_with_"), how="left")
    s["n_groups"] = lg.groupby("HouseholdId")["grp"].nunique()
    # pattern 6: complex summaries
    lg2 = lb.groupby("HouseholdId")
    s["n_products"] = lg2["ProductId"].nunique()
    s["max_products_per_order"] = lb.groupby(["HouseholdId", "OrderId"])["ProductId"].nunique().groupby("HouseholdId").max()
    s["mean_ship_delay"] = lg2["ShipDelayDays"].mean()
    s["max_ship_delay"] = lg2["ShipDelayDays"].max()
    late = lb[lb["ShipDelayDays"] > 7].groupby("HouseholdId")["OrderId"].nunique()
    s["n_orders_ship_gt7"] = late
    # pattern 7 / 11: day of week, weekend counts (orders with value > 0 and units > 0), holiday window
    s = s.join(pd.crosstab(ob["HouseholdId"], ob["DOW"]).add_prefix("dw_").rename(columns=str.lower), how="left")
    pos = ob[(ob["TotalPrice"] > 0) & (ob["NumUnits"] > 0)]
    wk = pos[pos["DOW"].isin(["Sat", "Sun"])]
    s["pos_orders"] = pos.groupby("HouseholdId").size()
    s["pos_units"] = pos.groupby("HouseholdId")["NumUnits"].sum()
    s["pos_dollars"] = pos.groupby("HouseholdId")["TotalPrice"].sum()
    s["weekend_orders"] = wk.groupby("HouseholdId").size()
    s["weekend_units"] = wk.groupby("HouseholdId")["NumUnits"].sum()
    s["weekend_dollars"] = wk.groupby("HouseholdId")["TotalPrice"].sum()
    s["holiday_window_orders"] = ob[ob["IsHolidayWindow"] == "Yes"].groupby("HouseholdId").size()
    s["discounted_orders"] = ob[ob["Discount"].fillna(0) > 0].groupby("HouseholdId").size()
    count_cols = [c for c in s.columns if c.startswith(("pt_", "ca_", "yr_", "line_", "orders_with_", "dw_", "n_", "weekend_", "pos_", "holiday", "discounted"))]
    s[count_cols] = s[count_cols].fillna(0)
    for c in s.columns:  # nullable ints -> plain numpy types for modelling
        if str(s[c].dtype) in ("Int64", "Float64"):
            s[c] = s[c].astype("float64")
    # pattern 4: first-order attributes from the Households dimension (pre-cutoff by construction: the household's
    # first order is before the cutoff for every household in the driver). Household composition is NOT taken from the
    # dimension: Households[Members/Males/Females] count customer records over the whole life and, because every
    # CustomerId has exactly one order, they reveal future orders (target leakage found in notebook 12). Composition is
    # rebuilt as of the cutoff from the customers whose (single) order is in `ob`.
    hh_cols = ["HouseholdId", "FirstOrderValue", "FirstChannel", "FirstChannelGroup",
               "FirstPaymentMethod", "FirstSpendBand", "FirstSpendBandSort", "FirstState", "FirstZipKey", "StartSeason",
               "HasFirstDayTie", "FirstDayOrders"]
    s = s.join(households[hh_cols].set_index("HouseholdId"), how="left")
    comp = ob[ob["CustomerId"] != 0].drop_duplicates("CustomerId")
    if "Gender" in comp.columns:
        g2 = comp.groupby("HouseholdId")
        s["members_at_cutoff"] = g2.size()
        s["males_at_cutoff"] = g2["Gender"].apply(lambda v: int((v == "Male").sum()))
        s["females_at_cutoff"] = g2["Gender"].apply(lambda v: int((v == "Female").sum()))
    s.index.name = "HouseholdId"
    s = s.reset_index()
    s["cutoff"] = cutoff
    s["is_naive"] = naive
    if with_target:
        win = o[(o["OrderDate"] >= cutoff) & (o["OrderDate"] < cutoff + pd.Timedelta(days=TARGET_DAYS))]
        tg = win.groupby("HouseholdId").agg(target_orders=("OrderId", "size"), target_revenue=("TotalPrice", "sum"))
        s = s.merge(tg, on="HouseholdId", how="left")
        s[["target_orders", "target_revenue"]] = s[["target_orders", "target_revenue"]].fillna(0)
        s["target_buy"] = (s["target_orders"] > 0).astype(int)
        s["target_window_days"] = min(TARGET_DAYS, (pd.Timestamp("2016-09-21") - cutoff).days)
    return s


def add_geography(sig: pd.DataFrame, zipcensus: pd.DataFrame) -> pd.DataFrame:
    """Pattern 3/7: census of the first valid ZIP, plus miles and bearing from the household centroid."""
    zc = zipcensus[["zcta5", "MedianHHInc", "pctBachelorsormore", "pctPoor", "pctNumHHPubAssist", "pctOwnerOcc", "TotPop", "Latitude", "Longitude"]]
    out = sig.merge(zc, left_on="FirstZipKey", right_on="zcta5", how="left").drop(columns=["zcta5"])
    lat0, lon0 = out["Latitude"].mean(), out["Longitude"].mean()
    dy = out["Latitude"] - lat0
    dx = (out["Longitude"] - lon0) * np.cos(np.radians(lat0))
    out["miles_from_centroid"] = 69.0 * np.sqrt(dy ** 2 + dx ** 2)
    out["direction_degrees"] = (np.degrees(np.arctan2(dy, dx)) + 360) % 360
    return out


def weekend_scores(sig: pd.DataFrame, prior_weight: float | None = None) -> pd.DataFrame:
    """Pattern 11: raw shares, compound odds score, and prior-shrunk weekend share."""
    out = sig.copy()
    for c in ["weekend_orders", "weekend_units", "weekend_dollars", "pos_orders", "pos_units", "pos_dollars"]:
        out[c] = out[c].astype("float64")
    out["wk_order_share"] = out["weekend_orders"] / out["pos_orders"].replace(0, np.nan)
    out["wk_unit_share"] = out["weekend_units"] / out["pos_units"].replace(0, np.nan)
    out["wk_dollar_share"] = out["weekend_dollars"] / out["pos_dollars"].replace(0, np.nan)
    o, u, d = out["wk_order_share"], out["wk_unit_share"], out["wk_dollar_share"]
    odds = (o / (1 - o)) * (u / (1 - u)) * (d / (1 - d))
    out["weekend_score"] = np.where((o == 1) | (u == 1) | (d == 1), 1.0, odds)
    prior = out["weekend_orders"].sum() / out["pos_orders"].sum()
    k = prior_weight if prior_weight is not None else 5.0
    out["wk_order_share_shrunk"] = (out["weekend_orders"] + k * prior) / (out["pos_orders"] + k)
    out.attrs["weekend_prior"] = prior
    out.attrs["prior_weight"] = k
    return out
