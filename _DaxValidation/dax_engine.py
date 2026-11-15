"""Python re-implementation of every DAX measure in PBIReport (_Measures table).

The engine emulates the parts of DAX evaluation the measures rely on:
  * filter context: per-column filters, CALCULATE replacement semantics, REMOVEFILTERS / ALL / ALLSELECTED,
    multi-column table filters, KEEP-style intersection of filters on different columns of one table;
  * relationships: single-direction many-to-one propagation along active relationships, including the
    blank member for keys that do not exist on the one side (orphans pass only if the blank member survives);
  * a marked date table: a filter on 'Calendar'[Date] replaces every other Calendar filter;
  * BLANK semantics: aggregates over no rows are BLANK, DIVIDE returns BLANK on zero/blank denominators,
    BLANK +/- x, comparisons treat BLANK as 0;
  * Fixed Decimal (Currency): values held as int64 ten-thousandths; currency / integer, AVERAGE and
    STDEV of currency round to 4 dp half away from zero; currency / currency is a double;
  * time intelligence: SAMEPERIODLASTYEAR (DATEADD -1 year, end-of-month extension), DATESYTD,
    DATESINPERIOD (-12 months), DATESBETWEEN, EDATE;
  * FORMAT for the patterns used by the narrative and helper measures.

Usage:
    from pipeline import load_model
    from dax_engine import Engine
    eng = Engine(load_model())
    eng.evaluate("Revenue", {("Calendar", "Year"): 2014})
"""
from __future__ import annotations

import calendar as _cal
import datetime as dt
import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

import numpy as np
import pandas as pd

SCALE = 10_000
Q4 = Decimal("0.0001")


class DaxError(Exception):
    """Raised where the DAX engine raises an error (e.g. STDEV.S over one row)."""


# ======================================================================== value helpers
def cur(scaled_sum) -> Decimal:
    return (Decimal(int(scaled_sum)) / SCALE).quantize(Q4)


def round4(x: Decimal) -> Decimal:
    return x.quantize(Q4, rounding=ROUND_HALF_UP)  # half away from zero for Decimal


def is_blank(x) -> bool:
    return x is None


def num(x):
    """Numeric view for comparisons (BLANK = 0)."""
    if x is None:
        return 0
    if isinstance(x, (pd.Timestamp, dt.date)):
        return pd.Timestamp(x).value
    return x


def divide(a, b):
    """DIVIDE(a, b): BLANK if b is blank/0 or a blank. Currency / integer stays currency (rounded)."""
    if a is None or b is None or b == 0:
        return None
    if isinstance(a, Decimal) and isinstance(b, int):
        return round4(a / Decimal(b))
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return float(a) / float(b)
    return float(a) / float(b)


def sub(a, b):
    if a is None and b is None:
        return None
    if isinstance(a, Decimal) or isinstance(b, Decimal):
        return (a if a is not None else Decimal(0)) - (b if b is not None else Decimal(0))
    return (a or 0) - (b or 0)


def cur_avg(scaled: np.ndarray):
    """AVERAGE over a currency column: currency rounded half away from zero."""
    if len(scaled) == 0:
        return None
    return round4(Decimal(int(scaled.sum())) / SCALE / Decimal(len(scaled)))


def fmt(value, pattern: str) -> str:
    """DAX FORMAT for the patterns used in this model. FORMAT(BLANK, ...) = ''."""
    if value is None:
        return ""
    if pattern == "d mmm yyyy":
        t = pd.Timestamp(value)
        return f"{t.day} {t.strftime('%b')} {t.year}"
    d = Decimal(str(value)) if not isinstance(value, Decimal) else value
    pct = pattern.endswith("%")
    if pct:
        d = d * 100
    decimals = len(pattern.split(".")[1].rstrip("%")) if "." in pattern else 0
    q = Decimal(1).scaleb(-decimals)
    d = d.quantize(q, rounding=ROUND_HALF_UP)
    neg = d < 0
    d = abs(d)
    s = f"{d:,.{decimals}f}" if "," in pattern else f"{d:.{decimals}f}"
    if pattern.startswith("$"):
        s = "$" + s
    if pct:
        s += "%"
    return ("-" + s) if neg else s


# ======================================================================== filter context
class Spec:
    """A filter on one column (or a tuple of columns of one table)."""
    __slots__ = ("kind", "values", "fn", "name", "blank_ok")

    def __init__(self, kind, values=None, fn=None, name=None, blank_ok=False):
        self.kind, self.values, self.fn, self.name, self.blank_ok = kind, values, fn, name, blank_ok

    @staticmethod
    def isin(values) -> "Spec":
        vals = frozenset(values)
        return Spec("in", vals, name=("in", vals), blank_ok=None in vals)

    @staticmethod
    def pred(name: str, fn: Callable, blank_ok: bool = False) -> "Spec":
        return Spec("pred", fn=fn, name=("pred", name), blank_ok=blank_ok)

    def key(self):
        return self.name


