"""Rebuild every semantic-model table from the offline extracts in _Data\\raw.

Each function mirrors one Power Query partition (and the DAX calculated columns of that table)
exactly as saved in PBIReport.SemanticModel\\definition. Currency (Fixed Decimal) columns are held
as int64 ten-thousandths ("scaled") so sums are exact, like the VertiPaq engine.

Usage:
    from pipeline import load_model
    model = load_model()          # dict name -> DataFrame, cached to _DaxValidation\\_cache\\*.parquet
"""
from __future__ import annotations

import decimal
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
RAW = HERE.parent / "_Data" / "raw"
CACHE = HERE / "_cache"

SCALE = 10_000  # Fixed Decimal: 4 decimal places
CURRENCY = {  # (table, column) stored as scaled int64
    ("Orders", "TotalPrice"), ("OrderLines", "UnitPrice"), ("OrderLines", "TotalPrice"),
    ("Products", "FullPrice"), ("Households", "FirstOrderValue"), ("Subscribers", "MonthlyFee"),
    ("ZipCensus", "LandSQMI"), ("ZipCensus", "MedianAge"), ("ZipCensus", "MedianHHInc"), ("ZipCensus", "AvgHHInc"),
    ("ZipCensus", "pctBachelorsormore"), ("ZipCensus", "pctPoor"), ("ZipCensus", "pctNumHHPubAssist"),
    ("ZipCensus", "pctOwnerOcc"), ("ZipCensus", "pctRenterOcc"), ("ZipCensus", "pctAge65_74"),
    ("ZipCensus", "pctAge75_84"), ("ZipCensus", "pctFamHHs"),
}
SPEND_LABELS = ["$0", "Under $25", "$25-49", "$50-99", "$100-199", "$200+"]


# ------------------------------------------------------------------ Power Query helpers
def read_tsv(name: str, columns: list[str] | None = None) -> pd.DataFrame:
    """ReadTsv: UTF-8, tab, header, QuoteStyle.None, all text; empty fields (SQL NULL) and the NUL character
    that bcp writes for SQL empty strings both become null (fix M2, Phase 2)."""
    df = pd.read_csv(RAW / f"{name}.tsv", sep="\t", dtype=str, keep_default_na=False, na_values=[],
                     quoting=3, usecols=columns, encoding="utf-8", engine="c")
    if columns:
        df = df[columns]
    return df.apply(_nullify)


def _nullify(s: pd.Series) -> pd.Series:
    return s.where(s.notna() & (s != "") & (s != "\x00"), None)


def to_int(s: pd.Series) -> pd.Series:
    return pd.to_numeric(_nullify(s), errors="raise").astype("Int64")


def to_currency(s: pd.Series) -> pd.Series:
    """Currency.Type (en-US): number rounded to 4 dp (Power Query rounds half to even), held scaled."""
    def conv(x):
        if x is None or x == "" or (isinstance(x, float) and np.isnan(x)):
            return pd.NA
        d = decimal.Decimal(x).quantize(decimal.Decimal("0.0001"), rounding=decimal.ROUND_HALF_EVEN)
        return int(d * SCALE)
    return s.map(conv).astype("Int64")


def to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(_nullify(s), format="%Y-%m-%d", errors="raise")


def spend_band_sort(scaled: pd.Series) -> pd.Series:
    a = scaled.astype("float64") / SCALE
    out = np.select([a.isna() | (a <= 0), a < 25, a < 50, a < 100, a < 200], [1, 2, 3, 4, 5], 6)
    return pd.Series(out, index=scaled.index).astype("int64")


def payment_name(code: pd.Series) -> pd.Series:
    m = {"VI": "Visa", "MC": "MasterCard", "AE": "American Express", "DB": "Debit card", "OC": "Other card"}
    return code.map(m).fillna("Unknown")


