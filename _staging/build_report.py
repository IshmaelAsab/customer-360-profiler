"""Phase 5: generate the leadership report (PBIR) deterministically.

    .venv\\Scripts\\python.exe _staging\\build_report.py            write pages into PBIReport.Report\\definition
    .venv\\Scripts\\python.exe _staging\\build_report.py --check    only check field references against the saved TMDL

Every page follows one standard (1280 x 720): red header band with title and business question, page navigator,
slicers + computed headline, one multi-value KPI card, 4-6 core visuals, method footer and data as-of label.
Re-running the script replaces every page; the theme CorporateRed.json is copied and registered in report.json.
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "PBIReport.Report"
DEF = REPORT / "definition"
TMDL = ROOT / "PBIReport.SemanticModel" / "definition" / "tables"
THEME_SRC = Path(__file__).parent / "theme" / "CorporateRed.json"
VC = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.9.0/schema.json"
PAGE_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
PAGES_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"
RED, TEAL, DARK, GREY, LIGHT, WHITE, AMBER = "#E60000", "#007C92", "#25282B", "#4A4D4E", "#F4F4F4", "#FFFFFF", "#EB9700"
M, CA, R, SS, H = "_Measures", "Customer Analytics", "C360 Results", "Subscriber Survival", "Households"
W, X0, GAP = 1280, 16, 8
GRID_TOP, GRID_H = 266, 418          # two rows of 205 px with an 8 px gap: 266-471, 479-684


# ---------------------------------------------------------------- expression helpers
def hid(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20]


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def s(t):
    return lit("'" + str(t).replace("'", "''") + "'")


def b(x):
    return lit("true" if x else "false")


def d(n):
    return lit(f"{n}D")


def L(n):
    return lit(f"{n}L")


def color(h):
    return {"solid": {"color": lit(f"'{h}'")}}


def col(t, c):
    return ("col", t, c)


def mea(name, t=M):
    return ("meas", t, name)


def agg(t, c, fn=1):          # 0 Sum, 1 Avg, 3 Min, 4 Max
    return ("agg", t, c, fn)


FN = {0: "Sum", 1: "Avg", 3: "Min", 4: "Max", 5: "CountNonNull"}
USED = set()                  # (kind, table, name) for the reference check


def field(f):
    USED.add(f[:3])
    ref = {"Expression": {"SourceRef": {"Entity": f[1]}}, "Property": f[2]}
    if f[0] == "col":
        return {"Column": ref}
    if f[0] == "meas":
        return {"Measure": ref}
    return {"Aggregation": {"Expression": {"Column": ref}, "Function": f[3]}}


def qref(f):
    return f"{FN[f[3]]}({f[1]}.{f[2]})" if f[0] == "agg" else f"{f[1]}.{f[2]}"


def proj(f, name=None):
    p = {"field": field(f), "queryRef": qref(f), "nativeQueryRef": (f"{FN[f[3]]} of {f[2]}" if f[0] == "agg" else f[2])}
    if name:
        p["displayName"] = name
    return p


def cat_filter(t, c, values, key):
    vals = [[{"Literal": {"Value": (f"{v}L" if isinstance(v, int) else "'" + v.replace("'", "''") + "'")}}] for v in values]
    return {"name": hid("f", key, t, c), "field": field(col(t, c)), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "f", "Entity": t, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": c}}],
                                                        "Values": vals}}}]},
            "howCreated": "User"}


def not_blank_filter(t, c, key):
    return {"name": hid("nb", key, t, c), "field": field(col(t, c)), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "f", "Entity": t, "Type": 0}],
                       "Where": [{"Condition": {"Not": {"Expression": {"In": {
                           "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": c}}],
                           "Values": [[{"Literal": {"Value": "null"}}]]}}}}}]},
            "howCreated": "User"}


def measure_filter(name, kind, value, key):
    """kind: 2 = greater than or equal (ComparisonKind)."""
    return {"name": hid("m", key, name), "field": field(mea(name)), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "m", "Entity": M, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": kind,
                                                               "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": name}},
                                                               "Right": {"Literal": {"Value": f"{value}L"}}}}}]},
            "howCreated": "User"}


def vco_basic(title=None, background=True, border=True, padding=8, title_size=11):
    v = {"padding": [{"properties": {k: d(padding) for k in ("top", "bottom", "left", "right")}}],
         "subTitle": [{"properties": {"show": b(False)}}]}
    if title:
        v["title"] = [{"properties": {"show": b(True), "text": s(title), "fontSize": d(title_size), "titleWrap": b(True),
                                      "fontColor": color(DARK)}}]
    else:
        v["title"] = [{"properties": {"show": b(False)}}]
    if not background:
        v["background"] = [{"properties": {"show": b(False)}}]
    if not border:
        v["border"] = [{"properties": {"show": b(False)}}]
    return v


# ---------------------------------------------------------------- visual builders
class Page:
    def __init__(self, pid, display, title, question, methods, hidden=False, drill=None):
        self.pid, self.display, self.title, self.question, self.methods = pid, display, title, question, methods
        self.hidden, self.drill, self.visuals, self.z = hidden, drill, [], 1000

    def add(self, key, vtype, pos, roles=None, objects=None, vco=None, sort=None, filters=None, extra=None):
        x, y, w, h = pos
        self.z += 1
        v = {"visualType": vtype}
        if roles:
            v["query"] = {"queryState": {r: {"projections": [p if isinstance(p, dict) else proj(p) for p in fs]} for r, fs in roles.items()}}
            if sort:
                v["query"]["sortDefinition"] = {"sort": [{"field": field(f), "direction": dr} for f, dr in sort], "isDefaultSort": True}
        if objects:
            v["objects"] = objects
        v["visualContainerObjects"] = vco if vco is not None else vco_basic()
        if extra:
            v.update(extra)
        c = {"$schema": VC, "name": hid(self.pid, key), "position": {"x": x, "y": y, "z": self.z, "height": h, "width": w, "tabOrder": self.z}, "visual": v}
        if filters:
            c["filterConfig"] = {"filters": filters}
        self.visuals.append(c)
        return c


def shape(pg, key, pos, fill, title_measure=None, title_size=12, title_color=DARK, align="left", outline=False):
    vco = {"padding": [{"properties": {k: d(0) for k in ("top", "bottom", "left", "right")}}],
           "background": [{"properties": {"show": b(False)}}], "border": [{"properties": {"show": b(False)}}]}
    if title_measure:
        vco["title"] = [{"properties": {"show": b(True), "text": {"expr": field(mea(title_measure))}, "titleWrap": b(True),
                                        "fontSize": d(title_size), "fontColor": color(title_color), "alignment": s(align),
                                        "background": color(fill) if fill else color(WHITE)}}]
        vco["padding"] = [{"properties": {"top": d(6), "bottom": d(6), "left": d(12), "right": d(12)}}]
        vco["background"] = [{"properties": {"show": b(bool(fill)), "color": color(fill or WHITE), "transparency": d(0)}}]
    else:
        vco["title"] = [{"properties": {"show": b(False)}}]
    objs = {"shape": [{"properties": {"tileShape": s("rectangle")}}],
            "fill": [{"properties": {"show": b(not title_measure), "fillColor": color(fill or WHITE),
                                     "transparency": d(0 if (fill and not title_measure) else 100)}, "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": b(outline)}},
                        {"properties": {"show": b(outline), "lineColor": color(WHITE), "transparency": d(100), "weight": d(0)}, "selector": {"id": "default"}}]}
    return pg.add(key, "shape", pos, objects=objs, vco=vco)


def textbox(pg, key, pos, paragraphs, background=None):
    vco = {"padding": [{"properties": {k: d(0) for k in ("top", "bottom", "left", "right")}}],
           "background": [{"properties": {"show": b(bool(background))} | ({"color": color(background)} if background else {})}],
           "border": [{"properties": {"show": b(False)}}], "title": [{"properties": {"show": b(False)}}]}
    return pg.add(key, "textbox", pos, objects={"general": [{"properties": {"paragraphs": paragraphs}}]}, vco=vco)


def para(text, size=10, colour=DARK, bold=False, italic=False, align=None):
    style = {"fontSize": f"{size}pt", "color": colour, "fontFamily": "Segoe UI Semibold" if bold else "Segoe UI"}
    if bold:
        style["fontWeight"] = "bold"
    if italic:
        style["fontStyle"] = "italic"
    p = {"textRuns": [{"value": text, "textStyle": style}]}
    if align:
        p["horizontalTextAlignment"] = align
    return p


def rich(runs, size=9):
    """runs: list of (text, bold)."""
    return {"textRuns": [{"value": t, "textStyle": {"fontSize": f"{size}pt", "color": DARK if bb else GREY,
                                                   "fontFamily": "Segoe UI Semibold" if bb else "Segoe UI", **({"fontWeight": "bold"} if bb else {})}}
                         for t, bb in runs]}


def slicer(pg, key, f, header, x, w=168, single=False, sync=None, default=None):
    objs = {"data": [{"properties": {"mode": s("Dropdown")}}],
            "header": [{"properties": {"show": b(True), "text": s(header)}}]}
    if single:
        objs["selection"] = [{"properties": {"singleSelect": b(True), "strictSingleSelect": b(True)}}]
    if default is not None:
        objs["general"] = [{"properties": {"filter": {"filter": {"Version": 2, "From": [{"Name": "c", "Entity": f[1], "Type": 0}],
            "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "c"}}, "Property": f[2]}}],
                                            "Values": [[{"Literal": {"Value": "'" + default + "'"}}]]}}}]}}}}]
    vco = {"background": [{"properties": {"show": b(True), "color": color(WHITE), "transparency": d(0)}}],
           "padding": [{"properties": {k: d(8) for k in ("top", "bottom", "left", "right")}}],
           "title": [{"properties": {"show": b(False)}}]}
    extra = {"syncGroup": {"groupName": sync or f"{f[1]}.{f[2]}", "fieldChanges": True, "filterChanges": True}}
    return pg.add(key, "slicer", (x, 96, w, 76), roles={"Values": [f]}, objects=objs, vco=vco, extra=extra)


def kpi_card(pg, key, measures, pos=(X0, 178, W - 2 * X0, 80), title=None, columns=None):
    n = len(measures)
    vsize = 20 if n <= 5 else 18
    if pos[2] < 600:
        vsize = 16
    objs = {"value": [{"properties": {"fontSize": d(vsize), "fontColor": color(DARK)}, "selector": {"id": "default"}}],
            "label": [{"properties": {"fontSize": d(10), "fontColor": color(GREY), "textWrap": b(True)}, "selector": {"id": "default"}}],
            "padding": [{"properties": {"paddingUniform": d(8)}, "selector": {"id": "default"}}],
            "layout": [{"properties": {"paddingUniform": d(0)} | ({"columnCount": L(columns), "rowCount": L(-(-n // columns))} if columns else {}),
                        "selector": {"id": "default"}}],
            "accentBar": [{"properties": {"show": b(True), "position": s("Left"), "color": color(RED), "width": d(3)}, "selector": {"id": "default"}}]}
    vco = {"padding": [{"properties": {k: d(8) for k in ("top", "bottom", "left", "right")}}],
           "spacing": [{"properties": {"customizeSpacing": b(True), "verticalSpacing": d(2)}}],
           "title": [{"properties": {"show": b(bool(title))} | ({"text": s(title), "fontSize": d(10)} if title else {})}]}
    projs = []
    for m in measures:
        if isinstance(m, list):               # [field-or-measure-name, label]
            f = m[0] if isinstance(m[0], tuple) else mea(m[0])
            projs.append(proj(f, name=m[1]))
        else:
            projs.append(proj(m if isinstance(m, tuple) else mea(m)))
    return pg.add(key, "cardVisual", pos, roles={"Data": projs}, objects=objs, vco=vco)


def labels_on(extra=None):
    o = {"labels": [{"properties": {"show": b(True), "fontSize": d(8)}}]}
    if extra:
        o.update(extra)
    return o


def chart(pg, key, vtype, pos, title, category, ys, series=None, sort=None, filters=None, labels=True, y2=None, legend=None, units=None):
    roles = {"Category": [category], "Y": ys}
    if series:
        roles["Series"] = [series]
    if y2:
        roles["Y2"] = y2
    objs = labels_on() if labels else {}
    if vtype in ("clusteredBarChart", "clusteredColumnChart", "hundredPercentStackedBarChart"):
        objs["categoryAxis"] = [{"properties": {"preferredCategoryWidth": d(12), "innerPadding": L(25), "fontSize": d(8)}}]
    if units:
        if "labels" in objs:
            objs["labels"][0]["properties"]["labelDisplayUnits"] = d(units)
        objs["valueAxis"] = [{"properties": {"labelDisplayUnits": d(units)}}]
    if vtype == "lineChart":
        objs["lineStyles"] = [{"properties": {"lineChartType": s("linear")}}]
    if series or len(ys) > 1 or y2:
        objs["legend"] = [{"properties": {"show": b(True), "position": s(legend or "Top"), "fontSize": d(8)}}]
    if vtype in ("lineChart",):
        objs.pop("labels", None) if not labels else None
    return pg.add(key, vtype, pos, roles=roles, objects=objs or None, vco=vco_basic(title), sort=sort, filters=filters)


FMT = {"Result Rate": ["repeat_by_first_offer", "pivot_buy_rate", "shrinkage_variance_reduction", "zip_penetration_leakage",
                       "h7_forward_household_change", "survival_365_by_group", "start_season_repeat_rate", "11_segment_buy_rate_2016",
                       "13_cumulative_gains", "12_leakage_share_by_feature", "rfm_grid_buy_rate", "pareto_curve"],
       "Result Amount": ["value_by_groups", "watchlist_revenue_at_risk"],
       "Result Count": ["zips_by_years_declining", "rmst_365_by_group"]}


def rmeasure(result_set):
    for m, sets in FMT.items():
        if result_set in sets:
            return mea(m)
    return mea("Result Number")


def result_chart(pg, key, vtype, pos, title, result_set, series=False, series_values=None, sort_desc=False, labels=True):
    flt = [cat_filter(R, "ResultSet", [result_set], f"{pg.pid}{key}")]
    if series_values:
        flt.append(cat_filter(R, "Series", series_values, f"{pg.pid}{key}s"))
    sort = [(rmeasure(result_set), "Descending")] if sort_desc else [(col(R, "Item"), "Ascending")]
    return chart(pg, key, vtype, pos, title, col(R, "Item"), [rmeasure(result_set)],
                 series=col(R, "Series") if series else None, sort=sort, filters=flt, labels=labels)


def survival_chart(pg, key, pos, title, group_type):
    flt = [cat_filter(SS, "GroupType", [group_type], f"{pg.pid}{key}")]
    objs = {"legend": [{"properties": {"show": b(True), "position": s("Top"), "fontSize": d(8)}}],
            "valueAxis": [{"properties": {"start": d(0), "end": d(1)}}]}
    return pg.add(key, "lineChart", pos, roles={"Category": [col(SS, "TenureDay")], "Y": [mea("Python Survival")], "Series": [col(SS, "Group")]},
                  objects=objs, vco=vco_basic(title), filters=flt, sort=[(col(SS, "TenureDay"), "Ascending")])


def table(pg, key, pos, title, cols, sort=None, filters=None, heat=None, font_colour=None, totals=True):
    objs = {"columnHeaders": [{"properties": {"autoSizeColumnWidth": b(True), "fontSize": d(9), "bold": b(True)}}],
            "values": [{"properties": {"fontSize": d(9)}}],
            "grid": [{"properties": {"rowPadding": d(2)}}]}
    if not totals:
        objs["total"] = [{"properties": {"totals": b(False)}}]
    if heat:
        f = heat
        objs["values"].append({"properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
            "Input": field(f), "FillRule": {"linearGradient2": {"min": {"color": {"Literal": {"Value": f"'{WHITE}'"}}},
                                                               "max": {"color": {"Literal": {"Value": f"'{TEAL}'"}}},
                                                               "nullColoringStrategy": {"strategy": {"Literal": {"Value": "'asZero'"}}}}}}}}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": qref(f)}})
    if font_colour:
        target, measure = font_colour
        objs["values"].append({"properties": {"fontColor": {"solid": {"color": {"expr": field(mea(measure))}}}},
                               "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": qref(target)}})
    return pg.add(key, "tableEx", pos, roles={"Values": cols}, objects=objs, vco=vco_basic(title), sort=sort, filters=filters)


def matrix(pg, key, pos, title, rows, columns, values, filters=None, heat=True):
    objs = {"columnHeaders": [{"properties": {"fontSize": d(9), "bold": b(True)}}],
            "rowHeaders": [{"properties": {"fontSize": d(9)}}],
            "values": [{"properties": {"fontSize": d(9)}}],
            "subTotals": [{"properties": {"rowSubtotals": b(False), "columnSubtotals": b(False)}}],
            "grid": [{"properties": {"rowPadding": d(1)}}]}
    if heat:
        f = values[0]
        fexpr, fref = (f["field"], f["queryRef"]) if isinstance(f, dict) else (field(f), qref(f))
        objs["values"].append({"properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
            "Input": fexpr, "FillRule": {"linearGradient2": {"min": {"color": {"Literal": {"Value": f"'{WHITE}'"}}},
                                                            "max": {"color": {"Literal": {"Value": f"'{TEAL}'"}}},
                                                            "nullColoringStrategy": {"strategy": {"Literal": {"Value": "'asZero'"}}}}}}}}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": fref}})
    roles = {"Rows": rows, "Values": values}
    if columns:
        roles["Columns"] = columns
    return pg.add(key, "pivotTable", pos, roles=roles, objects=objs, vco=vco_basic(title), filters=filters)


def grid(rows):
    """rows: list of lists of relative widths -> list of (x, y, w, h) in reading order."""
    out, n = [], len(rows)
    rh = (GRID_H - GAP * (n - 1)) // n
    for i, widths in enumerate(rows):
        y = GRID_TOP + i * (rh + GAP)
        avail = W - 2 * X0 - GAP * (len(widths) - 1)
        x = X0
        for j, wt in enumerate(widths):
            w = round(avail * wt / sum(widths)) if j < len(widths) - 1 else W - X0 - x
            out.append((x, y, w, rh))
            x += w + GAP
    return out


def back_button(pg):
    objs = {"icon": [{"properties": {"show": b(True)}}, {"properties": {"shapeType": s("back"), "lineColor": color(WHITE)}, "selector": {"id": "default"}}],
            "text": [{"properties": {"show": b(True)}}, {"properties": {"text": s("Back"), "fontSize": d(10), "fontColor": color(WHITE)}, "selector": {"id": "default"}}],
            "fill": [{"properties": {"show": b(True)}}, {"properties": {"fillColor": color("#B30000")}, "selector": {"id": "default"}}],
            "outline": [{"properties": {"show": b(False)}}]}
    vco = {"visualLink": [{"properties": {"show": b(True), "type": s("Back")}}],
           "background": [{"properties": {"show": b(False)}}], "border": [{"properties": {"show": b(False)}}],
           "title": [{"properties": {"show": b(False)}}],
           "padding": [{"properties": {k: d(0) for k in ("top", "bottom", "left", "right")}}]}
    pg.add("back", "actionButton", (W - X0 - 96, 12, 96, 32), objects=objs, vco=vco)


# ---------------------------------------------------------------- page chrome
NAV_ORDER = []


def chrome(pg, slicers, headline, kpis):
    shape(pg, "hdr", (0, 0, W, 56), RED)
    textbox(pg, "title", (X0, 4, 860, 30), [para(pg.title, 18, WHITE, bold=True)])
    textbox(pg, "question", (X0, 32, 860, 22), [para(pg.question, 10, WHITE, italic=True)])
    textbox(pg, "brand", (880, 16, 270 if pg.drill else 384, 24), [para("Customer 360  |  Leadership report", 10, WHITE, align="right")])
    nav = {"text": [{"properties": {"fontSize": d(8), "fontColor": color(GREY), "bold": b(False), "leftMargin": L(0), "rightMargin": L(0),
                                    "horizontalAlignment": s("center")}, "selector": {"id": "default"}},
                    {"properties": {"fontColor": color(WHITE), "bold": b(False)}, "selector": {"id": "selected"}},
                    {"properties": {"fontColor": color(RED)}, "selector": {"id": "hover"}}],
           "fill": [{"properties": {"show": b(True), "fillColor": color(WHITE), "transparency": d(0)}, "selector": {"id": "default"}},
                    {"properties": {"show": b(True), "fillColor": color(RED), "transparency": d(0)}, "selector": {"id": "selected"}}],
           "outline": [{"properties": {"show": b(True), "lineColor": color("#E2E2E2"), "weight": d(1)}, "selector": {"id": "default"}},
                       {"properties": {"show": b(True), "lineColor": color(RED), "weight": d(1)}, "selector": {"id": "selected"}}],
           "pages": [{"properties": {"showHiddenPages": b(False), "showTooltipPages": b(False)}}],
           "layout": [{"properties": {"cellPadding": L(2)}}]}
    pg.add("nav", "pageNavigator", (8, 62, W - 16, 30), objects=nav,
           vco={"padding": [{"properties": {k: d(0) for k in ("top", "bottom", "left", "right")}}], "background": [{"properties": {"show": b(False)}}],
                "border": [{"properties": {"show": b(False)}}], "title": [{"properties": {"show": b(False)}}]})
    x = X0
    for i, sl in enumerate(slicers):
        f, header = sl[0], sl[1]
        opts = sl[2] if len(sl) > 2 else {}
        slicer(pg, f"sl{i}", f, header, x, w=opts.get("w", 168), single=opts.get("single", False), sync=opts.get("sync"),
               default=opts.get("default"))
        x += opts.get("w", 168) + GAP
    shape(pg, "hlbar", (x, 96, 4, 76), RED)
    if headline:
        shape(pg, "headline", (x + 4, 96, W - X0 - x - 4, 76), WHITE, title_measure=headline, title_size=13)
    else:
        textbox(pg, "headline", (x + 4, 96, W - X0 - x - 4, 76), [para("Shared vocabulary for the leadership report: the terms used on every page, how each method works, "
                                                                       "where the data comes from and how to move around the report.", 12, DARK)], background=WHITE)
    if kpis:
        kpi_card(pg, "kpi", kpis)
    if pg.drill:
        back_button(pg)
    textbox(pg, "method", (X0, 688, 780, 30), [para("Methods: " + pg.methods, 8, GREY)])
    shape(pg, "asof", (800, 688, W - X0 - 800, 30), None, title_measure="Data As-Of Label", title_size=8, title_color=GREY, align="right")


# ---------------------------------------------------------------- pages
YEAR = (col("Calendar", "Year"), "Order year")
CHAN = (col("Campaigns", "ChannelGroup"), "Order channel")
CUT = (col("Cutoff Date", "Cutoff Label"), "Signature cutoff", {"single": True, "default": "2016-01-01"})
MKT = (col("Subscribers", "Market"), "Market")


def p01():
    pg = Page("p01", "Summary", "Executive summary", "How healthy is the customer base, and where should we act first?",
              "T03 household KPIs, T08 RFM, T13 segments, T28 ZIP decline, T29 survival, T34 propensity. Read the headline, then the KPI tier; each visual names the page holding the evidence.")
    chrome(pg, [CHAN, (col("KPI Selector", "KPI Selector"), "Trend measure", {"single": True})], "Headline Executive",
           ["Revenue", "Households", "Repeat Household Rate", "Revenue per Household", "Active Subscribers", "Retention 365 Days"])
    g = grid([[1, 1, 1], [1, 1, 1]])
    chart(pg, "rev", "clusteredColumnChart", g[0], "Revenue by order year", col("Calendar", "Year"), [mea("Revenue")])
    fp = ["Revenue", "Orders", "Households", "New Households", "Average Order Value", "Revenue per Household", "Repeat Household Rate"]
    c = pg.add("kpisel", "lineChart", g[1], roles={"Category": [col("Calendar", "Year")], "Y": [mea(m) for m in fp]},
               objects={"legend": [{"properties": {"show": b(False)}}]}, vco=vco_basic("Selected trend measure by year (choose in the slicer)"))
    c["visual"]["query"]["queryState"]["Y"]["fieldParameters"] = [
        {"parameterExpr": field(col("KPI Selector", "KPI Selector")), "index": 0, "length": len(fp)}]
    chart(pg, "rep", "lineChart", g[2], "Repeat household rate by year: share of households ordering more than once", col("Calendar", "Year"),
          [mea("Repeat Household Rate")])
    chart(pg, "seg", "clusteredBarChart", g[3], "Expected next-year value by segment (page Segments)", col(CA, "Segment"), [mea("Expected Value")],
          sort=[(mea("Expected Value"), "Descending")])
    chart(pg, "chan", "clusteredBarChart", g[4], "Revenue by order channel (page Acquisition)", col("Campaigns", "ChannelGroup"), [mea("Revenue")],
          sort=[(mea("Revenue"), "Descending")])
    kpi_card(pg, "dec", [["Declining ZIPs", "ZIPs falling"], ["Top Decile Households", "Top decile"],
                         ["Hypotheses Supported", "Supported"], ["Hypotheses Partly Supported", "Partly"]], pos=g[5],
             title="Where to look next: ZIP watchlist, top-decile targets, evidence register", columns=2)
    return pg


def p02():
    pg = Page("p02", "Customers", "Customer base and households", "Who are our customers, and at what grain should we manage them?",
              "T01 household driving table, T02 start vs cutoff drivers, T03 new and returning households. The household is the managed customer unit.")
    chrome(pg, [YEAR, (col(H, "HouseholdSize"), "Household size")], "Headline Customer Base",
           ["Households", "Customers", "Customers per Household", ["Multi-member Household Share", "Multi-member share"], "Active Households 12M",
            ["Average Recency Days", "Avg recency (days)"]])
    g = grid([[1, 1.4, 1], [1, 1.4]])
    chart(pg, "size", "clusteredColumnChart", g[0], "Households by number of customer records", col(H, "HouseholdSize"), [mea("Households")], units=1000)
    chart(pg, "newret", "clusteredColumnChart", g[1], "New vs returning households by year", col("Calendar", "Year"),
          [mea("New Households"), mea("Returning Households")], labels=False)
    chart(pg, "gender", "clusteredBarChart", g[2], "Customers by recorded gender", col("Customers", "Gender"), [mea("Customers")],
          sort=[(mea("Customers"), "Descending")])
    chart(pg, "oph", "clusteredBarChart", g[3], "Orders per household by first order channel", col(H, "FirstChannelGroup"), [mea("Orders per Household")],
          sort=[(mea("Orders per Household"), "Descending")])
    table(pg, "yr", g[4], "Household base by year", [col("Calendar", "Year"), mea("Households"), mea("New Households"), mea("Orders"),
                                                       mea("Orders per Household"), mea("Unknown-Customer Orders")],
          sort=[(col("Calendar", "Year"), "Descending")])
    return pg


def p03():
    pg = Page("p03", "Acquisition", "Acquisition and first impressions", "Which first orders create valuable, repeat households?",
              "T04 first-order features with tie-break, T05 spend bands, T06 channel and payment repeat (chi-square), T07 campaign offers. Compare channels on the repeat they produce, not volume.")
    chrome(pg, [(col(H, "FirstOrderYear"), "First order year"), (col(H, "FirstChannelGroup"), "First channel")], "Headline Acquisition",
           ["New Households", "First-Order AOV", "Repeat Within 12M Rate", "Discounted Order Share", "Free-Shipping Order Share", "Households with First-Day Ties"])
    g = grid([[1, 1, 1], [1, 1.6]])
    chart(pg, "ch", "clusteredBarChart", g[0], "12-month repeat rate by first channel", col(H, "FirstChannelGroup"), [mea("Repeat Within 12M Rate")],
          sort=[(mea("Repeat Within 12M Rate"), "Descending")])
    chart(pg, "band", "clusteredColumnChart", g[1], "12-month repeat rate by first-order spend band", col(H, "FirstSpendBand"), [mea("Repeat Within 12M Rate")])
    chart(pg, "pay", "clusteredBarChart", g[2], "12-month repeat rate by first payment method", col(H, "FirstPaymentMethod"), [mea("Repeat Within 12M Rate")],
          sort=[(mea("Repeat Within 12M Rate"), "Descending")])
    result_chart(pg, "offer", "clusteredColumnChart", g[3], "Repeat rate by first-order offer (notebook 03)", "repeat_by_first_offer")
    chart(pg, "trend", "lineChart", g[4], "New households by year and first channel", col("Calendar", "Year"), [mea("New Households")],
          series=col(H, "FirstChannelGroup"), labels=False, legend="Right")
    return pg


def p04():
    pg = Page("p04", "Value", "Value and behaviour", "Which households are worth most, and how do they buy?",
              "T08 RFM quintiles at the cutoff, T10 relative-year pivot, T12 complex summaries, T14 Pareto concentration. Protect the concentrated value.")
    chrome(pg, [YEAR, (col(CA, "ValueTier"), "Value tier")], "Headline Value",
           ["Revenue per Household", "Orders per Household", "Top 20% Household Revenue Share", "Median Household Revenue", "P90 Household Revenue", "Average Recency Days"])
    g = grid([[1.35, 1, 0.85], [1, 1]])
    matrix(pg, "rfm", g[0], "Next-year buy rate by recency (rows, R5 = most recent) and frequency",
           [proj(col(R, "Item"), "Recency")], [proj(col(R, "Series"), "Frequency")],
           [proj(mea("Result Rate"), "Buy rate")], filters=[cat_filter(R, "ResultSet", ["rfm_grid_buy_rate"], "p04rfm")])
    chart(pg, "pareto", "lineChart", g[1], "Pareto: cumulative revenue share (y) by share of households (x)", col(R, "X"), [mea("Result Rate")],
          series=col(R, "Series"), filters=[cat_filter(R, "ResultSet", ["pareto_curve"], "p04par")], labels=False,
          sort=[(col(R, "X"), "Ascending")])
    chart(pg, "tier", "clusteredColumnChart", g[2], "Revenue per household by revenue tier (scored households)", col(CA, "RevenueTier"),
          [mea("Revenue per Household")], filters=[cat_filter(CA, "RevenueTier", ["Top 20%", "Next 30%", "Bottom 50%"], "p04tier")])
    chart(pg, "rel", "clusteredColumnChart", g[3], "Households by relative year before the cutoff", col("Relative Year", "Relative Year"),
          [mea("ZIP Households (Relative Year)")])
    chart(pg, "big", "lineChart", g[4], "Orders over $200 by year", col("Calendar", "Year"), [mea("Orders over $200")])
    return pg


def p05():
    pg = Page("p05", "Products", "Product and basket affinity", "What do households buy together, and does breadth drive value?",
              "T11 product-group pivots (lines and presence), T12 ship delay and basket summaries. Breadth of groups versus value; service quality via ship delay.")
    chrome(pg, [YEAR, (col("Products", "GroupName"), "Product group")], "Headline Basket",
           ["Lines per Order", "Distinct Products per Order", "Multi-group Household Share", "Zero-Value Order Share", "Average Ship Delay Days", "Orders over $200"])
    g = grid([[1.3, 1, 1], [1, 1]])
    chart(pg, "grp", "clusteredBarChart", g[0], "Line revenue by product group", col("Products", "GroupName"), [mea("Line Revenue")],
          sort=[(mea("Line Revenue"), "Descending")])
    result_chart(pg, "breadth", "clusteredColumnChart", g[1], "Next-year value by product groups bought (notebook 05)", "value_by_groups")
    result_chart(pg, "pres", "clusteredBarChart", g[2], "Next-year buy rate by product group bought (notebook 05)", "pivot_buy_rate",
                 series_values=["Product group"], sort_desc=True)
    chart(pg, "delay", "clusteredColumnChart", g[3], "Order lines by ship delay band", col("OrderLines", "ShipDelayBand"), [mea("Order Lines")], units=1000)
    chart(pg, "late", "lineChart", g[4], "Share of orders with a line shipped after 7 days, by year", col("Calendar", "Year"),
          [mea("Ship Delay over 7 Days Order Share")])
    return pg


def p06():
    pg = Page("p06", "Timing", "Timing and shopping rhythm", "When do households buy, and are weekend shoppers different?",
              "T16 day-of-week shares, T17 weekend compound score, T18 empirical-Bayes shrinkage, T19 seasonality and holiday index.")
    chrome(pg, [YEAR, CHAN], "Headline Timing",
           ["Weekend Order Share", "Weekend Unit Share", "Weekend Revenue Share", "Weekend Shopper Score", "Holiday-Window Order Share", "Average Shrunk Weekend Share"])
    g = grid([[1, 1], [1, 1]])
    chart(pg, "dow", "clusteredColumnChart", g[0], "Orders by day of week", col("Calendar", "DOW"), [mea("Orders")])
    chart(pg, "season", "lineChart", g[1], "Seasonality index by month (1.00 = average month)", col("Calendar", "MonthAbbr"), [mea("Seasonality Index")])
    result_chart(pg, "shrink", "clusteredColumnChart", g[2], "Variance removed by shrinking thin weekend histories, by orders held (notebook 06)",
                 "shrinkage_variance_reduction")
    chart(pg, "hol", "clusteredColumnChart", g[3], "Average order value inside vs outside a national-holiday window", col("Calendar", "IsHolidayWindow"),
          [mea("Average Order Value")])
    return pg


def p07():
    pg = Page("p07", "Geography", "Geography and neighbourhood", "Where are our households, and what are their neighbourhoods like?",
              "T21 ZIP validation, T22 census enrichment, T23 centroid distance, T24 naive vs cutoff-aware penetration. Right-click a ZIP to drill through to its profile.")
    chrome(pg, [YEAR, (col("ZipCensus", "Stab"), "State")], "Headline Geography",
           ["Valid ZIP Rate", "Census Match Rate", "Active ZIPs", "Households per 10k Population", "Average Neighbourhood Income", "Average Miles from Centroid"])
    g = grid([[1, 1.5], [1, 1, 1]])
    chart(pg, "state", "clusteredBarChart", g[0], "Households by state (top states first)", col("ZipCensus", "Stab"), [mea("Households")],
          sort=[(mea("Households"), "Descending")])
    table(pg, "zip", g[1], "ZIP penetration (right-click a ZIP to drill through)",
          [col("ZipCensus", "zcta5"), col("ZipCensus", "ZIPName"), col("ZipCensus", "Stab"), mea("Households"), mea("Households per 10k Population"),
           mea("Average Order Value")], sort=[(mea("Households"), "Descending")], heat=mea("Households per 10k Population"),
          filters=[not_blank_filter("ZipCensus", "zcta5", "p07zip")])
    chart(pg, "inc", "clusteredColumnChart", g[2], "Average order value by neighbourhood income band", col("ZipCensus", "IncomeBand"), [mea("Average Order Value")],
          filters=[not_blank_filter("ZipCensus", "IncomeBand", "p07inc")])
    result_chart(pg, "dist", "clusteredColumnChart", g[3], "Repeat odds ratio by distance-from-centroid quintile (notebook 07)", "distance_band_odds_ratio",
                 series=True, labels=False)
    result_chart(pg, "leak", "clusteredBarChart", g[4], "ZIP penetration: cutoff-aware vs naive history (notebook 07)", "zip_penetration_leakage")
    return pg


def p08():
    pg = Page("p08", "ZIP trend", "ZIP trend and decline watchlist", "Which territories are declining now, before revenue falls?",
              "T26 ZIP slope from the relative-year pivot, T27 row-based slope sensitivity, T28 years of decline. Start with the watchlist; drill through on a ZIP.")
    chrome(pg, [CUT, (col("ZipCensus", "Stab"), "State")], "Headline ZIP Trend",
           ["Declining ZIPs", "Active ZIPs", "Households Before Cutoff", "Year 1/2 Growth", "Year 1 Index", "Revenue"])
    g = grid([[1.7, 1], [1, 1, 1]])
    table(pg, "watch", g[0], "Watchlist: ZIPs with 3+ consecutive years of falling households (red = 3+, amber = 1-2)",
          [col("ZipCensus", "zcta5"), col("ZipCensus", "ZIPName"), col("ZipCensus", "Stab"), mea("Years of Declining Sales"), mea("ZIP Slope"),
           mea("Year 1/2 Growth"), mea("Households")],
          sort=[(mea("Years of Declining Sales"), "Descending")], filters=[measure_filter("Years of Declining Sales", 2, 3, "p08w")],
          font_colour=(mea("Years of Declining Sales"), "Colour Decline"))
    chart(pg, "rel", "clusteredColumnChart", g[1], "Households by relative year before the cutoff", col("Relative Year", "Relative Year"),
          [mea("ZIP Households (Relative Year)")])
    result_chart(pg, "yrs", "clusteredColumnChart", g[2], "ZIPs by consecutive years of decline (notebook 08)", "zips_by_years_declining")
    result_chart(pg, "risk", "clusteredColumnChart", g[3], "Revenue at risk by years of decline (notebook 08)", "watchlist_revenue_at_risk")
    result_chart(pg, "fwd", "clusteredBarChart", g[4], "Next-year household change by watchlist membership (notebook 08)", "h7_forward_household_change")
    return pg


def p09():
    pg = Page("p09", "Survival", "Subscriber lifecycle and survival", "How long do subscribers stay, and why do they stop?",
              "T29 Kaplan-Meier with left truncation, T30 hazard windows and RMST-365, T31 Cox model and stop types. Curves are on a tenure axis, not the calendar.")
    chrome(pg, [MKT, (col("Subscribers", "Channel"), "Sales channel")], "Headline Subscribers",
           ["Subscribers", "Active Subscribers", "Stop Rate", "Voluntary Stop Share", "Average Tenure Days", "Retention 365 Days"])
    g = grid([[1, 1, 1], [1, 1]])
    survival_chart(pg, "mkt", g[0], "Survival by market (Kaplan-Meier)", "Market")
    survival_chart(pg, "chn", g[1], "Survival by sales channel", "Channel")
    survival_chart(pg, "plan", g[2], "Survival by rate plan", "Rate plan")
    chart(pg, "band", "clusteredColumnChart", g[3], "Stopped subscribers by tenure band", col("Subscribers", "TenureBand"), [mea("Stopped Subscribers")],
          units=1000)
    chart(pg, "type", "clusteredBarChart", g[4], "Stops by stop type", col("Subscribers", "StopTypeName"), [mea("Stopped Subscribers")],
          sort=[(mea("Stopped Subscribers"), "Descending")], units=1000)
    return pg


def p10():
    pg = Page("p10", "Cohorts", "Start cohorts and seasonality", "Does the month a subscriber starts change how long they stay?",
              "T19 season of start as a feature, T29 survival by cohort, T30 RMST-365. Compare cohorts on the tenure axis; the log-rank verdict is in the evidence register.")
    chrome(pg, [MKT], "Headline Cohorts",
           ["Retention 365 Days", "Early Stop Rate 90 Days", "RMST 365", "Subscribers", "Average Monthly Fee", "Stop Rate"])
    g = grid([[1.3, 1], [1, 1, 1]])
    survival_chart(pg, "coh", g[0], "Survival by 2005 start cohort", "2005 start cohort")
    result_chart(pg, "rmst", "clusteredBarChart", g[1], "Restricted mean survival to day 365 by group (notebook 09)", "rmst_365_by_group", sort_desc=True)
    chart(pg, "starts", "clusteredColumnChart", g[2], "Subscriber starts by month", col("Calendar", "MonthAbbr"), [mea("Subscribers")], units=1000,
          filters=[not_blank_filter("Calendar", "MonthAbbr", "p10m")])
    result_chart(pg, "s365", "clusteredBarChart", g[3], "365-day survival by group (notebook 09)", "survival_365_by_group", sort_desc=True)
    result_chart(pg, "season", "clusteredColumnChart", g[4], "Customer repeat rate by season of first order (notebook 06)", "start_season_repeat_rate")
    return pg


def p11():
    pg = Page("p11", "Segments", "Segments and signatures", "What distinct household types exist, and what is each worth?",
              "T09 behavioural pivots, T13 k-means segmentation, T15 simple customer value. Each segment is named by its centre.")
    chrome(pg, [(col(CA, "ValueTier"), "Value tier"), (col(H, "FirstChannelGroup"), "First channel")], "Headline Analytics",
           ["Scored Households", "Expected Buyers", "Expected Value", "Expected Value per Household", "Average Propensity", "Hypotheses Supported"])
    g = grid([[1, 1, 1], [1, 1.5]])
    chart(pg, "size", "clusteredBarChart", g[0], "Households by segment", col(CA, "Segment"), [mea("Scored Households")])
    chart(pg, "val", "clusteredBarChart", g[1], "Expected value per household by segment", col(CA, "Segment"), [mea("Expected Value per Household")],
          sort=[(mea("Expected Value per Household"), "Descending")])
    result_chart(pg, "buy", "clusteredBarChart", g[2], "2016 buy rate by segment (notebook 11)", "11_segment_buy_rate_2016", sort_desc=True)
    pg.add("mix", "hundredPercentStackedBarChart", g[3], roles={"Category": [col(CA, "Segment")], "Series": [col(H, "FirstChannelGroup")],
                                                             "Y": [mea("Scored Households")]},
           objects={"legend": [{"properties": {"show": b(True), "position": s("Top"), "fontSize": d(8)}}]},
           vco=vco_basic("Segment mix by first channel"))
    matrix(pg, "prof", g[4], "Segment profile at the cutoff (averages)", [col(CA, "Segment")], None,
           [proj(agg(CA, "PropensityScore"), "Propensity"), proj(agg(CA, "OrdersBeforeCutoff"), "Orders"),
            proj(agg(CA, "RevenueBeforeCutoff"), "Revenue ($)"), proj(agg(CA, "RecencyDays"), "Recency (days)"),
            proj(agg(CA, "ProductGroups"), "Product groups"), proj(agg(CA, "WeekendShareShrunk"), "Weekend share")])
    return pg


def p12():
    pg = Page("p12", "Targeting", "Propensity and targeting", "Whom should we contact next year, and what is it worth?",
              "T34 out-of-time propensity model (train 2014, test 2015), T15 expected value. Choose a contact budget; the card shows buyers and value captured.")
    chrome(pg, [(col("Contact Budget", "Budget"), "Contact budget", {"single": True, "default": "10%"}), (col(CA, "Segment"), "Segment")], "Headline Analytics",
           ["Contact Households", "Contact Expected Buyers", "Contact Expected Value", "Break-even Cost per Contact", "Top Decile Households", "Expected Value"])
    g = grid([[1, 1, 1], [1, 1, 1]])
    result_chart(pg, "gains", "lineChart", g[0], "Cumulative gains by decile (out-of-time test)", "13_cumulative_gains", series=True, labels=False)
    result_chart(pg, "lift", "clusteredColumnChart", g[1], "Lift by propensity decile (out-of-time test)", "13_decile_lift", series=True, labels=False)
    table(pg, "dec", g[2], "Propensity deciles at the 2016 cutoff",
          [col(CA, "PropensityDecileLabel"), mea("Scored Households"), mea("Average Propensity"), mea("Expected Buyers"), mea("Expected Value")],
          sort=[(col(CA, "PropensityDecileLabel"), "Ascending")], heat=mea("Average Propensity"))
    result_chart(pg, "drv", "clusteredBarChart", g[3], "Top drivers of next-year purchase (notebook 13)", "13_driver_importance", sort_desc=True, labels=False)
    table(pg, "met", g[4], "Model test metrics (2015 holdout)", [proj(col(R, "Series"), "Model"), proj(col(R, "Item"), "Metric"),
                                                                  proj(mea("Result Number"), "Value")], totals=False,
          filters=[cat_filter(R, "ResultSet", ["13_test_metrics"], "p12met")])
    table(pg, "top", g[5], "Highest expected-value households (right-click to drill through)",
          [col(H, "HouseholdId"), col(CA, "Segment"), proj(agg(CA, "PropensityScore", 0), "Propensity"), proj(agg(CA, "ExpectedValue", 0), "Expected value")],
          sort=[(agg(CA, "ExpectedValue", 0), "Descending")], totals=False)
    return pg


def p13():
    pg = Page("p13", "Governance", "Signature governance and data quality", "Can we trust the signature?",
              "T21 ZIP validation, T24 naive vs cutoff-aware summaries, T32 leakage audit, T33 string QA. Every check should read zero difference or a documented exception.")
    chrome(pg, [CUT], "Headline Governance",
           ["Orders Before Cutoff", "Leakage Gap Households", "Unknown-Customer Orders", "Invalid ZIP Orders", "Negative Ship Delay Lines", "Order-Line Reconciliation Difference"])
    g = grid([[1, 1, 1], [2, 1]])
    result_chart(pg, "auc", "clusteredBarChart", g[0], "Model AUC: naive (lifetime) vs cutoff-aware inputs (notebook 12)", "12_auc_naive_vs_cutoff")
    result_chart(pg, "leak", "clusteredBarChart", g[1], "Share of each input's value that leaks from after the cutoff (notebook 12)",
                 "12_leakage_share_by_feature", sort_desc=True, labels=False)
    kpi_card(pg, "dq", [["Invalid Tenure Subscribers", "Invalid tenure"], ["Subscribers Outside Survival Scope", "Outside survival"],
                        ["Valid ZIP Rate", "Valid ZIP"], ["Census Match Rate", "Census match"]], pos=g[2],
             title="Further data-quality checks", columns=2)
    table(pg, "hyp", g[3], "Evidence register: hypotheses and verdicts (decision rules written before analysis)",
          [col("C360 Tests", "Hypothesis"), col("C360 Tests", "Statement"), col("C360 Tests", "Verdict"), col("C360 Tests", "EffectMetric"),
           agg("C360 Tests", "EffectSize", 4)], sort=[(col("C360 Tests", "Hypothesis"), "Ascending")], totals=False)
    table(pg, "rec", g[4], "Python vs Power BI survival: absolute difference (notebook 09)",
          [proj(col(R, "Item"), "Check"), proj(mea("Result Number"), "Abs. difference")],
          filters=[cat_filter(R, "ResultSet", ["pbi_reconciliation_abs_diff"], "p13rec")], totals=False)
    return pg


def d1():
    pg = Page("d1", "Household 360", "Household 360", "What does this household look like?",
              "T04 first-order features, T08 RFM, T11 product groups, T22 neighbourhood. Reached by drill-through from any visual showing a household.",
              hidden=True, drill=col(H, "HouseholdId"))
    chrome(pg, [], "Headline Household",
           ["Orders", "Revenue", "Average Order Value", "Customers", [agg(CA, "PropensityScore", 4), "Propensity score"],
            [agg(CA, "ExpectedValue", 4), "Expected value"]])
    g = grid([[2, 1], [1, 1, 1]])
    table(pg, "hist", g[0], "Order history", [col("Orders", "OrderDate"), col("Orders", "OrderId"), col("Campaigns", "ChannelGroup"),
                                               col("Orders", "PaymentMethod"), col("Orders", "SpendBand"), agg("Orders", "TotalPrice", 0)],
          sort=[(col("Orders", "OrderDate"), "Descending")], totals=False)
    table(pg, "first", g[1], "First order and segment", [col(H, "FirstOrderDate"), col(H, "FirstChannelGroup"), col(H, "FirstSpendBand"),
                                                          col(CA, "Segment"), col(CA, "ValueTier")], totals=False)
    chart(pg, "grp", "clusteredBarChart", g[2], "Line revenue by product group", col("Products", "GroupName"), [mea("Line Revenue")],
          sort=[(mea("Line Revenue"), "Descending")])
    chart(pg, "pay", "clusteredBarChart", g[3], "Orders by payment method", col("Orders", "PaymentMethod"), [mea("Orders")])
    kpi_card(pg, "nb", [["Average Neighbourhood Income", "Income"], ["Average Neighbourhood Bachelors Share", "Bachelors"],
                        ["Average Miles from Centroid", "Miles from centre"]], pos=g[4],
             title="Neighbourhood", columns=1)
    return pg


def d2():
    pg = Page("d2", "ZIP profile", "ZIP profile", "What is happening in this ZIP?",
              "T22 census profile, T26 ZIP slope, T28 years of decline. Reached by drill-through from any visual showing a ZIP.",
              hidden=True, drill=col("ZipCensus", "zcta5"))
    chrome(pg, [], "Headline ZIP",
           ["Households", "Households per 10k Population", "ZIP Slope", "Years of Declining Sales", "Revenue", "Average Order Value"])
    g = grid([[1, 1], [1.4, 1]])
    chart(pg, "rel", "clusteredColumnChart", g[0], "Households by relative year before the cutoff", col("Relative Year", "Relative Year"),
          [mea("ZIP Households (Relative Year)")])
    kpi_card(pg, "census", [[agg("ZipCensus", "TotPop", 4), "Population"], [agg("ZipCensus", "MedianHHInc", 4), "Median income"],
                            [agg("ZipCensus", "pctBachelorsormore", 4), "Bachelors"], [agg("ZipCensus", "pctPoor", 4), "Poverty"],
                            [agg("ZipCensus", "MedianAge", 4), "Median age"]], pos=g[1], title="Census profile")
    table(pg, "hh", g[2], "Households in this ZIP (right-click to drill through)",
          [col(H, "HouseholdId"), col(H, "FirstOrderDate"), col(H, "FirstChannelGroup"), mea("Orders"), mea("Revenue")],
          sort=[(mea("Revenue"), "Descending")])
    chart(pg, "yr", "clusteredColumnChart", g[3], "Revenue by order year", col("Calendar", "Year"), [mea("Revenue")])
    return pg


GLOSSARY = [
    ("Household", "the managed customer unit: all customer records sharing a HouseholdId (each customer record has one order)."),
    ("Cutoff date", "the as-of date of a signature; inputs use only facts before it, targets come from the following 365 days (default 1 Jan 2016)."),
    ("Customer signature", "one row per household summarising behaviour before the cutoff, used for reporting and modelling."),
    ("Leakage", "information from after the cutoff entering an input; naive lifetime summaries leak and inflate model accuracy."),
    ("Repeat household rate", "share of households with two or more orders; the 12-month version counts a second order within 365 days of the first."),
    ("First-order spend band", "value band of the household's first order, a proxy for initial commitment."),
    ("RFM", "recency, frequency and monetary quintiles at the cutoff (R1/F1 = lowest)."),
    ("Top-20% share", "share of revenue from the highest-spending fifth of households (Pareto concentration)."),
    ("Weekend shopper score", "compound odds of weekend shares of orders, units and revenue."),
    ("Shrinkage", "empirical-Bayes adjustment that pulls thin-history ratios towards the population rate."),
    ("Seasonality index", "month revenue divided by the average month (1.00 = average)."),
]
GLOSSARY2 = [
    ("Penetration", "households per 10,000 residents of the census ZIPs where they ordered."),
    ("ZIP slope", "least-squares trend of yearly households over seven relative years before the cutoff; negative = shrinking."),
    ("Years of declining sales", "consecutive most-recent years in which a ZIP's households fell; 3+ places a ZIP on the watchlist."),
    ("Kaplan-Meier survival", "share of subscribers still active at each tenure day, allowing for those still active (censored)."),
    ("Left truncation", "subscribers who started before data capture enter the risk set only from when they were observed."),
    ("Hazard", "probability of stopping on a given tenure day among those still active."),
    ("RMST-365", "restricted mean survival time: average days active during the first year."),
    ("Hazard ratio", "relative stopping risk of a group versus its reference in the Cox model (above 1 = riskier)."),
    ("Propensity score", "modelled probability that a household orders in the next 365 days (trained on 2014, tested on 2015)."),
    ("Lift / cumulative gains", "how much better the top deciles are than random contact; gains show buyers captured by depth."),
    ("Expected value", "propensity x expected order value: an upper bound on next-year revenue from a household."),
    ("Verdicts", "Supported, Partly supported or Rejected under a decision rule written before each test."),
]


def glossary():
    pg = Page("g", "Glossary", "Glossary and methods", "What do the terms and methods mean?",
              "All techniques T01-T34. Measures, sources and as-of dates are documented in the master documentation.")
    chrome(pg, [], None, None)
    top, h = 178, 506
    for i, items in enumerate([GLOSSARY, GLOSSARY2]):
        textbox(pg, f"gl{i}", (X0 + i * 420, top, 412, h), [para("Terms" if i == 0 else "Terms (continued)", 12, RED, bold=True)] +
                [rich([(t + ": ", True), (txt, False)]) for t, txt in items], background=WHITE)
    sources = [("Orders, order lines, customers, products, campaigns", "offline extracts of the transaction database (orders to 20 Sep 2016)."),
               ("Census (ZipCensus)", "ZIP-level demographics: population, income, education, poverty, age."),
               ("Subscribers", "5.07 million subscription records with start, stop and stop type (three markets)."),
               ("Customer Analytics", "one row per household at the cutoff from the Python notebooks: RFM, segment, propensity, expected value."),
               ("Results, tests, survival", "notebook outputs (charts, hypothesis register, life tables) reconciled 141/141 with Power BI."),
               ("Validation", "every DAX measure re-implemented in Python; 82,647 of 82,647 reference cells match.")]
    pages = [("Pillars", "acquisition, value, product, timing, geography, territory trend, subscriber survival, governance."),
             ("Reading a page", "headline sentence, KPI tier, then 4-6 visuals answering the business question in the header."),
             ("Drill-through", "right-click a household or ZIP to open Household 360 or ZIP profile.")]
    textbox(pg, "src", (X0 + 840, top, W - 2 * X0 - 840, h), [para("Data sources", 12, RED, bold=True)] +
            [rich([(t + ": ", True), (txt, False)]) for t, txt in sources] + [para("How to use the report", 12, RED, bold=True)] +
            [rich([(t + ": ", True), (txt, False)]) for t, txt in pages], background=WHITE)
    return pg


# ---------------------------------------------------------------- write
def page_json(pg):
    j = {"$schema": PAGE_SCHEMA, "name": pg.pid, "displayName": pg.display, "displayOption": "FitToPage", "height": 720, "width": W}
    if pg.hidden:
        j["visibility"] = "HiddenInViewMode"
    if pg.drill:
        fname = hid("drill", pg.pid)
        j["filterConfig"] = {"filters": [{"name": fname, "field": field(pg.drill), "type": "Categorical", "howCreated": "Drillthrough"}]}
        j["pageBinding"] = {"name": hid("pod", pg.pid), "type": "Drillthrough",
                            "parameters": [{"name": hid("param", pg.pid), "boundFilter": fname, "fieldExpr": field(pg.drill)}]}
    return j


def tmdl_objects():
    objs = set()
    for f in TMDL.glob("*.tmdl"):
        table = f.stem
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\t(measure|column) ('([^']+)'|[^\s=]+)", line)
            if m:
                objs.add(("meas" if m.group(1) == "measure" else "col", table, m.group(3) or m.group(2)))
    return objs


def main(check_only=False):
    pages = [p01(), p02(), p03(), p04(), p05(), p06(), p07(), p08(), p09(), p10(), p11(), p12(), p13(), glossary(), d1(), d2()]
    known = tmdl_objects()
    missing = []
    for kind, t, n in sorted(USED):
        k = "col" if kind in ("col", "agg") else "meas"
        if (k, t, n) not in known:
            missing.append((k, t, n))
    nvis = sum(len(p.visuals) for p in pages)
    print(f"{len(pages)} pages, {nvis} visuals, {len(USED)} distinct fields; missing in TMDL: {missing or 'none'}")
    if missing:
        sys.exit(1)
    if check_only:
        return
    # theme
    rr = REPORT / "StaticResources" / "RegisteredResources"
    rr.mkdir(parents=True, exist_ok=True)
    shutil.copy(THEME_SRC, rr / "CorporateRed.json")
    rep = json.loads((DEF / "report.json").read_text(encoding="utf-8"))
    rep["themeCollection"]["customTheme"] = {"name": "CorporateRed.json", "reportVersionAtImport": rep["themeCollection"]["baseTheme"]["reportVersionAtImport"],
                                             "type": "RegisteredResources"}
    rep["resourcePackages"] = [p for p in rep["resourcePackages"] if p["type"] != "RegisteredResources"] + [
        {"name": "RegisteredResources", "type": "RegisteredResources", "items": [{"name": "CorporateRed.json", "path": "CorporateRed.json", "type": "CustomTheme"}]}]
    (DEF / "report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    # pages
    pdir = DEF / "pages"
    if pdir.exists():
        shutil.rmtree(pdir)
    pdir.mkdir()
    for pg in pages:
        vdir = pdir / pg.pid / "visuals"
        vdir.mkdir(parents=True)
        (pdir / pg.pid / "page.json").write_text(json.dumps(page_json(pg), indent=2), encoding="utf-8")
        for v in pg.visuals:
            (vdir / v["name"]).mkdir()
            (vdir / v["name"] / "visual.json").write_text(json.dumps(v, indent=2), encoding="utf-8")
    (pdir / "pages.json").write_text(json.dumps({"$schema": PAGES_SCHEMA, "pageOrder": [p.pid for p in pages], "activePageName": pages[0].pid},
                                                indent=2), encoding="utf-8")
    print("written to", pdir)


if __name__ == "__main__":
    main(check_only="--check" in sys.argv)
