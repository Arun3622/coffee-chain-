# ==============================================================
# Coffee Chain Analytics Dashboard Builder
# --------------------------------------------------------------
# Simulates 12 months of orders using the same business rules as
# scripts/database/generate_data.py, computes KPIs/analytics and
# renders a self-contained interactive HTML dashboard.
# ==============================================================

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUT_HTML = Path(__file__).resolve().parent / "coffee_dashboard.html"

FX_VND_PER_USD = 24_000  # conversion rate used for reporting in USD


def usd(v_vnd):
    return v_vnd / FX_VND_PER_USD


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
total_revenue_usd = usd(int(orders["total"].sum()))
total_orders = len(orders)
aov_usd = total_revenue_usd / total_orders
items_sold = int(details["qty"].sum())
active_customers = orders["customer_id"].nunique()
n_stores = len(stores)
n_products = len(products)

# Month-over-month trend
orders["month"] = orders["timestamp"].dt.strftime("%b '%y")
monthly = orders.groupby("month", sort=False).agg(
    revenue=("total", "sum"), orders=("total", "count")
)
last_rev, prev_rev = monthly["revenue"].iloc[-1], monthly["revenue"].iloc[-2]
rev_mom = (usd(last_rev) - usd(prev_rev)) / usd(prev_rev) * 100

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

# Hourly pattern
orders["hour"] = orders["timestamp"].dt.hour
hourly_rev = orders.groupby("hour")["total"].sum()

# Payment methods (bank transfers grouped)
pay_map = payments.set_index("id")["method_name"].to_dict()
pay_rev = orders.groupby("payment_id")["total"].sum()
grouped_pay = {}
for pid, rev in pay_rev.items():
    key = pay_map[pid].title() if pay_map[pid] != "bank transfer" else "Bank Transfer"
    grouped_pay[key] = grouped_pay.get(key, 0) + rev

# Top districts by revenue (no city name shown)
store_district = stores.set_index("id")["district"]
orders["district"] = orders["store_id"].map(store_district)
district_rev = orders.groupby("district")["total"].sum().sort_values(ascending=False).head(8)
district_labels = [f"District {d}" for d in district_rev.index]

# Customer tiers
tier_counts = customers["tier"].value_counts()

# Weekday pattern
wd_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
weekday_rev = (
    orders.assign(wd=orders["timestamp"].dt.strftime("%a"))
    .groupby("wd")["total"].sum().reindex(wd_order)
)

data = {
    "kpis": {
        "revenue": round(total_revenue_usd),
        "orders": total_orders,
        "aov": round(aov_usd, 2),
        "items": items_sold,
        "customers": active_customers,
        "stores": n_stores,
        "products": n_products,
        "revMom": round(rev_mom, 1),
    },
    "monthly": {
        "labels": monthly.index.tolist(),
        "revenue": [round(usd(v) / 1000, 1) for v in monthly["revenue"]],
        "orders": monthly["orders"].tolist(),
    },
    "categories": {"labels": cat_rev.index.tolist(),
                   "revenue": [round(usd(v) / 1000, 1) for v in cat_rev]},
    "topProducts": {"labels": [prod_names[i] for i in prod_rev.index],
                    "revenue": [round(usd(v) / 1000, 1) for v in prod_rev]},
    "hourly": {"labels": [f"{h}:00" for h in hourly_rev.index],
               "revenue": [round(usd(v) / 1000, 1) for v in hourly_rev]},
    "payments": {"labels": list(grouped_pay.keys()),
                 "revenue": [round(usd(v) / 1000, 1) for v in grouped_pay.values()]},
    "districts": {"labels": district_labels,
                  "revenue": [round(usd(v) / 1000, 1) for v in district_rev]},
    "tiers": {"labels": tier_counts.index.tolist(), "counts": tier_counts.tolist()},
    "weekday": {"labels": wd_order,
                "revenue": [round(usd(v) / 1000, 1) for v in weekday_rev]},
}