class Ctx:
    """Immutable filter context: {(table, column or tuple-of-columns): Spec}."""
    __slots__ = ("f", "_h")

    def __init__(self, f: dict | None = None):
        self.f = dict(f or {})
        self._h = None

    def __hash__(self):
        if self._h is None:
            self._h = hash(frozenset((k, v.key()) for k, v in self.f.items()))
        return self._h

    def __eq__(self, other):
        return isinstance(other, Ctx) and hash(self) == hash(other) and \
            {k: v.key() for k, v in self.f.items()} == {k: v.key() for k, v in other.f.items()}

    def tables(self):
        return {k[0] for k in self.f}

    def _without_cols(self, table, cols):
        cols = set(cols)
        out = {}
        for (t, c), s in self.f.items():
            cs = set(c) if isinstance(c, tuple) else {c}
            if t == table and cs & cols:
                continue
            out[(t, c)] = s
        return out

    def set(self, table, col, spec: Spec) -> "Ctx":
        cols = col if isinstance(col, tuple) else (col,)
        f = self._without_cols(table, cols)
        f[(table, col)] = spec
        return Ctx(f)

    def eq(self, table, col, *values) -> "Ctx":
        return self.set(table, col, Spec.isin(values))

    def remove_table(self, table) -> "Ctx":
        return Ctx({k: v for k, v in self.f.items() if k[0] != table})

    def remove_cols(self, table, cols) -> "Ctx":
        return Ctx(self._without_cols(table, cols))

    def set_dates(self, dates) -> "Ctx":
        """Filter on the marked date table's Date column: replaces every Calendar filter."""
        return self.remove_table("Calendar").set("Calendar", "Date", Spec.isin(pd.DatetimeIndex(dates)))

    def only(self, table):
        return {k: v for k, v in self.f.items() if k[0] == table}


# ======================================================================== engine
RELATIONSHIPS = [  # active relationships: (many table, fk, one table, pk)
    ("Orders", "CustomerId", "Customers", "CustomerId"),
    ("Customers", "HouseholdId", "Households", "HouseholdId"),
    ("Orders", "OrderDate", "Calendar", "Date"),
    ("Orders", "ZipKey", "ZipCensus", "zcta5"),
    ("Orders", "CampaignId", "Campaigns", "CampaignId"),
    ("OrderLines", "OrderId", "Orders", "OrderId"),
    ("OrderLines", "ProductId", "Products", "ProductId"),
    ("Subscribers", "StartDate", "Calendar", "Date"),
]


