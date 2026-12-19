---
name: run-aiarch-pipeline
description: >-
  Run and test the integrated end-to-end AI Architecture sample pipeline
  (Ingestion, RBAC Hybrid RAG, Voice ASR/TTS, MCP ERP, Temporal Saga, persisted
  traces/logs/memory snapshots, and automated CI/CD verification tests).
---

# Run AIArch Integrated Pipeline, Observability Inspector & Tests

Use this skill whenever the user invokes `/run-aiarch-pipeline` or asks to run/test the integrated Task 3 AI Architecture sample pipeline.

## Execution Steps

1. Run the unified end-to-end demo pipeline (persists `logs/traces.jsonl`, `logs/pipeline_events.log`, `logs/memory_snapshots.json`, and `logs/model_registry_metrics.json`):
   ```powershell
   python "D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\sample_implementation\integrated_pipeline_runner.py"
   ```

2. Run the Observability Inspector to display persisted models, weights, tunings, precision/recall improvements, memory snapshots, and query traces:
   ```powershell
   python "D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\sample_implementation\inspect_observability.py"
   ```

3. Run the full automated integration & safety test suite:
   ```powershell
   python -m unittest discover -s "D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\sample_implementation" -p "test_*.py" -v
   ```

4. Report the exact observed output, persisted log/trace paths, and test pass/fail counts.
