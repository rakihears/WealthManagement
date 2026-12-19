# Sample Integrated Reference Implementation — How to Use

This folder contains both **production-library blueprints** (`01`–`04`) and a **zero-dependency runnable multi-agent pipeline** (`integrated_pipeline_runner.py` + `test_integrated_pipeline.py`) that executes Stages 1–19 with full stage-by-stage trace spans.

---

## Quick Start (How to Run & Test)

### Option 1: Using the `/` Command in Chat
Type **`/run-aiarch-pipeline`** in the chat UI. It automatically runs the full multi-agent demo and all 6 verification tests.

### Option 2: Run Manually in Terminal
```powershell
# 1. Run the multi-agent pipeline with full stage-by-stage trace spans
python "D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\sample_implementation\integrated_pipeline_runner.py"

# 2. Run all 6 automated safety, RBAC, Temporal rollback, and end-to-end tests
python -m unittest discover -s "D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\sample_implementation" -p "test_*.py" -v
```

---

## Multi-Agent Architecture Inside `integrated_pipeline_runner.py`
1. **`VectorDBAgent`** — Owns Stages 1–5 (PII redaction, Parent-Child chunking, Dense+Sparse vectorization) & Stages 9–11 (RBAC Pre-Filtering, Weighted Hybrid Search, Reranking, Parent Hydration).
2. **`GuardrailAgent`** — Screens for prompt injection and PII before routing.
3. **`SupervisorRouterAgent`** — Routes queries to `RAG_QA`, `ERP_ACTION`, or `HYBRID`.
4. **`ERPMCPAgent`** — Exposes read (`catalog_lookup`) and idempotent write (`add_to_cart`) tools with mandatory HITL confirmation.
5. **`TemporalSagaEngine`** — Executes `reserve_inventory -> charge_payment -> create_shipment` with compensating rollback on failure.
6. **`KVPromptAndVoiceAgent`** — Builds static-first KV-cache-friendly prompts and sentence-chunked TTS output.

---

## Production Library Blueprints (Swapping Local Adapters for Prod)
- [`01_ingestion_vectordb.py`](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/sample_implementation/01_ingestion_vectordb.py) — Real `Qdrant` + `BGE-M3` (`TEI`) + `Microsoft Presidio`
- [`02_mcp_erp_server.py`](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/sample_implementation/02_mcp_erp_server.py) — Real `FastMCP` + `Temporal` Python SDK
- [`03_langgraph_rag_voice_agent.py`](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/sample_implementation/03_langgraph_rag_voice_agent.py) — Real `LangGraph` + `vLLM` APC + `BGE-Reranker-v2-M3` + `Langfuse`
- [`04_cicd_eval_harness.yaml`](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/sample_implementation/04_cicd_eval_harness.yaml) — Real `GitHub Actions` + `DVC` + `RAGAS` + `Promptfoo` + `MLflow` + `Argo Rollouts`
