# ==============================================================
# Coffee Chain Analytics Dashboard Builder
# --------------------------------------------------------------
# Simulates 12 months of orders using the same business rules as
# scripts/database/generate_data.py, computes KPIs/analytics and
# renders a self-contained interactive HTML dashboard.
# ==============================================================

import json
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUT_HTML = Path(__file__).resolve().parent / "coffee_dashboard.html"

# ----------------------------------------------------------------
# Load dimension data from the project's data/ folder
# ----------------------------------------------------------------
products = pd.read_csv(DATA_DIR / "products.csv")
categories = pd.read_csv(DATA_DIR / "product_category.csv")
payments = pd.read_csv(DATA_DIR / "payment_method.csv")
stores = pd.read_csv(DATA_DIR / "stores.csv")
customers = pd.read_csv(
    DATA_DIR / "customers.csv",
    usecols=["id", "tier"],
    nrows=200_000,
)

products["category_name"] = products["category"].map(
    categories.set_index("id")["name"]
)

# ----------------------------------------------------------------
# Simulate orders (same logic as the project's generator)
# ----------------------------------------------------------------
START_DATE = datetime(2025, 9, 1)
END_DATE = datetime(2026, 8, 31)  # 12 months of data
DAYS = (END_DATE - START_DATE).days

product_pool = products.to_dict("records")

# Realistic hour-of-day weights: morning rush + afternoon pickup
HOUR_WEIGHTS = {
    6: 3, 7: 7, 8: 10, 9: 8, 10: 7, 11: 6,
    12: 8, 13: 7, 14: 6, 15: 7, 16: 6, 17: 5,
    18: 4, 19: 3, 20: 2, 21: 1,
}
hours = list(HOUR_WEIGHTS.keys())
hour_probs = [w / sum(HOUR_WEIGHTS.values()) for w in HOUR_WEIGHTS.values()]

orders_rows = []
details_rows = []

for day_offset in range(DAYS):
    current = START_DATE + timedelta(days=day_offset)
    # Growth trend: from ~55 to ~120 orders/day across the year
    progress = day_offset / DAYS
    base_orders = 55 + 65 * progress
    # Weekend uplift + small noise
    weekend_boost = 1.25 if current.weekday() >= 5 else 1.0
    n_orders = max(20, int(random.gauss(base_orders * weekend_boost, 8)))

    for _ in range(n_orders):
        ts = current.replace(
            hour=random.choices(hours, weights=hour_probs)[0],
            minute=random.randint(0, 59),
            second=random.randint(0, 59),
        )
        customer_id = random.randint(1, len(customers))
        store_id = random.randint(1, len(stores))
        payment_id = random.choices(
            range(1, 13),
            weights=[30, 15] + [55 / 10] * 10,
        )[0]

        num_items = random.choices([1, 2, 3], weights=[0.75, 0.15, 0.10])[0]
        selected = random.sample(product_pool, num_items)
        order_total = 0
        for product in selected:
            qty = random.choices([1, 2, 3], weights=[0.875, 0.10, 0.025])[0]
            subtotal = int(product["unit_price"]) * qty
            order_total += subtotal
            details_rows.append(
                (ts, product["id"], product["category"], qty, subtotal)
            )
        orders_rows.append((ts, customer_id, store_id, payment_id, order_total))

orders = pd.DataFrame(
    orders_rows, columns=["timestamp", "customer_id", "store_id", "payment_id", "total"]
)
details = pd.DataFrame(
    details_rows, columns=["timestamp", "product_id", "category", "qty", "subtotal"]
)

print(f"Generated {len(orders):,} orders / {len(details):,} line items")

# ----------------------------------------------------------------
# Analytics
# ----------------------------------------------------------------
VND = 1_000_000  # millions


def vnd_compact(v):
    if v >= VND:
        return f"\u20ab{v / VND:.1f}M"
    if v >= 1_000:
        return f"\u20ab{v / 1_000:.0f}K"
    return f"\u20ab{v:,.0f}"


