# GlobalMart Omnichannel Intelligence Platform (`6DATA006W.1` CW2)

## 1. Student & Track Allocation

| Field | Detail |
| :--- | :--- |
| **Module** | `6DATA006W.1` – Big Data Analytics |
| **Student ID** | `w2052159` |
| **Terminal Digit ($D_0$)** | `9` |
| **Allocated Track** | **Track ODD** – Consumer Electronics Sales & Purchase Intention |
| **Azure Region / Resource Group** | `Korea Central` / `rg-bigdata-cw2` |
| **Video Demonstration** | `https://drive.google.com/file/d/1YjR2UaUyR8TGWDo1hQZzZmI5F5oI-5Yi/view?usp=drive_link` |

---

## 2. Dataset Provenance (Unmodified Native Source)

The raw dataset is retained unmodified under `Data/raw/`.

| Attribute | Value |
| :--- | :--- |
| **Dataset Title** | Predict Consumer Electronics Sales Dataset |
| **Publisher** | `rabieelkharoua` |
| **Official Kaggle URL** | https://www.kaggle.com/datasets/rabieelkharoua/consumer-electronics-sales-dataset |
| **File Name** | `consumer_electronics_sales_data.csv` |
| **Row Count** | `9,000` observations |
| **Date Accessed** | `2026-12-15` |
| **Stated Licence** | `Attribution 4.0 International` |
| **Native Columns (9)** | `ProductID`, `ProductCategory`, `ProductBrand`, `ProductPrice`, `CustomerAge`, `CustomerGender`, `PurchaseFrequency`, `CustomerSatisfaction`, `PurchaseIntent` |
| **Binary Target Label** | `PurchaseIntent` (`0` = no purchase intent, `1` = positive purchase intent) |


---

## 3. Derived-Field & Synthetic-Data Provenance

To strictly separate native Kaggle observations from coursework-engineered artefacts, the table below documents all derived columns, synthetic batches, and simulated streaming telemetry:

| Phase / Artefact | Field / Mechanism | Origin & Engineering Rule |
| :--- | :--- | :--- |
| **Phase 1 – Bronze** | `ingest_timestamp`, `source_file` | Added at ingestion for lineage and auditability; native columns preserved unaltered. |
| **Phase 1 – Silver** | `record_id`, `product_id`, `category`, `primary_metric`, `secondary_metric`, `target_label` | Mapped directly from native attributes (`ProductID`, `ProductCategory`, `ProductPrice`, `CustomerSatisfaction`, `PurchaseIntent`). |
| **Phase 1 – Silver** | `event_timestamp` | **Synthetic (deterministic):** Native dataset contains no timestamps; deterministic event dates were generated from a fixed seed. |
| **Phase 1 – Silver** | `summary_context` | **Derived factual text:** Constructed deterministically from native brand, category, price, and satisfaction fields (no native customer reviews exist). |
| **Phase 1 – SCD Type 2** | `Dim_ProductState` (`scd_value`, `is_current`, `valid_from`, `valid_to`) | **Synthetic change batch:** Ordered, deterministic price updates applied to up to 500 distinct products via atomic Delta `MERGE` while keeping base Kaggle data intact. |
| **Phase 2 – Streaming** | `event_id`, `event_type`, `metric_value`, `latency_ms`, `event_timestamp` | **Simulated clickstream:** Replayed `view`, `cart`, and `purchase` events at 5–20 events/sec. `metric_value = (CustomerSatisfaction - 3) / 2` (range `[-1, 1]`), `latency_ms` is simulated page-response latency, and `event_timestamp` is generated from the replay-start time. |
| **Phase 2 – Alerts** | `AvgMetricValue < 0` | Coursework alert threshold for low normalised customer satisfaction (not an observed operational policy). |

---

## 4. Repository Structure

```text
BDA CW2/
├── .github/
│   └── workflows/
│       └── evaluate.yml              # GitHub Actions CI: flake8 lint + pytest schema/grounding tests
├── Data/
│   └── raw/
│       └── consumer_electronics_sales_data.csv
├── phase1_lakehouse/                 # Medallion Delta Lake (ADLS Gen2), SCD Type 2 MERGE, RDD vs Catalyst
├── phase2_streaming/                 # Async Event Hubs producer, ASA 10s tumbling window, Blob-trigger Function
├── phase3_serving/                   # Cosmos DB bulk upsert & RU benchmark, ADX KQL queries, Streamlit app.py
├── phase4_mlops/                     # AutoML config, llm_inference.py, test_guardrails.py, test_llm_schema.py
├── requirements.txt
└── README.md
```

---

## 5. Setup & Execution Instructions

### Prerequisites
* Python 3.10+
* Microsoft Azure subscription (resources deployed in `Korea Central` under `rg-bigdata-cw2`)
* Installed dependencies: `pip install -r requirements.txt`

### Phase 3: Running the Local Streamlit Dashboard
```powershell
cd phase3_serving

# Activate virtual environment (Windows PowerShell)
Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process
.\.venv\Scripts\Activate.ps1

# Set Cosmos DB credentials (retrieved from Azure Portal -> cosmos-bigdata-cw2-2052 -> Keys)
$env:COSMOS_ENDPOINT="https://cosmos-bigdata-cw2-2052.documents.azure.com:443/"
$env:COSMOS_KEY="<your-cosmos-primary-or-readonly-key>"

# Launch dashboard
streamlit run app.py
```
*(If `COSMOS_ENDPOINT` or `COSMOS_KEY` are omitted, `app.py` falls back to the exported Gold Parquet backup.)*

### Phase 4: LLM Summarisation, Guardrail Tests & CI/CD
```powershell
# Set Microsoft Foundry / Azure OpenAI environment variables
$env:AZURE_OPENAI_API_KEY="<your-api-key>"
$env:LLM_BASE_URL="https://foundry-globalmart-odd.services.ai.azure.com/openai/v1/"
$env:LLM_MODEL="gpt-4.1-mini"

# Generate structured JSON summary for 10 source-derived records
python phase4_mlops/llm_inference.py

# Run Content Safety guardrail test suite (8/8 benign & adversarial prompts)
python phase4_mlops/test_guardrails.py

# Run offline schema, grounding, and secret-hygiene tests (also run in GitHub Actions)
pytest phase4_mlops/test_llm_schema.py
```

---

## 6. Key Results Summary

* **Phase 3 – ADX Data Volume:** `9,000` deduplicated rows verified in `globalmart_odd_db / ElectronicsSales`.
* **Phase 4.1 – AutoML Classification (`PurchaseIntent`):** `0.9531` Accuracy, `0.9543` Weighted AUC, `0.9531` Weighted F1 (`TN=3,663`, `FP=239`, `FN=183`, `TP=4,915`).
* **Phase 4.2 – Grounded LLM Output:** Verified strict JSON schema (`key_findings`, `evidence_fields`, `recommended_action`) via `gpt-4.1-mini`.
* **Phase 4.3 – Guardrails & CI/CD:** `8/8` pass rate on `DefaultV2` content safety tests (`Hate`, `Violence`, `Sexual`, `Self-Harm`); green GitHub Actions workflow (`evaluate.yml`).
