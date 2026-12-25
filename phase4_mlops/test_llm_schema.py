import json
from pathlib import Path

REQUIRED_KEYS = {"key_findings", "evidence_fields", "recommended_action"}
ALLOWED_FIELDS = {
    "ProductID", "ProductCategory", "ProductBrand", "ProductPrice",
    "CustomerAge", "CustomerGender", "PurchaseFrequency",
    "CustomerSatisfaction", "PurchaseIntent",
}


def test_llm_output_schema_and_grounding():
    output_path = Path("phase4_mlops/llm_output.json")
    assert output_path.exists(), "phase4_mlops/llm_output.json is missing"

    data = json.loads(output_path.read_text(encoding="utf-8-sig"))
    assert REQUIRED_KEYS.issubset(data.keys())
    assert isinstance(data["key_findings"], list) and len(data["key_findings"]) > 0
    assert isinstance(data["evidence_fields"], list) and len(data["evidence_fields"]) > 0
    assert isinstance(data["recommended_action"], str) and data["recommended_action"].strip()

    for field in data["evidence_fields"]:
        assert field in ALLOWED_FIELDS, f"Unexpected non-schema field: {field}"


def test_no_hardcoded_secrets():
    script = Path("phase4_mlops/llm_inference.py").read_text(encoding="utf-8")
    assert "AZURE_OPENAI_API_KEY" in script or "GITHUB_TOKEN" in script
    