total_revenue = int(orders["total"].sum())
total_orders = len(orders)
aov = total_revenue // total_orders
items_sold = int(details["qty"].sum())
active_customers = orders["customer_id"].nunique()
n_stores = len(stores)
n_products = len(products)

# Month-over-month trend
orders["month"] = orders["timestamp"].dt.strftime("%b %Y")
monthly = orders.groupby("month", sort=False).agg(
    revenue=("total", "sum"), orders=("total", "count")
)
last_rev, prev_rev = monthly["revenue"].iloc[-1], monthly["revenue"].iloc[-2]
rev_mom = (last_rev - prev_rev) / prev_rev * 100

# Revenue by category
cat_rev = (
    details.merge(products[["id", "name", "category_name"]],
                  left_on="product_id", right_on="id")
    .groupby("category_name")["subtotal"].sum().sort_values(ascending=False)
)

# Top 10 products by revenue
prod_rev = (
    details.groupby("product_id")["subtotal"].sum()
    .sort_values(ascending=False).head(10)
)
prod_names = {p["id"]: p["name"] for p in product_pool}

# Hourly pattern (revenue share)
orders["hour"] = orders["timestamp"].dt.hour
hourly_rev = orders.groupby("hour")["total"].sum()

# Payment methods
pay_map = payments.set_index("id")["method_name"].to_dict()
pay_rev = orders.groupby("payment_id")["total"].sum()
pay_labels = [f"{pay_map[i].title()}" for i in pay_rev.index]
pay_labels = [
    f"Bank Transfer ({payments.loc[payments['id'] == i, 'bank'].iloc[0]})"
    if pay_map[i] == "bank transfer" else pay_map[i].title()
    for i in pay_rev.index
]
# Group all bank transfers into one slice for cleaner chart
grouped_pay = {}
for pid, rev in pay_rev.items():
    key = pay_map[pid].title()
    grouped_pay[key] = grouped_pay.get(key, 0) + rev

# Top districts by revenue
store_district = stores.set_index("id")["district"]
store_city = stores.set_index("id")["city"]
orders["district"] = orders["store_id"].map(store_district)
orders["city"] = orders["store_id"].map(store_city)
district_rev = orders.groupby(["city", "district"])["total"].sum().sort_values(ascending=False).head(8)
district_labels = [f"D{d}, {c.split()[0]}" for c, d in district_rev.index]

# Customer tiers
tier_counts = customers["tier"].value_counts()

# Weekday pattern
orders["weekday"] = orders["timestamp"].dt.day_name()
wd_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
weekday_rev = (
    orders.assign(wd=orders["timestamp"].dt.strftime("%a"))
    .groupby("wd")["total"].sum().reindex(wd_order)
)

data = {
    "kpis": {
        "revenue": total_revenue,
        "orders": total_orders,
        "aov": aov,
        "items": items_sold,
        "customers": active_customers,
        "stores": n_stores,
        "products": n_products,
        "revMom": round(rev_mom, 1),
    },
    "monthly": {
        "labels": monthly.index.tolist(),
        "revenue": [round(v / VND, 1) for v in monthly["revenue"]],
        "orders": monthly["orders"].tolist(),
    },
    "categories": {"labels": cat_rev.index.tolist(),
                   "revenue": [round(v / VND, 1) for v in cat_rev]},
    "topProducts": {"labels": [prod_names[i] for i in prod_rev.index],
                    "revenue": [round(v / VND, 1) for v in prod_rev]},
    "hourly": {"labels": [f"{h}:00" for h in hourly_rev.index],
               "revenue": [round(v / VND, 1) for v in hourly_rev]},
    "payments": {"labels": list(grouped_pay.keys()),
                 "revenue": [round(v / VND, 1) for v in grouped_pay.values()]},
    "districts": {"labels": district_labels,
                  "revenue": [round(v / VND, 1) for v in district_rev]},
    "tiers": {"labels": tier_counts.index.tolist(), "counts": tier_counts.tolist()},
    "weekday": {"labels": wd_order,
                "revenue": [round(v / VND, 1) for v in weekday_rev]},
}

