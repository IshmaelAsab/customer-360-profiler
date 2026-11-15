import pandas as pd, numpy as np, json, sys
R = r"C:\Users\hp\Projects\customer-360-profiler\_Data\raw"
rd = lambda t, **k: pd.read_csv(f"{R}\{t}.tsv", sep="\t", low_memory=False, keep_default_na=False, na_values=[""], **k)
out = {}
o = rd("Orders", dtype={"ZipCode": str}); ol = rd("OrderLines"); c = rd("Customers"); p = rd("Products"); ca = rd("Campaigns"); cal = rd("Calendar")
o["OrderDate"] = pd.to_datetime(o.OrderDate); ol["ShipDate"]=pd.to_datetime(ol.ShipDate); ol["BillDate"]=pd.to_datetime(ol.BillDate)
out["rows"] = {t: len(d) for t, d in [("Orders",o),("OrderLines",ol),("Customers",c),("Products",p),("Campaigns",ca),("Calendar",cal)]}
out["orders_revenue"] = float(o.TotalPrice.sum()); out["lines_revenue"] = float(ol.TotalPrice.sum())
out["order_date_range"] = [str(o.OrderDate.min().date()), str(o.OrderDate.max().date())]
out["orders_by_year"] = o.OrderDate.dt.year.value_counts().sort_index().to_dict()
out["revenue_by_year"] = o.groupby(o.OrderDate.dt.year).TotalPrice.sum().round(0).to_dict()
out["paymenttype"] = o.PaymentType.value_counts().to_dict()
m = o.merge(ca[["CampaignId","Channel"]], on="CampaignId", how="left")
out["channel"] = m.Channel.fillna("UNKNOWN").value_counts().to_dict()
out["orders_unmatched_campaign"] = int(m.Channel.isna().sum())
out["orders_cust_not_in_customers"] = int((~o.CustomerId.isin(c.CustomerId)).sum())
out["orders_cust0"] = int((o.CustomerId==0).sum())
out["customers_no_orders"] = int((~c.CustomerId.isin(o.CustomerId)).sum())
out["households"] = int(c.HouseholdId.nunique()); out["cust_per_hh_dist"] = c.groupby("HouseholdId").size().value_counts().sort_index().head(8).to_dict()
out["gender"] = c.Gender.value_counts(dropna=False).to_dict()
z = o.ZipCode.fillna("")
out["zip_valid5"] = int(z.str.fullmatch(r"\d{5}").sum()); out["zip_len5"] = int((z.str.len()==5).sum()); out["zip_distinct_valid"] = int(z[z.str.fullmatch(r"\d{5}")].nunique())
out["state_top"] = o.State.value_counts().head(8).to_dict()
out["product_groups"] = p.GroupName.value_counts().to_dict()
ox = ol.merge(p[["ProductId","GroupName"]], on="ProductId", how="left")
out["line_rev_by_group"] = ox.groupby("GroupName").TotalPrice.sum().round(0).to_dict()
out["lines_unmatched_product"] = int(ox.GroupName.isna().sum())
oo = ol.merge(o[["OrderId","OrderDate"]], on="OrderId", how="left")
d = (oo.ShipDate - oo.OrderDate).dt.days
out["ship_delay"] = {"null_ship": int(oo.ShipDate.isna().sum()), "neg": int((d<0).sum()), "p50": float(d.median()), "p95": float(d.quantile(.95)), "max": float(d.max()), "gt7_lines": int((d>7).sum())}
out["orders_zero_price"] = int((o.TotalPrice<=0).sum()); out["orders_zero_units"] = int((o.NumUnits<=0).sum())
# order-vs-lines reconciliation
lsum = ol.groupby("OrderId").agg(tp=("TotalPrice","sum"), n=("OrderLineId","size"), u=("NumUnits","sum"))
j = o.set_index("OrderId").join(lsum)
out["orders_no_lines"] = int(j.n.isna().sum()); out["orders_price_mismatch"] = int((abs(j.TotalPrice - j.tp)>0.005).sum()); out["orders_nlines_mismatch"]=int((j.NumOrderLines!=j.n).sum())
# household metrics at cutoff 2016-01-01
oc = o.merge(c[["CustomerId","HouseholdId"]], on="CustomerId", how="left")
hh = oc.groupby("HouseholdId").agg(n=("OrderId","size"), rev=("TotalPrice","sum"), first=("OrderDate","min"), last=("OrderDate","max"))
out["hh_with_orders"] = int(len(hh)); out["hh_orders_dist"] = hh.n.clip(upper=6).value_counts().sort_index().to_dict()
out["hh_repeat_rate"] = float((hh.n>1).mean()); out["hh_rev_p50_p90_p99"] = [float(x) for x in hh.rev.quantile([.5,.9,.99])]
out["hh_first_lt_2016"] = int((hh["first"]<"2016-01-01").sum())
# first-day ties
fd = oc.merge(hh[["first"]], left_on="HouseholdId", right_index=True); ties = fd[fd.OrderDate==fd["first"]].groupby("HouseholdId").size()
out["hh_first_day_ties"] = int((ties>1).sum())
cal["Date"]=pd.to_datetime(cal.Date); wk = o.merge(cal[["Date","DOW"]], left_on="OrderDate", right_on="Date", how="left")
out["dow"] = wk.DOW.value_counts().to_dict()
out["calendar_range"] = [str(cal.Date.min().date()), str(cal.Date.max().date())]
# ZipCensus coverage
zc = pd.read_csv(f"{R}\ZipCensus.tsv", sep="\t", usecols=["zcta5","MedianHHInc","pctBachelorsormore","pctPoor","pctNumHHPubAssist","Latitude","Longitude"], dtype={"zcta5":str})
out["zipcensus_rows"] = len(zc); out["zipcensus_cols"] = len(pd.read_csv(f"{R}\ZipCensus.tsv", sep="\t", nrows=1).columns)
vz = z[z.str.fullmatch(r"\d{5}")]
out["orders_zip_in_census_pct"] = float(vz.isin(zc.zcta5).mean())
# Subscribers
s = pd.read_csv(f"{R}\Subscribers.tsv", sep="\t", parse_dates=["StartDate","StopDate"], keep_default_na=False, na_values=[""])
out["sub_rows"] = len(s); out["sub_active"] = int(s.IsActive.sum()); out["sub_start_range"]=[str(s.StartDate.min().date()), str(s.StartDate.max().date())]
out["sub_stop_range"]=[str(s.StopDate.min().date()), str(s.StopDate.max().date())]
out["sub_market"]=s.Market.value_counts().to_dict(); out["sub_channel"]=s.Channel.value_counts().to_dict(); out["sub_rateplan"]=s.RatePlan.value_counts().to_dict()
out["sub_stoptype"]=s.StopType.fillna("(active)").value_counts().to_dict()
out["sub_fee_quant"]=[float(x) for x in s.MonthlyFee.quantile([0,.25,.5,.75,1])]
out["sub_tenure_quant"]=[float(x) for x in s.Tenure.quantile([0,.25,.5,.75,1])]
out["sub_neg_tenure"]=int((s.Tenure<0).sum())
out["sub_starts_by_year"]=s.StartDate.dt.year.value_counts().sort_index().to_dict()
out["sub_2005_jan_may_aug"]=s[(s.StartDate.dt.year==2005)&(s.StartDate.dt.month.isin([1,5,8]))].StartDate.dt.month.value_counts().to_dict()
out["sub_smallville_before_lt"]=int(((s.Market=="Smallville")&(s.StartDate<"2004-10-27")).sum())
out["sub_started_before_2004"]=int((s.StartDate<"2004-01-01").sum())
print(json.dumps(out, indent=1, default=str))
