import os
import json
import pandas as pd
from azure.cosmos import CosmosClient, exceptions

# 1. Configuration (read from environment variables)
ENDPOINT = os.environ["COSMOS_ENDPOINT"]
KEY = os.environ["COSMOS_KEY"]
DATABASE_NAME = "globalmart_db"
CONTAINER_NAME = "products_odd"

DATA_PATH = "./silver_data/electronics_sales_silver"

client = CosmosClient(ENDPOINT, credential=KEY)
database = client.get_database_client(DATABASE_NAME)
container = database.get_container_client(CONTAINER_NAME)

# 2. Load up to 1,000 curated records
import glob, os
files = sorted(glob.glob(os.path.join(DATA_PATH, "**", "*.parquet"), recursive=True))
dfs = []
for fpath in files:
    part_df = pd.read_parquet(fpath)
    if "category" not in part_df.columns:
        part_name = os.path.basename(os.path.dirname(fpath))
        if "=" in part_name:
            part_df["category"] = part_name.split("=", 1)[1]
    dfs.append(part_df)
df = pd.concat(dfs, ignore_index=True).sample(n=1000, random_state=42).reset_index(drop=True)
print(f"Loaded {len(df)} rows | Columns: {list(df.columns)}")

# 3. Bulk-upsert documents matching the required coursework schema
upserted_count = 0
total_write_ru = 0.0
sample_item = None

for idx, row in df.iterrows():
    # Ensure string id and partition key
    product_id = str(row["product_id"])
    record_id = str(row.get("record_id", f"rec_{idx}"))

    doc = {
        "id": record_id,
        "product_id": product_id,
        "category": str(row["category"]),
        "primary_metric": float(row["primary_metric"]),       # ProductPrice
        "secondary_metric": float(row["secondary_metric"]),   # CustomerSatisfaction (1-5)
        "target_label": int(row["target_label"]),             # PurchaseIntent (0/1)
    }

    container.upsert_item(body=doc)
    # Grab last request charge from headers
    ru = float(container.client_connection.last_response_headers.get("x-ms-request-charge", 0))
    total_write_ru += ru
    upserted_count += 1
    if sample_item is None:
        sample_item = doc

print(f"Upserted {upserted_count} documents | Total Write RU: {total_write_ru:.2f}")

# 4. Inspect cardinality / skew for /product_id vs /category 
print("\n--- Partition Key Cardinality Check ---")
print(f"Unique /product_id values: {df['product_id'].nunique()}")
print(f"Unique /category values:   {df['category'].nunique()}")
print("Top 5 categories by count:\n", df["category"].value_counts().head(5))

# 5. Three-Way RU Benchmark
target_id = sample_item["id"]
target_pk = sample_item["product_id"]

# (a) Point read by id + partition key
item = container.read_item(item=target_id, partition_key=target_pk)
ru_point_read = float(container.client_connection.last_response_headers["x-ms-request-charge"])

# (b) Projected single-partition query
q_single = "SELECT c.id, c.category, c.primary_metric, c.secondary_metric FROM c WHERE c.product_id = @pk"
res_single = list(container.query_items(
    query=q_single,
    parameters=[{"name": "@pk", "value": target_pk}],
    partition_key=target_pk,
    enable_cross_partition_query=False
))
ru_single_partition = float(container.client_connection.last_response_headers["x-ms-request-charge"])

# (c) Cross-partition query filtering on secondary_metric
q_cross = "SELECT c.id, c.product_id, c.category, c.secondary_metric FROM c WHERE c.secondary_metric <= 2"
res_cross = list(container.query_items(
    query=q_cross,
    enable_cross_partition_query=True
))
ru_cross_partition = float(container.client_connection.last_response_headers["x-ms-request-charge"])

print("\n--- 3-Way RU Benchmark Results ---")
print(f"(a) Point read (id + /product_id):        {ru_point_read:.2f} RUs | Docs returned: 1")
print(f"(b) Projected single-partition query:     {ru_single_partition:.2f} RUs | Docs returned: {len(res_single)}")
print(f"(c) Cross-partition query (sat <= 2):     {ru_cross_partition:.2f} RUs | Docs returned: {len(res_cross)}")