def channel_group_sort(ch: pd.Series, null_sort: int | None = None) -> pd.Series:
    m = {"PARTNER": 1, "WEB": 2, "AD": 3, "MAIL": 4, "INSERT": 5, "EMAIL": 5}
    out = ch.map(m).fillna(6)
    if null_sort is not None:
        out = out.where(ch.notna(), null_sort)
    return out.astype("int64")


CHANNEL_GROUPS = ["PARTNER", "WEB", "AD", "MAIL", "INSERT/EMAIL", "OTHER", "Unknown"]


# ------------------------------------------------------------------ tables
def calendar() -> pd.DataFrame:
    cols = ["Date", "DOW", "DOWint", "Year", "Month", "DOM", "MonthAbbr", "DOY", "NumHolidays", "HolidayName", "HolidayType", "hol_National"]
    df = read_tsv("Calendar", cols)
    df["Date"] = to_date(df["Date"])
    for c in ["DOWint", "Year", "Month", "DOM", "DOY", "NumHolidays"]:
        df[c] = to_int(df[c])
    df = df[(df["Date"] >= "1958-01-01") & (df["Date"] <= "2016-12-31")].copy()
    nat = df["hol_National"].notna() & (df["hol_National"].fillna("").str.strip() != "")
    win = set()
    for h in df.loc[nat, "Date"]:
        win.update(pd.date_range(h - pd.Timedelta(days=7), periods=15, freq="D"))
    df["IsHolidayWindow"] = np.where(df["Date"].isin(win), "Yes", "No")
    df["Quarter"] = "Q" + np.ceil(df["Month"].astype(float) / 3).astype(int).astype(str)
    df["YearMonth"] = df["Year"].astype(str) + "-" + df["Month"].astype(int).map("{:02d}".format)
    df["YearMonthSort"] = (df["Year"] * 100 + df["Month"]).astype("int64")
    df["IsWeekend"] = np.where(df["DOW"].isin(["Sat", "Sun"]), "Yes", "No")
    m = df["Month"].astype(int)
    df["SeasonSort"] = np.select([m.isin([12, 1, 2]), m <= 5, m <= 8], [1, 2, 3], 4)
    df["Season"] = df["SeasonSort"].map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn"})
    df["IsNationalHoliday"] = np.where(nat, "Yes", "No")
    df = df.drop(columns=["hol_National"])
    for c in ["HolidayName", "HolidayType"]:
        df[c] = df[c].where(df[c].notna() & (df[c].fillna("").str.strip() != ""), "(none)")
    return df.sort_values("Date").reset_index(drop=True)


def campaigns() -> pd.DataFrame:
    df = read_tsv("Campaigns", ["CampaignId", "Channel", "Discount", "FreeShppingFlag"])
    df["CampaignId"] = to_int(df["CampaignId"])
    df["Discount"] = to_int(df["Discount"])
    df = df.rename(columns={"FreeShppingFlag": "FreeShippingFlag"})
    df["FreeShippingFlag"] = np.where(df["FreeShippingFlag"] == "Y", "Yes", "No")
    df["HasDiscount"] = np.where(df["Discount"] > 0, "Yes", "No")
    df["ChannelGroupSort"] = channel_group_sort(df["Channel"])
    df["ChannelGroup"] = df["ChannelGroupSort"].map(lambda i: CHANNEL_GROUPS[i - 1])
    return df


def products() -> pd.DataFrame:
    df = read_tsv("Products", ["ProductId", "GroupCode", "GroupName", "IsInStock", "FullPrice"])
    df["ProductId"] = to_int(df["ProductId"])
    df["FullPrice"] = to_currency(df["FullPrice"])
    df["GroupName"] = df["GroupName"].where(df["GroupName"].notna() & (df["GroupName"] != "#N/A"), "UNKNOWN")
    df["IsInStock"] = np.where(df["IsInStock"] == "Y", "Yes", "No")
    return df