# ----------------------------------------------------------------
# HTML dashboard (self-contained, Chart.js + Google Fonts via CDN)
# ----------------------------------------------------------------
html = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coffee Chain — Sales Analytics Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
<style>
  :root{
    --bg:#0b0f16; --panel:#111826; --panel2:#151d2e; --border:#232d42;
    --text:#eef2f8; --muted:#8b95a9;
    --amber:#f5a524; --orange:#ff8c42; --cream:#f3d9a4;
    --green:#34d399; --blue:#60a5fa; --purple:#a78bfa;
    --grad:linear-gradient(135deg,#ff8c42,#f5a524);
  }
  *{margin:0;padding:0;box-sizing:border-box;font-family:'Outfit',system-ui,sans-serif}
  body{background:
      radial-gradient(1100px 520px at 90% -12%, rgba(255,140,66,.13), transparent 60%),
      radial-gradient(900px 480px at -8% 108%, rgba(245,165,36,.07), transparent 60%),
      var(--bg);
    color:var(--text); padding:36px 44px; min-height:100vh}

  /* ---------- Header ---------- */
  header{display:flex;justify-content:space-between;align-items:center;margin-bottom:30px;flex-wrap:wrap;gap:18px}
  .brand{display:flex;align-items:center;gap:16px}
  .logo{width:54px;height:54px;border-radius:16px;background:var(--grad);
    display:flex;align-items:center;justify-content:center;font-size:28px;
    box-shadow:0 8px 24px rgba(255,140,66,.35)}
  h1{font-size:27px;font-weight:800;letter-spacing:.2px;line-height:1.15}
  h1 span{background:var(--grad);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
  .subtitle{color:var(--muted);font-size:13.5px;margin-top:5px;font-weight:500}
  .badges{display:flex;gap:7px;flex-wrap:wrap;margin-top:9px}
  .badge{font-size:11px;padding:4px 11px;border-radius:999px;border:1px solid var(--border);
    background:var(--panel);color:var(--cream);font-weight:600;letter-spacing:.3px}
  .author{display:flex;align-items:center;gap:13px;background:var(--panel);
    border:1px solid var(--border);border-radius:16px;padding:12px 20px}
  .avatar{width:46px;height:46px;border-radius:50%;background:var(--grad);
    display:flex;align-items:center;justify-content:center;font-weight:800;
    font-size:17px;color:#1a1207;letter-spacing:.5px}
  .author .name{font-weight:700;font-size:15px}
  .author .date{color:var(--muted);font-size:12.5px;margin-top:2px}

  /* ---------- KPI cards ---------- */
  .grid{display:grid;grid-template-columns:repeat(6,1fr);gap:16px;margin-bottom:16px}
  .kpi{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--border);
    border-radius:18px;padding:20px;position:relative;overflow:hidden;
    transition:transform .2s ease, border-color .2s ease}
  .kpi:hover{transform:translateY(-4px);border-color:#3a4a6b}
  .kpi::before{content:'';position:absolute;top:0;left:0;width:100%;height:3px;background:var(--grad)}
  .icon{width:38px;height:38px;border-radius:11px;display:flex;align-items:center;justify-content:center;
    font-size:18px;margin-bottom:12px;background:rgba(245,165,36,.12);border:1px solid rgba(245,165,36,.25)}
  .kpi .label{font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:var(--muted);font-weight:600}
  .kpi .value{font-size:25px;font-weight:800;margin-top:7px;color:#fff;white-space:nowrap}
  .kpi .delta{font-size:12.5px;margin-top:7px;font-weight:700;display:inline-flex;align-items:center;
    gap:4px;padding:3px 9px;border-radius:999px}
  .up{color:var(--green);background:rgba(52,211,153,.1)}
  .down{color:#f87171;background:rgba(248,113,113,.1)}

  /* ---------- Charts ---------- */
  .charts{display:grid;grid-template-columns:repeat(12,1fr);gap:16px}
  .card{background:var(--panel);border:1px solid var(--border);border-radius:18px;padding:22px;
    transition:border-color .2s ease}
  .card:hover{border-color:#33415e}
  .card h2{font-size:14.5px;font-weight:700;color:var(--text);margin-bottom:16px;display:flex;align-items:center;gap:9px}
  .card h2::before{content:'';width:4px;height:17px;border-radius:3px;background:var(--grad);flex-shrink:0}
  .chart-box{position:relative;height:290px}
  .chart-box.sm{height:250px}
  .span12{grid-column:span 12}.span7{grid-column:span 7}.span5{grid-column:span 5}
  .span4{grid-column:span 4}

  footer{margin-top:26px;text-align:center;color:var(--muted);font-size:12.5px;line-height:1.8}
  footer b{color:var(--cream)}
  @media(max-width:1150px){
    body{padding:24px}
    .grid{grid-template-columns:repeat(3,1fr)}
    .span12,.span7,.span5,.span4{grid-column:span 12}
  }
</style>
</head>
<body>

<header>
  <div class="brand">
    <div class="logo">&#9749;</div>
    <div>
      <h1>Coffee Chain — <span>Sales Analytics</span></h1>
      <div class="subtitle">Sep 2025 – Aug 2026 · 1,000 stores · 12 months of simulated transactions</div>
      <div class="badges">
        <span class="badge">Airflow</span><span class="badge">PySpark</span><span class="badge">Delta Lake</span>
        <span class="badge">MinIO S3</span><span class="badge">Kafka CDC</span><span class="badge">Redis</span>
        <span class="badge">PyDeequ DQ</span>
      </div>
    </div>
  </div>
  <div class="author">
    <div class="avatar">AP</div>
    <div>
      <div class="name">Arun Prajapti</div>
      <div class="date">20 Aug 2026</div>
    </div>
  </div>
</header>

<div class="grid">
  <div class="kpi"><div class="icon">&#128176;</div><div class="label">Total Revenue</div><div class="value" id="k-rev"></div><div class="delta up" id="k-mom"></div></div>
  <div class="kpi"><div class="icon">&#129534;</div><div class="label">Total Orders</div><div class="value" id="k-ord"></div></div>
  <div class="kpi"><div class="icon">&#128200;</div><div class="label">Avg Order Value</div><div class="value" id="k-aov"></div></div>
  <div class="kpi"><div class="icon">&#127869;</div><div class="label">Items Sold</div><div class="value" id="k-items"></div></div>
  <div class="kpi"><div class="icon">&#128100;</div><div class="label">Active Customers</div><div class="value" id="k-cust"></div></div>
  <div class="kpi"><div class="icon">&#127978;</div><div class="label">Stores · Products</div><div class="value" id="k-stores"></div></div>
</div>

<div class="charts">
  <div class="card span12"><h2>Monthly Revenue &amp; Orders Trend</h2><div class="chart-box"><canvas id="c-trend"></canvas></div></div>

  <div class="card span4"><h2>Revenue by Category</h2><div class="chart-box sm"><canvas id="c-cat"></canvas></div></div>
  <div class="card span4"><h2>Top 10 Products by Revenue</h2><div class="chart-box sm"><canvas id="c-prod"></canvas></div></div>
  <div class="card span4"><h2>Payment Methods</h2><div class="chart-box sm"><canvas id="c-pay"></canvas></div></div>

  <div class="card span7"><h2>Revenue by Hour of Day</h2><div class="chart-box sm"><canvas id="c-hour"></canvas></div></div>
  <div class="card span5"><h2>Weekday Revenue Pattern</h2><div class="chart-box sm"><canvas id="c-week"></canvas></div></div>

  <div class="card span7"><h2>Revenue by District — Top 8</h2><div class="chart-box sm"><canvas id="c-dist"></canvas></div></div>
  <div class="card span5"><h2>Customer Tiers</h2><div class="chart-box sm"><canvas id="c-tier"></canvas></div></div>
</div>

<footer>
  End-to-end data platform: MySQL → Airflow · PySpark ETL → Bronze/Silver Parquet on MinIO → Gold Delta Lake (SCD-2)<br>
  Realtime CDC: Debezium → Kafka → Redis · Data quality gates via PyDeequ · Visualized with Python + Chart.js<br>
  <b>Arun Prajapti</b> &nbsp;·&nbsp; 20 Aug 2026
</footer>

<script>
const D = __DATA__;

const fmtM = v => '$' + v.toLocaleString('en-US', {maximumFractionDigits:1}) + 'M';
const fmtK = v => '$' + v.toLocaleString('en-US', {maximumFractionDigits:1}) + 'K';
const fmtInt = v => v.toLocaleString('en-US');

document.getElementById('k-rev').textContent = fmtM(D.kpis.revenue/1e6);
document.getElementById('k-mom').textContent =
  (D.kpis.revMom >= 0 ? '\u25B2 +' : '\u25BC ') + Math.abs(D.kpis.revMom) + '% MoM';
document.getElementById('k-mom').className = 'delta ' + (D.kpis.revMom >= 0 ? 'up' : 'down');
document.getElementById('k-ord').textContent = fmtInt(D.kpis.orders);
document.getElementById('k-aov').textContent = '$' + D.kpis.aov.toFixed(2);
document.getElementById('k-items').textContent = fmtInt(D.kpis.items);
document.getElementById('k-cust').textContent = fmtInt(D.kpis.customers);
document.getElementById('k-stores').textContent = D.kpis.stores + ' \u00B7 ' + D.kpis.products;

Chart.defaults.color = '#8b95a9';
Chart.defaults.borderColor = '#232d42';
Chart.defaults.font.family = "'Outfit', system-ui, sans-serif";
Chart.defaults.font.size = 12;

const AMBER='#f5a524', ORANGE='#ff8c42', CREAM='#f3d9a4', BLUE='#60a5fa',
      GREEN='#34d399', PURPLE='#a78bfa', PINK='#f472b6';
const PALETTE=[ORANGE,AMBER,CREAM,BLUE,GREEN,PURPLE,PINK,'#94a3b8'];

/* Monthly trend: revenue bars + orders line */
new Chart(document.getElementById('c-trend'), {
  data:{ labels:D.monthly.labels, datasets:[
    {type:'bar', label:'Revenue ($ thousands)', data:D.monthly.revenue,
     backgroundColor:'rgba(255,140,66,.5)', borderColor:ORANGE, borderWidth:1.5,
     borderRadius:8, yAxisID:'y', maxBarThickness:42},
    {type:'line', label:'Orders', data:D.monthly.orders, borderColor:BLUE,
     backgroundColor:'rgba(96,165,250,.1)', fill:true, tension:.35,
     pointRadius:3, pointBackgroundColor:BLUE, borderWidth:2.5, yAxisID:'y1'}
  ]},
  options:{responsive:true, maintainAspectRatio:false, interaction:{mode:'index',intersect:false},
    plugins:{legend:{labels:{usePointStyle:true,pointStyle:'circle',padding:18}}},
    scales:{y:{ticks:{callback:v=>'$'+v+'K'}, grid:{color:'#1a2336'}},
            y1:{position:'right', grid:{drawOnChartArea:false}}}}
});

new Chart(document.getElementById('c-cat'), {
  type:'doughnut',
  data:{labels:D.categories.labels, datasets:[{data:D.categories.revenue,
    backgroundColor:PALETTE, borderColor:'#111826', borderWidth:4, hoverOffset:8}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'60%',
    plugins:{legend:{position:'right', labels:{usePointStyle:true,pointStyle:'circle',padding:12}},
      tooltip:{callbacks:{label:c=>c.label+': '+fmtK(c.parsed)}}}}
});

new Chart(document.getElementById('c-prod'), {
  type:'bar',
  data:{labels:D.topProducts.labels, datasets:[{data:D.topProducts.revenue,
    backgroundColor:AMBER, borderRadius:6, maxBarThickness:14}]},
  options:{indexAxis:'y', responsive:true, maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{callback:v=>'$'+v+'K'}, grid:{color:'#1a2336'}}, y:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-pay'), {
  type:'doughnut',
  data:{labels:D.payments.labels, datasets:[{data:D.payments.revenue,
    backgroundColor:[CREAM,BLUE,ORANGE], borderColor:'#111826', borderWidth:4, hoverOffset:8}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'60%',
    plugins:{legend:{position:'bottom', labels:{usePointStyle:true,pointStyle:'circle',padding:14}},
      tooltip:{callbacks:{label:c=>c.label+': '+fmtK(c.parsed)}}}}
});

new Chart(document.getElementById('c-hour'), {
  type:'line',
  data:{labels:D.hourly.labels, datasets:[{data:D.hourly.revenue,
    borderColor:GREEN, backgroundColor:'rgba(52,211,153,.14)', fill:true, tension:.4,
    pointRadius:2.5, pointBackgroundColor:GREEN, borderWidth:2.5}]},
  options:{responsive:true, maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{maxTicksLimit:9}, grid:{display:false}}, y:{ticks:{callback:v=>'$'+v+'K'}, grid:{color:'#1a2336'}}}}
});

new Chart(document.getElementById('c-week'), {
  type:'bar',
  data:{labels:D.weekday.labels, datasets:[{data:D.weekday.revenue,
    backgroundColor:D.weekday.labels.map(d=>['Sat','Sun'].includes(d)?ORANGE:'rgba(245,165,36,.45)'),
    borderRadius:7, maxBarThickness:34}]},
  options:{responsive:true, maintainAspectRatio:false, plugins:{legend:{display:false}},
    scales:{y:{ticks:{callback:v=>'$'+v+'K'}, grid:{color:'#1a2336'}}, x:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-dist'), {
  type:'bar',
  data:{labels:D.districts.labels, datasets:[{data:D.districts.revenue,
    backgroundColor:PURPLE, borderRadius:6, maxBarThickness:14}]},
  options:{indexAxis:'y', responsive:true, maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{callback:v=>'$'+v+'K'}, grid:{color:'#1a2336'}}, y:{grid:{display:false}}}}
});

new Chart(document.getElementById('c-tier'), {
  type:'doughnut',
  data:{labels:D.tiers.labels.map(t=>t[0].toUpperCase()+t.slice(1)), datasets:[{data:D.tiers.counts,
    backgroundColor:['#94a3b8','#60a5fa','#ff8c42','#f5a524'], borderColor:'#111826',
    borderWidth:4, hoverOffset:8}]},
  options:{responsive:true, maintainAspectRatio:false, cutout:'60%',
    plugins:{legend:{position:'right', labels:{usePointStyle:true,pointStyle:'circle',padding:12}}}}
});
</script>
</body>
</html>
"""

html = html.replace("__DATA__", json.dumps(data))

OUT_HTML.write_text(html, encoding="utf-8")
print(f"Dashboard written to: {OUT_HTML}")