# ----------------------------------------------------------------
# HTML dashboard (self-contained, Chart.js via CDN)
# ----------------------------------------------------------------
html = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coffee Chain — Sales Analytics Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
<style>
  :root{
    --bg:#0d1117; --panel:#161b22; --border:#30363d;
    --text:#e6edf3; --muted:#8b949e;
    --amber:#f0a04b; --caramel:#d9822b; --cream:#e7d4b5;
    --green:#3fb950; --red:#f85149; --blue:#58a6ff;
  }
  *{margin:0;padding:0;box-sizing:border-box;font-family:'Segoe UI',system-ui,sans-serif}
  body{background:
      radial-gradient(1000px 500px at 85% -10%, rgba(217,130,43,.14), transparent),
      radial-gradient(800px 400px at -10% 110%, rgba(240,160,75,.08), transparent),
      var(--bg);
    color:var(--text); padding:32px 40px;}
  header{display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:26px;flex-wrap:wrap;gap:16px}
  h1{font-size:26px;font-weight:700;letter-spacing:.3px}
  h1 span{color:var(--amber)}
  .subtitle{color:var(--muted);font-size:13px;margin-top:6px}
  .badges{display:flex;gap:8px;flex-wrap:wrap}
  .badge{font-size:11px;padding:5px 11px;border-radius:999px;border:1px solid var(--border);
    background:var(--panel);color:var(--cream);white-space:nowrap}
  .grid{display:grid;grid-template-columns:repeat(6,1fr);gap:14px;margin-bottom:14px}
  .kpi{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:18px 20px;position:relative;overflow:hidden}
  .kpi::before{content:'';position:absolute;top:0;left:0;width:100%;height:3px;background:linear-gradient(90deg,var(--caramel),var(--amber))}
  .kpi .label{font-size:11px;text-transform:uppercase;letter-spacing:1.2px;color:var(--muted)}
  .kpi .value{font-size:24px;font-weight:700;margin-top:8px;color:#fff}
  .kpi .delta{font-size:12px;margin-top:6px;font-weight:600}
  .up{color:var(--green)} .down{color:var(--red)}
  .charts{display:grid;grid-template-columns:2fr 1fr;gap:14px}
  .card{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:20px}
  .card h2{font-size:14px;font-weight:600;color:var(--cream);margin-bottom:14px;display:flex;align-items:center;gap:8px}
  .card h2::before{content:'';width:4px;height:16px;border-radius:2px;background:var(--amber);display:inline-block}
  .full{grid-column:1/-1}
  .chart-box{position:relative;height:280px}
  .chart-box.sm{height:230px}
  footer{margin-top:22px;text-align:center;color:var(--muted);font-size:12px;line-height:1.7}
  @media(max-width:1100px){.grid{grid-template-columns:repeat(3,1fr)}.charts{grid-template-columns:1fr}}
</style>
</head>
<body>

<header>
  <div>
    <h1>&#9749; Coffee Chain — <span>Sales Analytics</span></h1>
    <div class="subtitle">Sep 2025 – Aug 2026 · Ho Chi Minh City · 1,000 stores · Data simulated via pipeline business rules</div>
    <div class="subtitle" style="margin-top:4px">Prepared by <b style="color:var(--amber)">Arun Prajapti</b> · 20 Aug 2026</div>
  </div>
  <div class="badges">
    <span class="badge">Airflow</span><span class="badge">PySpark</span><span class="badge">Delta Lake</span>
    <span class="badge">MinIO S3</span><span class="badge">Kafka CDC</span><span class="badge">Redis</span>
    <span class="badge">Deequ DQ</span>
  </div>
</header>

<div class="grid">
  <div class="kpi"><div class="label">Total Revenue</div><div class="value" id="k-rev"></div><div class="delta" id="k-mom"></div></div>
  <div class="kpi"><div class="label">Orders</div><div class="value" id="k-ord"></div></div>
  <div class="kpi"><div class="label">Avg Order Value</div><div class="value" id="k-aov"></div></div>
  <div class="kpi"><div class="label">Items Sold</div><div class="value" id="k-items"></div></div>
  <div class="kpi"><div class="label">Active Customers</div><div class="value" id="k-cust"></div></div>
  <div class="kpi"><div class="label">Stores · Products</div><div class="value" id="k-stores"></div></div>
</div>

<div class="charts">
  <div class="card full"><h2>Monthly Revenue &amp; Orders Trend</h2><div class="chart-box"><canvas id="c-trend"></canvas></div></div>
  <div class="card"><h2>Revenue by Category</h2><div class="chart-box"><canvas id="c-cat"></canvas></div></div>
  <div class="card"><h2>Top 10 Products by Revenue</h2><div class="chart-box sm"><canvas id="c-prod"></canvas></div></div>
  <div class="card"><h2>Revenue by Hour of Day</h2><div class="chart-box sm"><canvas id="c-hour"></canvas></div></div>
  <div class="card"><h2>Payment Methods</h2><div class="chart-box sm"><canvas id="c-pay"></canvas></div></div>
  <div class="card"><h2>Revenue by District (Top 8)</h2><div class="chart-box sm"><canvas id="c-dist"></canvas></div></div>
  <div class="card"><h2>Weekday Revenue Pattern</h2><div class="chart-box sm"><canvas id="c-week"></canvas></div></div>
  <div class="card"><h2>Customer Tiers</h2><div class="chart-box sm"><canvas id="c-tier"></canvas></div></div>
</div>

<footer>
  End-to-end data platform: MySQL → Airflow-orchestrated PySpark ETL (Bronze/Silver Parquet on MinIO, Gold Delta Lake with SCD-2 dims)<br>
  + Realtime CDC: Debezium → Kafka → Redis order assembly · Data quality gates via PyDeequ · Built with Python + Chart.js<br>
  <b style="color:var(--cream)">Arun Prajapti</b> · 20 Aug 2026
</footer>

<script>
const D = __DATA__;

const fmtM = v => '\u20AB' + v.toLocaleString('en-US', {maximumFractionDigits:1}) + 'M';
const fmtK = v => '\u20AB' + Math.round(v/1000).toLocaleString() + 'K';
const fmtInt = v => v.toLocaleString('en-US');

document.getElementById('k-rev').textContent = fmtM(D.kpis.revenue/1e6);
const momEl = document.getElementById('k-mom');
momEl.textContent = (D.kpis.revMom >= 0 ? '\u25B2 +' : '\u25BC ') + D.kpis.revMom + '% MoM';
momEl.className = 'delta ' + (D.kpis.revMom >= 0 ? 'up' : 'down');
document.getElementById('k-ord').textContent = fmtInt(D.kpis.orders);
document.getElementById('k-aov').textContent = fmtK(D.kpis.aov);
document.getElementById('k-items').textContent = fmtInt(D.kpis.items);
document.getElementById('k-cust').textContent = fmtInt(D.kpis.customers);
document.getElementById('k-stores').textContent = D.kpis.stores + ' \u00B7 ' + D.kpis.products;

Chart.defaults.color = '#8b949e';
Chart.defaults.borderColor = '#30363d';
Chart.defaults.font.family = "'Segoe UI', system-ui, sans-serif";

const AMBER='#f0a04b', CARAMEL='#d9822b', CREAM='#e7d4b5', BLUE='#58a6ff', GREEN='#3fb950', PURPLE='#bc8cff';
const PALETTE=[AMBER,CARAMEL,CREAM,BLUE,GREEN,PURPLE,'#ff7b72','#79c0ff'];

new Chart(document.getElementById('c-trend'), {
  data:{ labels:D.monthly.labels, datasets:[
    {type:'bar', label:'Revenue (\u20AB millions)', data:D.monthly.revenue,
     backgroundColor:'rgba(240,160,75,.55)', borderColor:AMBER, borderWidth:1.5,
     borderRadius:6, yAxisID:'y'},
    {type:'line', label:'Orders', data:D.monthly.orders, borderColor:BLUE,
     backgroundColor:'rgba(88,166,255,.12)', fill:true, tension:.35,
     pointRadius:3, yAxisID:'y1'}
  ]},
  options:{responsive:true, maintainAspectRatio:false, interaction:{mode:'index',intersect:false},
    plugins:{legend:{labels:{usePointStyle:true,pointStyle:'circle'}}},
    scales:{y:{ticks:{callback:v=>v+'M'}, grid:{color:'#21262d'}},
            y1:{position:'right', grid:{drawOnChartArea:false}}}}
});

new Chart(document.getElementById('c-cat'), {
  type:'doughnut',
  data:{labels:D.categories.labels, datasets:[{data:D.categories.revenue,
    backgroundColor:PALETTE, borderColor:'#0d1117', borderWidth:3}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'62%',
    plugins:{legend:{position:'right'}, tooltip:{callbacks:{
      label:c=>c.label+': '+fmtM(c.parsed)}}}}
});

new Chart(document.getElementById('c-prod'), {
  type:'bar',
  data:{labels:D.topProducts.labels, datasets:[{data:D.topProducts.revenue,
    backgroundColor:AMBER, borderRadius:5}]},
  options:{indexAxis:'y', responsive:true, maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{callback:v=>v+'M'}, grid:{color:'#21262d'}}, y:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-hour'), {
  type:'line',
  data:{labels:D.hourly.labels, datasets:[{label:'Revenue (M \u20AB)', data:D.hourly.revenue,
    borderColor:GREEN, backgroundColor:'rgba(63,185,80,.15)', fill:true, tension:.4, pointRadius:2}]},
  options:{responsive:true, maintainAspectRatio:false, plugins:{legend:{display:false}},
    scales:{x:{ticks:{maxTicksLimit:9}}, y:{grid:{color:'#21262d'}}}}
});

new Chart(document.getElementById('c-pay'), {
  type:'doughnut',
  data:{labels:D.payments.labels, datasets:[{data:D.payments.revenue,
    backgroundColor:[CREAM,BLUE,CARAMEL], borderColor:'#0d1117', borderWidth:3}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'62%',
    plugins:{legend:{position:'bottom'}, tooltip:{callbacks:{label:c=>c.label+': '+fmtM(c.parsed)}}}}
});

new Chart(document.getElementById('c-dist'), {
  type:'bar',
  data:{labels:D.districts.labels, datasets:[{data:D.districts.revenue,
    backgroundColor:PURPLE, borderRadius:5}]},
  options:{indexAxis:'y', responsive:true, maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{callback:v=>v+'M'}, grid:{color:'#21262d'}}, y:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-week'), {
  type:'bar',
  data:{labels:D.weekday.labels, datasets:[{data:D.weekday.revenue,
    backgroundColor:D.weekday.labels.map(d=>['Sat','Sun'].includes(d)?CARAMEL:'rgba(240,160,75,.45)'),
    borderRadius:5}]},
  options:{responsive:true, maintainAspectRatio:false, plugins:{legend:{display:false}},
    scales:{y:{ticks:{callback:v=>v+'M'}, grid:{color:'#21262d'}}, x:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-tier'), {
  type:'doughnut',
  data:{labels:D.tiers.labels.map(t=>t[0].toUpperCase()+t.slice(1)), datasets:[{data:D.tiers.counts,
    backgroundColor:['#8b949e','#79c0ff',CARAMEL,AMBER], borderColor:'#0d1117', borderWidth:3}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'62%',
    plugins:{legend:{position:'right'}}}
});
</script>
</body>
</html>
"""

html = html.replace("__DATA__", json.dumps(data))

OUT_HTML.write_text(html, encoding="utf-8")
print(f"Dashboard written to: {OUT_HTML}")