def customers() -> pd.DataFrame:
    df = read_tsv("Customers", ["CustomerId", "HouseholdId", "Gender"])
    df["CustomerId"] = to_int(df["CustomerId"])
    df["HouseholdId"] = to_int(df["HouseholdId"])
    df["Gender"] = df["Gender"].map({"M": "Male", "F": "Female"}).fillna("Unknown")
    unknown = pd.DataFrame({"CustomerId": pd.array([0], "Int64"), "HouseholdId": pd.array([0], "Int64"), "Gender": ["Unknown"]})
    df = pd.concat([unknown, df], ignore_index=True)
    df["IsKnownCustomer"] = np.where(df["CustomerId"] == 0, "No", "Yes")
    return df


def orders() -> pd.DataFrame:
    df = read_tsv("Orders")
    for c in ["OrderId", "CustomerId", "CampaignId", "NumOrderLines", "NumUnits"]:
        df[c] = to_int(df[c])
    df["OrderDate"] = to_date(df["OrderDate"])
    df["TotalPrice"] = to_currency(df["TotalPrice"])
    cust = read_tsv("Customers", ["CustomerId", "HouseholdId"]).astype({"CustomerId": "int64", "HouseholdId": "int64"})
    df = df.merge(cust, on="CustomerId", how="left")
    df["HouseholdId"] = df["HouseholdId"].fillna(0).astype("Int64")
    z = df["ZipCode"]
    valid = z.notna() & z.fillna("").str.fullmatch(r"[0-9]{5}")
    df["ZipKey"] = z.where(valid, None)
    df["IsValidZip"] = np.where(valid, "Yes", "No")
    df["IsWeekend"] = np.where(df["OrderDate"].dt.dayofweek >= 5, "Yes", "No")  # Day.Monday: Mon=0 .. Sun=6
    df["SpendBandSort"] = spend_band_sort(df["TotalPrice"])
    df["SpendBand"] = df["SpendBandSort"].map(lambda i: SPEND_LABELS[i - 1])
    df["PaymentMethod"] = payment_name(df["PaymentType"])
    # DAX calculated columns
    known = df["HouseholdId"] != 0
    seq = (df.loc[known].sort_values(["HouseholdId", "OrderDate", "OrderId"])
           .groupby("HouseholdId").cumcount() + 1)
    df["HouseholdOrderSeq"] = pd.array([pd.NA] * len(df), "Int64")
    df.loc[seq.index, "HouseholdOrderSeq"] = seq.astype("int64")
    df["IsFirstHouseholdOrder"] = np.where(df["HouseholdOrderSeq"].fillna(0) == 1, "Yes", "No")
    last = df["OrderDate"].max()
    second = df.loc[df["HouseholdOrderSeq"] == 2].set_index("HouseholdId")["OrderDate"]
    first = df["HouseholdOrderSeq"] == 1
    sec = df.loc[first, "HouseholdId"].map(second)
    fdate = df.loc[first, "OrderDate"]
    lab = np.where(fdate + pd.Timedelta(days=365) > last, "Not observable",
                   np.where(sec.notna() & (sec <= fdate + pd.Timedelta(days=365)), "Yes", "No"))
    df["RepeatWithin12M"] = None
    df.loc[first, "RepeatWithin12M"] = lab
    return df


