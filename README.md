# ☕ Coffee Chain — End-to-End Data Platform

A production-style data engineering platform for a coffee chain, covering both **batch analytics** and **real-time streaming**.

**Prepared by:** Arun Prajapti · 20 Aug 2026

## Architecture

### Batch Pipeline (Medallion Architecture)
```
MySQL → Airflow (orchestration) → PySpark ETL → MinIO S3 (Bronze/Silver Parquet)
      → Gold Delta Lake (SCD-2 dimensions + fact tables) → Data quality gates (PyDeequ)
```

### Real-Time Pipeline
```
MySQL CDC → Debezium → Kafka (2 brokers) → Python consumers → Redis
          → Order assembly & product recommendations → Prometheus/Grafana monitoring
```

## Tech Stack

| Layer | Tools |
|---|---|
| Orchestration | Apache Airflow |
| Processing | PySpark (Spark 3.5.1) |
| Storage | MinIO (S3), Delta Lake |
| Streaming | Debezium CDC, Apache Kafka, Redis |
| Monitoring | Prometheus, Grafana |
| Data Quality | PyDeequ |
| Dashboard | Python + Chart.js (`dashboard/`) |

## Project Structure

```
├── airflow/dags/            # Daily batch DAG (bronze → silver → gold)
├── scripts/
│   ├── batch/               # Medallion ETL: bronze/silver/gold Spark jobs + DQ checks
│   ├── database/            # MySQL setup, data generator, Redis cache loader
│   └── real-time/           # Debezium connector config, Kafka consumers
├── dashboard/               # Sales analytics dashboard (HTML) + builder script
├── data/                    # Dimension datasets (customers, stores, products…)
├── docker-compose-batch.yaml
└── docker-compose-realtime.yaml
```

## Quick Start — Dashboard

The sales analytics dashboard runs standalone with no infrastructure required:

```bash
python dashboard/build_dashboard.py
# then open dashboard/coffee_dashboard.html in your browser
```

It simulates 12 months of orders using the pipeline's business rules, computes KPIs
(revenue, AOV, trends by category/product/hour/store/tier) and renders an interactive chart view.

## Running the Full Pipeline

```bash
# Batch stack: Airflow + Spark + MinIO
docker compose -f docker-compose-batch.yaml up -d

# Realtime stack: Kafka + Debezium + Redis + Prometheus + Grafana
docker compose -f docker-compose-realtime.yaml up -d
```

Configure MySQL credentials in `.env`, create the source tables and load dimensions:

```bash
python scripts/database/create_table.py
python scripts/database/load_static_file.py
python scripts/database/generate_data.py   # streams live orders into MySQL
```

---
© 2026 Arun Prajapti
