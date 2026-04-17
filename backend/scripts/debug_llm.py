# backend/scripts/debug_llm.py

from app.core.llm_client import run_llm
from app.schemas.common_enums import LLMRunType
from app.schemas.llm.analysis_report_schema import AnalysisReportOutput


def main():
    dummy_input = {
        "session_id": 1,
        "experiment_id": 42,
        "detail_level": "full",
        "language": "en",
        "context": {
            "problem": {
                "task_type": "classification",
                "target_column": "churn",
            },
            "experiment": {
                "models": [
                    {"name": "logistic_regression", "metric": 0.78},
                    {"name": "random_forest_classifier", "metric": 0.82},
                ]
            },
        },
    }

    output_json, usage, input_hash = run_llm(
        run_type=LLMRunType.report,   # ← ここ超重要
        input_json=dummy_input,
        schema=AnalysisReportOutput,
        prompt_version="v1",
        model_name="gpt-4.1-mini",
    )

    print("=== INPUT_HASH ===")
    print(input_hash)

    print("=== OUTPUT_JSON ===")
    print(output_json)

    print("=== USAGE ===")
    print(usage)


if __name__ == "__main__":
    main()