def order_lines(orders_df: pd.DataFrame) -> pd.DataFrame:
    df = read_tsv("OrderLines", ["OrderId", "ProductId", "ShipDate", "UnitPrice", "NumUnits", "TotalPrice"])
    df["OrderId"] = to_int(df["OrderId"])
    df["ProductId"] = to_int(df["ProductId"])
    df["NumUnits"] = to_int(df["NumUnits"])
    df["ShipDate"] = to_date(df["ShipDate"])
    df["UnitPrice"] = to_currency(df["UnitPrice"])
    df["TotalPrice"] = to_currency(df["TotalPrice"])
    od = orders_df.set_index("OrderId")["OrderDate"]
    df["ShipDelayDays"] = (df["ShipDate"] - df["OrderId"].map(od)).dt.days.astype("Int64")
    d = df["ShipDelayDays"]
    df["ShipDelayBandSort"] = np.select([d < 0, d <= 3, d <= 7, d <= 14, d <= 30, d <= 60], [7, 1, 2, 3, 4, 5], 6).astype("int64")
    df["ShipDelayBand"] = df["ShipDelayBandSort"].map({1: "0-3 days", 2: "4-7 days", 3: "8-14 days", 4: "15-30 days",
                                                      5: "31-60 days", 6: "61+ days", 7: "Negative"})
    return df


def households() -> pd.DataFrame:
    cust = read_tsv("Customers", ["CustomerId", "HouseholdId", "Gender"])
    cust["CustomerId"] = cust["CustomerId"].astype("int64")
    cust["HouseholdId"] = cust["HouseholdId"].astype("int64")
    members = cust.groupby("HouseholdId").agg(Members=("CustomerId", "size"),
                                              Males=("Gender", lambda g: int((g == "M").sum())),
                                              Females=("Gender", lambda g: int((g == "F").sum())))
    o = read_tsv("Orders", ["OrderId", "CustomerId", "CampaignId", "OrderDate", "State", "ZipCode", "PaymentType", "TotalPrice"])
    o["OrderId"] = o["OrderId"].astype("int64")
    o["CustomerId"] = o["CustomerId"].astype("int64")
    o["CampaignId"] = to_int(o["CampaignId"])
    o["OrderDate"] = to_date(o["OrderDate"])
    o["TotalPrice"] = to_currency(o["TotalPrice"])
    oh = o.merge(cust[["CustomerId", "HouseholdId"]], on="CustomerId", how="inner")
    first_date = oh.groupby("HouseholdId")["OrderDate"].min().rename("FirstOrderDate")
    on_first = oh.join(first_date, on="HouseholdId")
    on_first = on_first[on_first["OrderDate"] == on_first["FirstOrderDate"]]
    pick = on_first.groupby(["HouseholdId", "FirstOrderDate"]).agg(FirstOrderId=("OrderId", "min"),
                                                                  FirstDayOrders=("OrderId", "size")).reset_index()
    attrs = o.set_index("OrderId")[["CampaignId", "State", "ZipCode", "PaymentType", "TotalPrice"]]
    pick = pick.join(attrs, on="FirstOrderId").rename(columns={"State": "FirstState", "ZipCode": "FirstZipCode",
                                                               "PaymentType": "FirstPaymentType", "TotalPrice": "FirstOrderValue"})
    camp = read_tsv("Campaigns", ["CampaignId", "Channel"])
    camp["CampaignId"] = camp["CampaignId"].astype("int64")
    pick["FirstChannel"] = pick["CampaignId"].map(camp.set_index("CampaignId")["Channel"])
    pick = pick.join(members, on="HouseholdId")
    unknown = pd.DataFrame({"HouseholdId": [0]})
    df = pd.concat([unknown, pick], ignore_index=True)
    df["HouseholdId"] = df["HouseholdId"].astype("int64")
    for c in ["FirstOrderId", "FirstDayOrders", "Members", "Males", "Females"]:
        df[c] = df[c].astype("Int64")
    df["FirstOrderValue"] = df["FirstOrderValue"].astype("Int64")
    df["IsKnownHousehold"] = np.where(df["HouseholdId"] == 0, "No", "Yes")
    mem = df["Members"]
    df["HouseholdSizeSort"] = np.where(df["HouseholdId"] == 0, 5, np.where(mem.fillna(0) >= 4, 4, mem.fillna(0))).astype("int64")
    df["HouseholdSize"] = df["HouseholdSizeSort"].map({1: "1 member", 2: "2 members", 3: "3 members", 4: "4+ members", 5: "Unknown"})
    df["FirstChannelGroupSort"] = channel_group_sort(df["FirstChannel"], null_sort=7)
    df["FirstChannelGroup"] = df["FirstChannelGroupSort"].map(lambda i: CHANNEL_GROUPS[i - 1])
    df["FirstSpendBandSort"] = np.where(df["HouseholdId"] == 0, 7, spend_band_sort(df["FirstOrderValue"])).astype("int64")
    df["FirstSpendBand"] = df["FirstSpendBandSort"].map(lambda i: (SPEND_LABELS + ["Unknown"])[i - 1])
    df["FirstPaymentMethod"] = payment_name(df["FirstPaymentType"])
    df["FirstOrderYear"] = df["FirstOrderDate"].dt.year.astype("Int64")
    m = df["FirstOrderDate"].dt.month
    df["StartSeasonSort"] = np.select([m.isna(), m.isin([12, 1, 2]), m <= 5, m <= 8], [5, 1, 2, 3], 4).astype("int64")
    df["StartSeason"] = df["StartSeasonSort"].map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn", 5: "Unknown"})
    df["HasFirstDayTie"] = np.where(df["FirstDayOrders"].fillna(0) > 1, "Yes", "No")
    z = df["FirstZipCode"]
    df["FirstZipKey"] = z.where(z.notna() & z.fillna("").str.fullmatch(r"[0-9]{5}"), None)
    return df.drop(columns=["FirstZipCode", "FirstPaymentType", "CampaignId"])


