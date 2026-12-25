import argparse
import json
import os
from pathlib import Path
import pandas as pd

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


REQUIRED_KEYS = {"key_findings", "evidence_fields", "recommended_action"}
DEFAULT_DATA_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
    / "consumer_electronics_sales_data.csv"
)


def build_summary_context(
    data_path: str | Path = DEFAULT_DATA_PATH,
    group_col: str | None = None,
    group_val: str | None = None,
    n: int = 10,
) -> dict:
    """Select exactly `n` source-derived ODD records and build truthful summary_context."""
    path = Path(data_path)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found at {path}")

    df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)

    if group_col and group_val is not None:
        if group_col not in df.columns:
            raise ValueError(f"Column '{group_col}' not found in dataset.")
        filtered = df[df[group_col].astype(str) == str(group_val)]
        selection_label = f"{group_col}={group_val}"
    else:
        filtered = df
        selection_label = "all_records"

    if len(filtered) < n:
        raise ValueError(
            f"Requested {n} records for '{selection_label}', but only {len(filtered)} found."
        )

    sample_df = filtered.head(n)

    return {
        "selection": selection_label,
        "record_count": int(len(sample_df)),
        "available_fields": list(sample_df.columns),
        "aggregates": {
            "categories": sorted(sample_df["ProductCategory"].dropna().unique().tolist()),
            "brands": sorted(sample_df["ProductBrand"].dropna().unique().tolist()),
            "price_min": round(float(sample_df["ProductPrice"].min()), 2),
            "price_max": round(float(sample_df["ProductPrice"].max()), 2),
            "price_mean": round(float(sample_df["ProductPrice"].mean()), 2),
            "satisfaction_mean": round(float(sample_df["CustomerSatisfaction"].mean()), 2),
            "purchase_intent_rate": round(float(sample_df["PurchaseIntent"].mean()), 3),
            "purchase_intent_count": int(sample_df["PurchaseIntent"].sum()),
        },
        "records": sample_df.to_dict(orient="records"),
    }


def validate_output(raw_text: str, valid_fields: set[str]) -> dict:
    """Strictly validate JSON structure, key set, value types, and evidence_fields."""
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("LLM output must be a JSON object.")

    keys = set(data.keys())
    if keys != REQUIRED_KEYS:
        missing = sorted(REQUIRED_KEYS - keys)
        extra = sorted(keys - REQUIRED_KEYS)
        raise ValueError(
            f"Invalid JSON keys. Missing: {missing}, Extra: {extra}"
        )

    if (
        not isinstance(data["key_findings"], list)
        or not data["key_findings"]
        or not all(isinstance(x, str) and x.strip() for x in data["key_findings"])
    ):
        raise ValueError("'key_findings' must be a non-empty list of non-empty strings.")

    if (
        not isinstance(data["evidence_fields"], list)
        or not data["evidence_fields"]
        or not all(isinstance(x, str) and x.strip() for x in data["evidence_fields"])
    ):
        raise ValueError("'evidence_fields' must be a non-empty list of non-empty strings.")

    unknown_fields = sorted(set(data["evidence_fields"]) - valid_fields)
    if unknown_fields:
        raise ValueError(
            f"'evidence_fields' contains non-source fields: {unknown_fields}"
        )

    if (
        not isinstance(data["recommended_action"], str)
        or not data["recommended_action"].strip()
    ):
        raise ValueError("'recommended_action' must be a non-empty string.")

    return data


def run_llm_inference(summary_context: dict) -> dict:
    """Call GitHub Models or Microsoft Foundry (Azure AI Studio) via env-based auth."""
    api_key = (
        os.getenv("GITHUB_TOKEN")
        or os.getenv("AZURE_OPENAI_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )
    base_url = os.getenv("LLM_BASE_URL", "https://models.inference.ai.azure.com")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    if not api_key:
        raise EnvironmentError(
            "Missing API key. Set GITHUB_TOKEN (for GitHub Models) or "
            "AZURE_OPENAI_API_KEY / OPENAI_API_KEY in your environment."
        )

    valid_fields = set(summary_context["available_fields"])
    record_count = summary_context["record_count"]

    system_prompt = (
        "You are a factual retail analytics assistant. "
        "Respond ONLY with a valid JSON object containing exactly these three keys: "
        "'key_findings' (non-empty list of strings), "
        "'evidence_fields' (non-empty list of exact native field names from available_fields), "
        "and 'recommended_action' (non-empty string). "
        "Do NOT include any extra keys. "
        "STRICT RULE: Do NOT invent customer review quotations, customer comments, "
        "or sensor measurements. Ground every statement strictly in summary_context."
    )

    user_prompt = (
        f"Summarise the following {record_count} structured, source-derived consumer "
        "electronics records and their truthful aggregates:\n\n"
        f"{json.dumps(summary_context, indent=2)}"
    )

    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url)
    response = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        max_tokens=400,
    )

    raw_output = response.choices[0].message.content
    return validate_output(raw_output, valid_fields)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Summarise N source-derived ODD records via LLM.")
    parser.add_argument("--data", default=str(DEFAULT_DATA_PATH), help="Path to CSV/Parquet dataset")
    parser.add_argument("--group-col", default=None, help="Optional column to filter by (e.g., ProductCategory)")
    parser.add_argument("--group-val", default=None, help="Optional value to filter for (e.g., Smartphones)")
    parser.add_argument("--n", type=int, default=10, help="Exact number of records to summarise")
    args = parser.parse_args()

    context = build_summary_context(
        data_path=args.data,
        group_col=args.group_col,
        group_val=args.group_val,
        n=args.n,
    )
    result = run_llm_inference(context)
    print(json.dumps(result, indent=2))
    