class Engine:
    def __init__(self, tables: dict[str, pd.DataFrame]):
        self.t = tables
        self.up = {}
        for many, fk, one, pk in RELATIONSHIPS:
            self.up.setdefault(many, []).append((fk, one, pk))
        self._mask_cache: dict = {}
        self._cache: dict = {}
        self.cal_dates = pd.DatetimeIndex(self.t["Calendar"]["Date"])
        self.last_data = self.t["Orders"]["OrderDate"].max()
        self._orphans = {}
        for many, fk, one, pk in RELATIONSHIPS:
            keys = self.t[one][pk]
            self._orphans[(many, fk)] = ~self.t[many][fk].isin(set(keys.dropna())).to_numpy() | self.t[many][fk].isna().to_numpy()
        self.measures = MEASURES

    # ------------------------------------------------------------ filtering
    def touched(self, table, ctx: Ctx) -> bool:
        if table in ctx.tables():
            return True
        return any(self.touched(one, ctx) for _, one, _ in self.up.get(table, []))

    def blank_ok(self, table, ctx: Ctx) -> bool:
        if any(not s.blank_ok for s in ctx.only(table).values()):
            return False
        return all(self.blank_ok(one, ctx) for _, one, _ in self.up.get(table, []) if self.touched(one, ctx))

    def mask(self, table, ctx: Ctx) -> np.ndarray:
        sub_ctx = Ctx({k: v for k, v in ctx.f.items() if self._relevant(table, k[0])})
        key = (table, sub_ctx)
        if key in self._mask_cache:
            return self._mask_cache[key]
        df = self.t[table]
        m = np.ones(len(df), dtype=bool)
        for (t, c), s in ctx.only(table).items():
            if isinstance(c, tuple):
                m &= np.asarray(s.fn(df), dtype=bool)
            elif s.kind == "in":
                col = df[c]
                vals = [v for v in s.values if v is not None]
                mm = col.isin(vals).to_numpy()
                if s.blank_ok:
                    mm |= col.isna().to_numpy()
                m &= mm
            else:
                m &= np.asarray(s.fn(df[c]), dtype=bool)
        for fk, one, pk in self.up.get(table, []):
            if not self.touched(one, ctx):
                continue
            om = self.mask(one, ctx)
            allowed = self.t[one][pk][om].dropna()
            mm = df[fk].isin(allowed).to_numpy()
            if self.blank_ok(one, ctx):
                mm |= self._orphans[(table, fk)]
            m &= mm
        if len(self._mask_cache) > 4000:
            self._mask_cache.clear()
        self._mask_cache[key] = m
        return m

    def _relevant(self, table, other) -> bool:
        if table == other:
            return True
        return any(self._relevant(one, other) for _, one, _ in self.up.get(table, []))

    def rows(self, table, ctx: Ctx) -> pd.DataFrame:
        return self.t[table][self.mask(table, ctx)]

    def col(self, table, column, ctx: Ctx) -> pd.Series:
        return self.t[table][column][self.mask(table, ctx)]

    def selectedvalue(self, table, column, ctx: Ctx, default=None):
        v = self.col(table, column, ctx).dropna().unique()
        nulls = self.col(table, column, ctx).isna().any()
        if len(v) == 1 and not nulls:
            x = v[0]
            return int(x) if isinstance(x, (np.integer,)) else (pd.Timestamp(x) if isinstance(x, np.datetime64) else x)
        return default

    # ------------------------------------------------------------ date functions
    def dates_between(self, start, end) -> pd.DatetimeIndex:
        d = self.cal_dates
        if start is not None:
            d = d[d >= pd.Timestamp(start)]
        if end is not None:
            d = d[d <= pd.Timestamp(end)]
        return d

    @staticmethod
    def edate(d: pd.Timestamp, months: int) -> pd.Timestamp:
        y, m = divmod(d.month - 1 + months, 12)
        y += d.year
        m += 1
        return pd.Timestamp(y, m, min(d.day, _cal.monthrange(y, m)[1]))

    def sameperiodlastyear(self, dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
        out = set()
        for d in dates:
            y = d.year - 1
            last_src = _cal.monthrange(d.year, d.month)[1]
            last_tgt = _cal.monthrange(y, d.month)[1]
            nd = pd.Timestamp(y, d.month, min(d.day, last_tgt))
            out.add(nd)
            if d.day == last_src and nd.day < last_tgt:  # end-of-month extension
                for k in range(nd.day + 1, last_tgt + 1):
                    out.add(pd.Timestamp(y, d.month, k))
        idx = pd.DatetimeIndex(sorted(out))
        return idx[idx.isin(self.cal_dates)]

    def datesytd(self, ctx: Ctx) -> pd.DatetimeIndex:
        cd = self.col("Calendar", "Date", ctx)
        if len(cd) == 0:
            return pd.DatetimeIndex([])
        last = cd.max()
        return self.dates_between(pd.Timestamp(last.year, 1, 1), last)

    def datesinperiod_months(self, end, months: int) -> pd.DatetimeIndex:
        if end is None:
            return pd.DatetimeIndex([])
        start = self.edate(pd.Timestamp(end), months) + pd.Timedelta(days=1)
        return self.dates_between(start, end)

    # ------------------------------------------------------------ evaluation
    def m(self, name: str, ctx: Ctx):
        key = (name, ctx)
        if key in self._cache:
            v = self._cache[key]
            if isinstance(v, DaxError):
                raise v
            return v
        try:
            v = MEASURES[name](self, ctx)
        except DaxError as e:
            self._cache[key] = e
            raise
        if isinstance(v, (np.integer,)):
            v = int(v)
        elif isinstance(v, (np.floating,)):
            v = float(v)
        if isinstance(v, float) and math.isnan(v):
            v = None
        self._cache[key] = v
        return v

    def evaluate(self, name: str, filters: dict | Ctx | None = None):
        ctx = filters if isinstance(filters, Ctx) else Ctx({k: Spec.isin(v if isinstance(v, (list, tuple, set)) else [v])
                                                            for k, v in (filters or {}).items()})
        try:
            return self.m(name, ctx)
        except DaxError:
            return DaxError

    def clear(self):
        self._cache.clear()
        self._mask_cache.clear()


# ======================================================================== measure definitions
MEASURES: dict[str, Callable[[Engine, Ctx], Any]] = {}


def measure(name):
    def deco(fn):
        MEASURES[name] = fn
        return fn
    return deco


NOT0 = lambda name: Spec.pred(f"{name}<>0", lambda s: (s != 0).fillna(True).to_numpy())  # BLANK <> 0 is FALSE in DAX
NOT0 = lambda name: Spec.pred(f"{name}<>0", lambda s: (s.fillna(0) != 0).to_numpy())
YES = Spec.isin(["Yes"])


def count_rows(e: Engine, table, ctx):
    n = int(e.mask(table, ctx).sum())
    return n if n else None


def distinct(e: Engine, table, col, ctx, nonblank=False):
    s = e.col(table, col, ctx)
    if len(s) == 0:
        return None
    n = s.nunique(dropna=True) + (0 if nonblank or not s.isna().any() else 1)
    return n if n else None


def sum_cur(e: Engine, table, col, ctx):
    s = e.col(table, col, ctx)
    if len(s) == 0 or s.isna().all():
        return None
    return cur(s.dropna().astype("int64").sum())


def sum_int(e: Engine, table, col, ctx):
    s = e.col(table, col, ctx)
    if len(s) == 0 or s.isna().all():
        return None
    return int(s.dropna().astype("int64").sum())


def hh_not0(ctx):
    return ctx.set("Orders", "HouseholdId", NOT0("hh"))


def date_guard(e: Engine, ctx) -> bool:
    cd = e.col("Calendar", "Date", ctx)
    mn = cd.min() if len(cd) else None
    return num(mn) <= num(e.m("Last Data Date", ctx))


# ---------------------------------------------------------------- 00 Base
@measure("Revenue")
def _(e, c): return sum_cur(e, "Orders", "TotalPrice", c)
@measure("Orders")
def _(e, c): return count_rows(e, "Orders", c)
@measure("Order Lines")
def _(e, c): return count_rows(e, "OrderLines", c)
@measure("Units")
def _(e, c): return sum_int(e, "Orders", "NumUnits", c)
@measure("Line Revenue")
def _(e, c): return sum_cur(e, "OrderLines", "TotalPrice", c)
@measure("Customers")
def _(e, c): return distinct(e, "Orders", "CustomerId", c.set("Orders", "CustomerId", NOT0("cust")))
@measure("Households")
def _(e, c): return distinct(e, "Orders", "HouseholdId", hh_not0(c))
@measure("First Order Date")
def _(e, c):
    s = e.col("Orders", "OrderDate", c)
    return s.min() if len(s) else None
@measure("Last Order Date")
def _(e, c):
    s = e.col("Orders", "OrderDate", c)
    return s.max() if len(s) else None
@measure("Last Data Date")
def _(e, c): return e.last_data
@measure("Selected Cutoff")
def _(e, c): return e.selectedvalue("Cutoff Date", "Cutoff Date", c, pd.Timestamp(2016, 1, 1))


# ---------------------------------------------------------------- 02 Performance
def _py(e, c, inner):
    last = e.m("Last Data Date", c)
    dates = pd.DatetimeIndex(e.col("Calendar", "Date", c).unique())
    dates = dates[dates <= last]
    if not date_guard(e, c):
        return None
    return e.m(inner, c.set_dates(e.sameperiodlastyear(dates)))


@measure("Revenue PY")
def _(e, c): return _py(e, c, "Revenue")
@measure("Orders PY")
def _(e, c): return _py(e, c, "Orders")
@measure("Revenue YoY %")
def _(e, c):
    py = e.m("Revenue PY", c)
    return divide(sub(e.m("Revenue", c), py), py)
@measure("Orders YoY %")
def _(e, c):
    py = e.m("Orders PY", c)
    return divide(sub(e.m("Orders", c), py), py)
@measure("Average Order Value")
def _(e, c): return divide(e.m("Revenue", c), e.m("Orders", c))
@measure("Units per Order")
def _(e, c): return divide(e.m("Units", c), e.m("Orders", c))
@measure("Average Unit Price")
def _(e, c): return divide(e.m("Revenue", c), e.m("Units", c))
@measure("Revenue YTD")
def _(e, c):
    if not date_guard(e, c):
        return None
    return e.m("Revenue", c.set_dates(e.datesytd(c)))
@measure("Revenue Rolling 12M")
def _(e, c):
    last = e.m("Last Data Date", c)
    cd = e.col("Calendar", "Date", c)
    mx = cd.max() if len(cd) else None
    end = None if mx is None else min(mx, last)
    if not date_guard(e, c):
        return None
    return e.m("Revenue", c.set_dates(e.datesinperiod_months(end, -12)))


# ---------------------------------------------------------------- 03 Customers
@measure("New Households")
def _(e, c): return e.m("Households", c.set("Orders", "IsFirstHouseholdOrder", YES))
@measure("Returning Households")
def _(e, c): return sub(e.m("Households", c), e.m("New Households", c))
@measure("Repeat Households")
def _(e, c):
    o = e.rows("Orders", c)
    vc = o["HouseholdId"].value_counts()
    vc = vc[vc.index != 0]
    if len(o) == 0:
        return None
    n = int((vc >= 2).sum())
    return n if n else None
@measure("Repeat Household Rate")
def _(e, c): return divide(e.m("Repeat Households", c), e.m("Households", c))
@measure("Repeat Within 12M Rate")
def _(e, c):
    yes = e.m("Households", c.set("Orders", "RepeatWithin12M", Spec.isin(["Yes"])))
    obs = e.m("Households", c.set("Orders", "RepeatWithin12M", Spec.isin(["Yes", "No"])))
    return divide(yes, obs)
@measure("Orders per Household")
def _(e, c): return divide(e.m("Orders", hh_not0(c)), e.m("Households", c))
@measure("Revenue per Household")
def _(e, c): return divide(e.m("Revenue", hh_not0(c)), e.m("Households", c))
@measure("Customers per Household")
def _(e, c): return divide(e.m("Customers", c), e.m("Households", c))
@measure("Multi-member Household Share")
def _(e, c):
    f = Spec.pred("members>=2", lambda s: (s.fillna(0) >= 2).to_numpy())
    return divide(e.m("Households", c.set("Households", "Members", f)), e.m("Households", c))
for _g, _n in [("Male", "Male Share"), ("Female", "Female Share"), ("Unknown", "Unknown Gender Share")]:
    MEASURES[_n] = (lambda g: lambda e, c: divide(e.m("Customers", c.eq("Customers", "Gender", g)), e.m("Customers", c)))(_g)
@measure("Active Households 12M")
def _(e, c):
    cut = e.m("Selected Cutoff", c)
    return e.m("Households", c.set_dates(e.dates_between(e.edate(cut, -12), cut - pd.Timedelta(days=1))))
@measure("Average Recency Days")
def _(e, c):
    cut = e.m("Selected Cutoff", c)
    cc = hh_not0(c.set_dates(e.dates_between(None, cut - pd.Timedelta(days=1))))
    o = e.rows("Orders", cc)
    if len(o) == 0:
        return None
    last = o.groupby("HouseholdId")["OrderDate"].max()
    return float(((cut - last).dt.days).mean())


# ---------------------------------------------------------------- 04 Acquisition
@measure("First-Order Revenue")
def _(e, c): return e.m("Revenue", c.set("Orders", "IsFirstHouseholdOrder", YES))
@measure("First-Order AOV")
def _(e, c): return divide(e.m("First-Order Revenue", c), e.m("New Households", c))
@measure("Channel Revenue Share")
def _(e, c): return divide(e.m("Revenue", c), e.m("Revenue", c.remove_table("Campaigns")))
@measure("Payment Mix %")
def _(e, c): return divide(e.m("Orders", c), e.m("Orders", c.remove_cols("Orders", ["PaymentMethod", "PaymentType"])))
@measure("Discounted Order Share")
def _(e, c): return divide(e.m("Orders", c.set("Campaigns", "HasDiscount", YES)), e.m("Orders", c))
@measure("Free-Shipping Order Share")
def _(e, c): return divide(e.m("Orders", c.set("Campaigns", "FreeShippingFlag", YES)), e.m("Orders", c))
@measure("Households with First-Day Ties")
def _(e, c): return e.m("Households", c.set("Households", "HasFirstDayTie", YES))


# ---------------------------------------------------------------- 05 Basket
@measure("Lines per Order")
def _(e, c): return divide(e.m("Order Lines", c), e.m("Orders", c))
@measure("Distinct Products per Order")
def _(e, c):
    ol = e.rows("OrderLines", c)
    if len(ol) == 0:
        return None
    return divide(int(len(ol[["OrderId", "ProductId"]].drop_duplicates())), int(ol["OrderId"].nunique()))
@measure("Product Group Revenue Share")
def _(e, c): return divide(e.m("Line Revenue", c), e.m("Line Revenue", c.remove_table("Products")))
@measure("Orders Containing Products")
def _(e, c): return distinct(e, "OrderLines", "OrderId", c)
@measure("Multi-group Household Share")
def _(e, c):
    o = e.rows("Orders", c)
    hh = set(o.loc[o["HouseholdId"] != 0, "HouseholdId"])
    ol = e.rows("OrderLines", c)
    if not hh:
        multi = None
    else:
        hh_of = e.t["Orders"].set_index("OrderId")["HouseholdId"]
        grp = e.t["Products"].set_index("ProductId")["GroupName"]
        x = pd.DataFrame({"hh": ol["OrderId"].map(hh_of).to_numpy(), "g": ol["ProductId"].map(grp).to_numpy()})
        x = x[x["hh"].isin(hh)]
        k = x.groupby("hh")["g"].nunique()
        multi = int((k >= 2).sum()) or None
    return divide(multi, e.m("Households", c))
@measure("Orders over $200")
def _(e, c): return e.m("Orders", c.set("Orders", "TotalPrice", Spec.pred("tp>200", lambda s: (s.fillna(0) > 200 * SCALE).to_numpy())))
@measure("Zero-Value Order Share")
def _(e, c):
    z = e.m("Orders", c.set("Orders", "TotalPrice", Spec.pred("tp<=0", lambda s: (s.fillna(0) <= 0).to_numpy(), blank_ok=True)))
    return divide(z, e.m("Orders", c))
@measure("Average Ship Delay Days")
def _(e, c):
    s = e.col("OrderLines", "ShipDelayDays", c).dropna()
    return float(s.astype("int64").mean()) if len(s) else None
@measure("Ship Delay over 7 Days Order Share")
def _(e, c):
    num_ = distinct(e, "OrderLines", "OrderId", c.set("OrderLines", "ShipDelayDays", Spec.pred("sd>7", lambda s: (s.fillna(0) > 7).to_numpy())))
    return divide(num_, distinct(e, "OrderLines", "OrderId", c))
@measure("Max Ship Delay Days")
def _(e, c):
    s = e.col("OrderLines", "ShipDelayDays", c).dropna()
    return int(s.max()) if len(s) else None


# ---------------------------------------------------------------- 06 Timing
POS = lambda c: c.set("Orders", "TotalPrice", Spec.pred("tp>0", lambda s: (s.fillna(0) > 0).to_numpy())) \
                 .set("Orders", "NumUnits", Spec.pred("nu>0", lambda s: (s.fillna(0) > 0).to_numpy()))


def _wk(e, c, inner):
    return divide(e.m(inner, POS(c.set("Orders", "IsWeekend", YES))), e.m(inner, POS(c)))


@measure("Weekend Order Share")
def _(e, c): return _wk(e, c, "Orders")
@measure("Weekend Unit Share")
def _(e, c): return _wk(e, c, "Units")
@measure("Weekend Revenue Share")
def _(e, c): return _wk(e, c, "Revenue")
@measure("Weekend Shopper Score")
def _(e, c):
    o, u, d = e.m("Weekend Order Share", c), e.m("Weekend Unit Share", c), e.m("Weekend Revenue Share", c)
    if o is None:
        return None
    if o == 1 or u == 1 or d == 1:
        return 1
    terms = [divide(o, sub(1, o)), divide(u, sub(1, u)), divide(d, sub(1, d))]
    if any(t is None for t in terms):
        return None
    return terms[0] * terms[1] * terms[2]
@measure("Holiday-Window Order Share")
def _(e, c): return divide(e.m("Orders", c.set("Calendar", "IsHolidayWindow", YES)), e.m("Orders", c))
@measure("Seasonality Index")
def _(e, c):
    base = c.remove_cols("Calendar", ["MonthAbbr", "Month"])
    combos = e.rows("Calendar", base)[["MonthAbbr", "Month"]].drop_duplicates()
    vals = []
    for _, r in combos.iterrows():
        v = e.m("Revenue", base.eq("Calendar", "MonthAbbr", r["MonthAbbr"]).eq("Calendar", "Month", int(r["Month"])))
        if v is not None:
            vals.append(v)
    avg = round4(sum(vals) / Decimal(len(vals))) if vals else None
    return divide(e.m("Revenue", c), avg)


# ---------------------------------------------------------------- 07 Geography
@measure("Valid ZIP Rate")
def _(e, c): return divide(e.m("Orders", c.set("Orders", "IsValidZip", YES)), e.m("Orders", c))
@measure("Census Match Rate")
def _(e, c):
    o = e.rows("Orders", c)
    matched = int(o["ZipKey"].isin(set(e.t["ZipCensus"]["zcta5"])).sum()) or None
    return divide(matched, e.m("Orders", c.set("Orders", "IsValidZip", YES)))
@measure("Active ZIPs")
def _(e, c): return distinct(e, "Orders", "ZipKey", c, nonblank=True)
@measure("States Active")
def _(e, c): return distinct(e, "Orders", "State", c, nonblank=True)
@measure("Households per 10k Population")
def _(e, c):
    o = e.rows("Orders", c)
    zc = e.t["ZipCensus"].set_index("zcta5")["TotPop"]
    pairs = pd.DataFrame({"z": o["ZipKey"].where(o["ZipKey"].isin(zc.index), None)}).drop_duplicates()
    pop = pairs["z"].dropna().map(zc).dropna().astype("int64").sum() if len(pairs) else None
    pop = int(pop) if pop else None
    hh = e.m("Households", c.set("Orders", "ZipKey", Spec.pred("zip nonblank", lambda s: s.notna().to_numpy())))
    r = divide(hh, pop)
    return None if r is None else r * 10000


def _nb_avg(e, c, column):
    o = e.rows("Orders", c)
    zc = e.t["ZipCensus"].set_index("zcta5")[column]
    x = pd.DataFrame({"hh": o["HouseholdId"].to_numpy(), "z": o["ZipKey"].where(o["ZipKey"].isin(zc.index), None).to_numpy()})
    x["v"] = x["z"].map(zc)
    x = x.drop_duplicates(["hh", "z"])
    x = x[(x["hh"] != 0) & x["v"].notna()]
    return cur_avg(x["v"].astype("int64").to_numpy())


@measure("Average Neighbourhood Income")
def _(e, c): return _nb_avg(e, c, "MedianHHInc")
@measure("Average Neighbourhood Bachelors Share")
def _(e, c): return _nb_avg(e, c, "pctBachelorsormore")


# ---------------------------------------------------------------- 08 Trend
def _ry_range(e, c, n):
    cut = e.m("Selected Cutoff", c)
    cy = cut.year
    frm = pd.Timestamp(1900, 1, 1) if n >= 7 else pd.Timestamp(cy - n, 1, 1)
    to = min(pd.Timestamp(cy - n, 12, 31), cut - pd.Timedelta(days=1))
    return e.dates_between(frm, to)


@measure("ZIP Households (Relative Year)")
def _(e, c):
    n = e.selectedvalue("Relative Year", "Years Before Cutoff", c)
    if n is None:
        return None
    cc = c.set_dates(_ry_range(e, c, n)).set("Orders", "IsValidZip", YES)
    return e.m("Households", cc)


def _ry_points(e, c):
    base = c.remove_table("Relative Year")
    pts = []
    for _, r in e.t["Relative Year"].iterrows():
        rc = base.eq("Relative Year", "Years Before Cutoff", int(r["Years Before Cutoff"])) \
                 .eq("Relative Year", "Relative Year", r["Relative Year"]).eq("Relative Year", "Trend X", int(r["Trend X"]))
        v = e.m("ZIP Households (Relative Year)", rc)
        pts.append((int(r["Years Before Cutoff"]), int(r["Trend X"]), v if v is not None else 0))
    return pts


@measure("ZIP Slope")
def _(e, c):
    pts = _ry_points(e, c)
    n = len(pts)
    sx = sum(p[1] for p in pts); sy = sum(p[2] for p in pts)
    sxx = sum(p[1] * p[1] for p in pts); sxy = sum(p[1] * p[2] for p in pts)
    if not sy > 0:
        return None
    return divide(n * sxy - sx * sy, n * sxx - sx * sx)


def _y_k(e, c, k):
    v = e.m("ZIP Households (Relative Year)", c.eq("Relative Year", "Years Before Cutoff", k))
    return v


@measure("Year 1/2 Growth")
def _(e, c): return divide(_y_k(e, c, 1), _y_k(e, c, 2))
@measure("Year 1 Index")
def _(e, c):
    pts = _ry_points(e, c)
    y1 = sum(p[2] for p in pts if p[0] == 1)
    total = sum(p[2] for p in pts)
    if total == 0:
        return 1
    return divide(y1, total / 7)
@measure("Years of Declining Sales")
def _(e, c):
    y = [None] + [(_y_k(e, c, k) or 0) for k in range(1, 8)]
    for k in range(1, 7):
        if y[k] >= y[k + 1]:
            return k - 1
    return 6
@measure("Declining ZIPs")
def _(e, c):
    zips = e.col("Orders", "ZipKey", c).dropna().unique()
    if len(zips) == 0:
        return None
    counts = {}
    for k in range(1, 8):
        rc = c.eq("Relative Year", "Years Before Cutoff", k)
        n = e.selectedvalue("Relative Year", "Years Before Cutoff", rc)
        if n is None:
            counts[k] = pd.Series(dtype="int64")
            continue
        cc = hh_not0(rc.set_dates(_ry_range(e, rc, n)).set("Orders", "IsValidZip", YES))
        o = e.rows("Orders", cc)
        counts[k] = o.groupby("ZipKey")["HouseholdId"].nunique()
    tab = pd.DataFrame({k: counts[k] for k in range(1, 8)}).reindex(zips).fillna(0)
    decl = np.full(len(tab), 6)
    done = np.zeros(len(tab), dtype=bool)
    for k in range(1, 7):
        hit = (tab[k] >= tab[k + 1]).to_numpy() & ~done
        decl[hit] = k - 1
        done |= hit
    n = int((decl >= 1).sum())
    return n if n else None


# ---------------------------------------------------------------- 09 Survival
@measure("Subscribers")
def _(e, c): return count_rows(e, "Subscribers", c)
@measure("Active Subscribers")
def _(e, c): return e.m("Subscribers", c.eq("Subscribers", "IsActive", 1))
@measure("Stopped Subscribers")
def _(e, c): return e.m("Subscribers", c.eq("Subscribers", "IsActive", 0))
@measure("Stop Rate")
def _(e, c): return divide(e.m("Stopped Subscribers", c), e.m("Subscribers", c))
for _st in ["Voluntary", "Involuntary", "Migration"]:
    MEASURES[f"{_st} Stop Share"] = (lambda st: lambda e, c: divide(
        e.m("Subscribers", c.eq("Subscribers", "StopTypeName", st)), e.m("Stopped Subscribers", c)))(_st)
@measure("Average Tenure Days")
def _(e, c):
    s = e.col("Subscribers", "Tenure", c.set("Subscribers", "Tenure", Spec.pred("t>=0", lambda s: (s.fillna(0) >= 0).to_numpy(), blank_ok=True))).dropna()
    return float(s.astype("int64").mean()) if len(s) else None
@measure("Average Monthly Fee")
def _(e, c):
    s = e.col("Subscribers", "MonthlyFee", c).dropna()
    return cur_avg(s.astype("int64").to_numpy())


SCOPE = Spec.isin(["Yes"])


@measure("Subscribers at Risk")
def _(e, c):
    t = e.selectedvalue("Tenure Days", "Tenure Day", c)
    if t is None:
        return None
    return e.m("Subscribers", c.set("Subscribers", "InSurvivalScope", SCOPE)
               .set("Subscribers", "Tenure", Spec.pred(f"t>={t}", lambda s, t=t: (s.fillna(0) >= t).to_numpy(), blank_ok=t <= 0)))
@measure("Stops at Tenure")
def _(e, c):
    t = e.selectedvalue("Tenure Days", "Tenure Day", c)
    if t is None:
        return None
    return e.m("Subscribers", c.set("Subscribers", "InSurvivalScope", SCOPE)
               .set("Subscribers", "Tenure", Spec.isin([t])).eq("Subscribers", "IsActive", 0))
@measure("Hazard")
def _(e, c): return divide(e.m("Stops at Tenure", c), e.m("Subscribers at Risk", c))


def _by_tenure(e, c):
    base = c.remove_table("Tenure Days").set("Subscribers", "InSurvivalScope", SCOPE)
    key = ("_by_tenure", base)
    if key in e._cache:
        return e._cache[key]
    s = e.rows("Subscribers", base)
    g = pd.DataFrame({"n": s.groupby("Tenure").size(), "s": s[s["IsActive"] == 0].groupby("Tenure").size()}).fillna(0)
    g = g.sort_index()
    g["before"] = g["n"].cumsum() - g["n"]
    total = int(g["n"].sum())
    g["atRisk"] = total - g["before"]
    e._cache[key] = (g, total)
    return g, total


@measure("Survival")
def _(e, c):
    t = e.selectedvalue("Tenure Days", "Tenure Day", c)
    g, total = _by_tenure(e, c)
    if t is None or not total > 0:
        return None
    steps = g[(g.index < t) & (g["s"] > 0)]
    if len(steps) == 0:
        return 1
    return float(np.prod(1.0 - steps["s"].to_numpy() / steps["atRisk"].to_numpy()))
@measure("Retention 365 Days")
def _(e, c): return e.m("Survival", c.eq("Tenure Days", "Tenure Day", 365))
@measure("Early Stop Rate 90 Days")
def _(e, c):
    sc = c.set("Subscribers", "InSurvivalScope", SCOPE)
    early = e.m("Subscribers", sc.eq("Subscribers", "IsActive", 0).set("Subscribers", "Tenure", Spec.pred("t<90", lambda s: (s.fillna(0) < 90).to_numpy(), blank_ok=True)))
    obs = e.m("Subscribers", sc.set("Subscribers", ("IsActive", "Tenure"),
                                    Spec.pred("obs90", lambda df: ((df["IsActive"].fillna(0) == 0) | (df["Tenure"].fillna(0) >= 90)).to_numpy())))
    return divide(early, obs)


# ---------------------------------------------------------------- 10 Governance
def _before(e, c):
    cut = e.m("Selected Cutoff", c)
    return c.set_dates(e.dates_between(None, cut - pd.Timedelta(days=1)))


@measure("Orders Before Cutoff")
def _(e, c): return e.m("Orders", _before(e, c))
@measure("Households Before Cutoff")
def _(e, c): return e.m("Households", _before(e, c))
@measure("Leakage Gap Households")
def _(e, c):
    cut = e.m("Selected Cutoff", c)
    b = set(e.col("Orders", "HouseholdId", hh_not0(_before(e, c))))
    a = set(e.col("Orders", "HouseholdId", hh_not0(c.set_dates(e.dates_between(cut, None)))))
    n = len(b & a)
    return n if n else None
@measure("Leakage Gap Share")
def _(e, c): return divide(e.m("Leakage Gap Households", c), e.m("Households Before Cutoff", c))
@measure("Unknown-Customer Orders")
def _(e, c): return e.m("Orders", c.eq("Orders", "CustomerId", 0))
@measure("Invalid ZIP Orders")
def _(e, c): return e.m("Orders", c.eq("Orders", "IsValidZip", "No"))
@measure("Negative Ship Delay Lines")
def _(e, c): return e.m("Order Lines", c.set("OrderLines", "ShipDelayDays", Spec.pred("sd<0", lambda s: (s.fillna(0) < 0).to_numpy())))
@measure("Order-Line Reconciliation Difference")
def _(e, c): return sub(e.m("Revenue", c), e.m("Line Revenue", c))
@measure("Invalid Tenure Subscribers")
def _(e, c): return e.m("Subscribers", c.set("Subscribers", "Tenure", Spec.pred("t<0", lambda s: (s.fillna(0) < 0).to_numpy())))
@measure("Subscribers Outside Survival Scope")
def _(e, c): return e.m("Subscribers", c.eq("Subscribers", "InSurvivalScope", "No"))


# ---------------------------------------------------------------- 11 Statistics
def _hh_revenue(e, c) -> pd.Series:
    o = e.rows("Orders", c)
    o = o[o["HouseholdId"] != 0]
    return o.groupby("HouseholdId")["TotalPrice"].sum().astype("int64")  # scaled


def _median_scaled(v: np.ndarray):
    if len(v) == 0:
        return None
    v = np.sort(v)
    n = len(v)
    if n % 2:
        return cur(v[n // 2])
    return round4((Decimal(int(v[n // 2 - 1])) + Decimal(int(v[n // 2]))) / 2 / SCALE)


@measure("Median Order Value")
def _(e, c): return _median_scaled(e.col("Orders", "TotalPrice", c).dropna().astype("int64").to_numpy())
@measure("Median Household Revenue")
def _(e, c): return _median_scaled(_hh_revenue(e, c).to_numpy())
@measure("P90 Household Revenue")
def _(e, c):
    v = np.sort(_hh_revenue(e, c).to_numpy())
    if len(v) == 0:
        return None
    pos = Decimal("0.9") * (len(v) - 1)
    lo = int(pos)
    frac = pos - lo
    a = Decimal(int(v[lo]))
    b = Decimal(int(v[min(lo + 1, len(v) - 1)]))
    return round4((a + (b - a) * frac) / SCALE)
@measure("Top 20% Household Revenue Share")
def _(e, c):
    r = _hh_revenue(e, c)
    if len(r) == 0:
        return None
    k = math.ceil(len(r) * 0.2)
    srt = np.sort(r.to_numpy())[::-1]
    thr = srt[k - 1]
    top = srt[srt >= thr].sum()
    return divide(cur(top), cur(srt.sum()))
@measure("Order Value Std Dev")
def _(e, c):
    s = e.col("Orders", "TotalPrice", c).dropna().astype("int64").to_numpy()
    # Fix M1: IF ( COUNTROWS ( Orders ) >= 2, STDEV.S ( ... ) ) -- BLANK below two orders (was a DAX error)
    if e.m("Orders", c) is None or e.m("Orders", c) < 2:
        return None
    x = s.astype("float64") / SCALE
    return round4(Decimal(repr(float(np.std(x, ddof=1)))))


def _ci(e, c, sign):
    # [AOV] -/+ 1.96 * DIVIDE([Std Dev], SQRT([Orders])): DIVIDE(currency, double) is currency (rounded),
    # and 1.96 * currency is rounded again to currency (both verified against the engine).
    # Fix M1: VAR _sd = [Std Dev] RETURN IF ( NOT ISBLANK ( _sd ), [AOV] -/+ 1.96 * DIVIDE ( _sd, SQRT ( [Orders] ) ) )
    sd = e.m("Order Value Std Dev", c)
    n = e.m("Orders", c)
    aov = e.m("Average Order Value", c)
    if sd is None:
        return None
    half = round4(sd / Decimal(repr(math.sqrt(n))))
    adj = round4(Decimal("1.96") * half)
    return (aov if aov is not None else Decimal(0)) + sign * adj


@measure("AOV 95% CI Lower")
def _(e, c): return _ci(e, c, -1)
@measure("AOV 95% CI Upper")
def _(e, c): return _ci(e, c, 1)


# ---------------------------------------------------------------- 12 Helpers / 01 Narrative
@measure("Data As-Of Label")
def _(e, c):
    return "Orders to " + fmt(e.m("Last Data Date", c), "d mmm yyyy") + "  |  Signature cutoff " + fmt(e.m("Selected Cutoff", c), "d mmm yyyy")
@measure("Colour Growth")
def _(e, c):
    g = e.m("Revenue YoY %", c)
    return "#4A4D4E" if g is None else ("#E60000" if g < 0 else "#007C92")
@measure("Colour Decline")
def _(e, c):
    d = e.m("Years of Declining Sales", c)
    return "#E60000" if d >= 3 else ("#EB9700" if d >= 1 else "#007C92")
@measure("Headline Executive")
def _(e, c):
    g = e.m("Revenue YoY %", c)
    s = (fmt(e.m("Revenue", c), "$#,0") + " from " + fmt(e.m("Households", c), "#,0") + " households; "
         + fmt(e.m("Repeat Household Rate", c), "0.0%") + " ordered more than once")
    if g is not None:
        return s + "; revenue " + ("up " if g >= 0 else "down ") + fmt(abs(g), "0.0%") + " like-for-like."
    return s + "."
@measure("Headline Acquisition")
def _(e, c):
    return (fmt(e.m("New Households", c), "#,0") + " new households, first order " + fmt(e.m("First-Order AOV", c), "$#,0.00")
            + " on average; " + fmt(e.m("Repeat Within 12M Rate", c), "0.0%") + " ordered again within 12 months.")
@measure("Headline Subscribers")
def _(e, c):
    return (fmt(e.m("Active Subscribers", c), "#,0") + " active subscribers; " + fmt(e.m("Retention 365 Days", c), "0.0%")
            + " of new starts survive their first year; " + fmt(e.m("Voluntary Stop Share", c), "0%") + " of stops are voluntary.")