def zip_census() -> pd.DataFrame:
    cols = ["zcta5", "ZIPName", "County", "Stab", "Latitude", "Longitude", "LandSQMI", "TotPop", "TotHHs", "MedianAge",
            "MedianHHInc", "AvgHHInc", "pctBachelorsormore", "pctPoor", "pctNumHHPubAssist", "pctOwnerOcc",
            "pctRenterOcc", "pctAge65_74", "pctAge75_84", "pctFamHHs"]
    df = read_tsv("ZipCensus", cols)
    df["Latitude"] = pd.to_numeric(_nullify(df["Latitude"]))
    df["Longitude"] = pd.to_numeric(_nullify(df["Longitude"]))
    for c in ["TotPop", "TotHHs"]:
        df[c] = to_int(df[c])
    for (t, c) in CURRENCY:
        if t == "ZipCensus":
            df[c] = to_currency(df[c])
    inc = df["MedianHHInc"].astype("float64") / SCALE
    df["IncomeBandSort"] = np.select([inc.isna() | (inc <= 0), inc < 40000, inc < 60000, inc < 80000, inc < 100000],
                                     [6, 1, 2, 3, 4], 5).astype("int64")
    df["IncomeBand"] = df["IncomeBandSort"].map({1: "Under $40K", 2: "$40K-60K", 3: "$60K-80K", 4: "$80K-100K", 5: "$100K+", 6: "Unknown"})
    return df


def subscribers() -> pd.DataFrame:
    df = read_tsv("Subscribers", ["RatePlan", "MonthlyFee", "Market", "Channel", "StartDate", "StopDate", "StopType", "Tenure", "IsActive"])
    df["MonthlyFee"] = to_currency(df["MonthlyFee"])
    df["StartDate"] = to_date(df["StartDate"])
    df["StopDate"] = to_date(df["StopDate"])
    df["Tenure"] = to_int(df["Tenure"])
    df["IsActive"] = to_int(df["IsActive"])
    df["StopTypeName"] = df["StopType"].map({"V": "Voluntary", "I": "Involuntary", "M": "Migration"}).fillna("Active")
    # 144 rows have no StartDate/Tenure: scope "No" and band "Invalid" (fix M3, Phase 2)
    nullrow = df["Tenure"].isna() | df["StartDate"].isna()
    trunc = np.where(df["Market"] == "Smallville", np.datetime64("2004-10-27"), np.datetime64("2004-01-01"))
    scope = np.where((df["Tenure"].fillna(-1) >= 0) & (df["StartDate"].values >= trunc) & ~nullrow, "Yes", "No")
    df["InSurvivalScope"] = scope
    t = df["Tenure"].fillna(-1)
    df["TenureBandSort"] = np.select([t < 0, t <= 30, t <= 90, t <= 180, t <= 365, t <= 730], [7, 1, 2, 3, 4, 5], 6).astype("int64")
    df["TenureBand"] = df["TenureBandSort"].map({1: "0-30 days", 2: "31-90 days", 3: "91-180 days", 4: "181-365 days",
                                                5: "1-2 years", 6: "2+ years", 7: "Invalid"})
    df["RatePlanSort"] = df["RatePlan"].map({"Bottom": 1, "Middle": 2}).fillna(3).astype("int64")
    for c in ["RatePlan", "Market", "Channel", "StopType", "StopTypeName", "InSurvivalScope", "TenureBand"]:
        df[c] = df[c].astype("category")
    return df


def helper_tables() -> dict[str, pd.DataFrame]:
    cut = pd.DataFrame({"Cutoff Date": pd.to_datetime([f"{y}-01-01" for y in range(2010, 2017)])})
    cut["Cutoff Label"] = cut["Cutoff Date"].dt.strftime("%Y-%m-%d")
    cut["Cutoff Sort"] = cut["Cutoff Date"].dt.year
    ry = pd.DataFrame({"Years Before Cutoff": range(1, 8)})
    ry["Relative Year"] = ry["Years Before Cutoff"].map(lambda n: "Year 7+" if n == 7 else f"Year {n}")
    ry["Trend X"] = 8 - ry["Years Before Cutoff"]
    td = pd.DataFrame({"Tenure Day": range(0, 1096)})
    td["Tenure Month"] = td["Tenure Day"] // 30
    t = td["Tenure Day"]
    td["Tenure Window Sort"] = np.select([t <= 30, t <= 90, t <= 180, t <= 365, t <= 730], [1, 2, 3, 4, 5], 6)
    td["Tenure Window"] = td["Tenure Window Sort"].map({1: "0-30 days", 2: "31-90 days", 3: "91-180 days",
                                                      4: "181-365 days", 5: "1-2 years", 6: "2+ years"})
    return {"Cutoff Date": cut, "Relative Year": ry, "Tenure Days": td}


TABLE_FUNCS = ["Calendar", "Campaigns", "Products", "Customers", "Orders", "OrderLines", "Households", "ZipCensus", "Subscribers"]


def build_model(verbose: bool = True) -> dict[str, pd.DataFrame]:
    m = {}
    m["Calendar"] = calendar()
    m["Campaigns"] = campaigns()
    m["Products"] = products()
    m["Customers"] = customers()
    m["Orders"] = orders()
    m["OrderLines"] = order_lines(m["Orders"])
    m["Households"] = households()
    m["ZipCensus"] = zip_census()
    m["Subscribers"] = subscribers()
    m.update(helper_tables())
    if verbose:
        for k, v in m.items():
            print(f"{k:<14}{len(v):>10,} rows {v.shape[1]:>4} cols")
    return m


def load_model(rebuild: bool = False, verbose: bool = True) -> dict[str, pd.DataFrame]:
    CACHE.mkdir(exist_ok=True)
    names = TABLE_FUNCS + ["Cutoff Date", "Relative Year", "Tenure Days"]
    paths = {n: CACHE / f"{n.replace(' ', '_')}.parquet" for n in names}
    if not rebuild and all(p.exists() for p in paths.values()):
        return {n: pd.read_parquet(p) for n, p in paths.items()}
    m = build_model(verbose)
    for n, df in m.items():
        df.to_parquet(paths[n], index=False)
    return m


if __name__ == "__main__":
    load_model(rebuild=True)
