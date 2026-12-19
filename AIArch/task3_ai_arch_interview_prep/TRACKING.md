# TASK 3 — AI Architecture Interview Prep: Production RAG + MCP + Voice + ERP + MLOps

> **Task Folder**: `D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep`
> **Phase**: Planning, Architecture, Specs, Skills & Harness Review (Pre-Implementation)
> **Current Status**: **Ready for Review (Planning & Diagram Complete)**
> **Last Updated**: 2026-11-27T11:44:00+05:30

---

## 1. Deliverables Checklist
- [x] `TRACKING.md` — Task-level query, response, action, correction & status log
- [x] `REQUIREMENTS_AND_SPECS.md` — Functional, non-functional, latency, accuracy & ERP safety specs
- [x] `MODELS_AND_FINETUNING.md` — Complete model inventory, pretraining/fine-tuning (LoRA/QLoRA/DPO/Embeddings/Reranker/ASR/TTS) & integration
- [x] `SKILLS_AND_HARNESS.md` — Agent skills, evaluation harnesses, CI/CD quality gates & pre-implementation review checklist
- [x] `SYSTEM_DESIGN_AND_FLOW.md` — End-to-end architecture, Vector DB chunking/weights/retrieval, MCP+ERP, Voice+RAG & interview Q&A
- [x] `diagrams/ai_architecture_flow.jpg` — Netflix-style uncluttered architecture & pipeline diagram (verified visually)

---

## 2. Query, Response, Action & Correction Log

### Entry #001 — 2026-11-27T11:41:42+05:30
- **User Query**:
  - Create a new folder under `AIArch` for technical AI Architecture interview preparation covering:
    - MCP, RAG, Vector DB storage (chunking, weights, optimizing) & better relevance retrieval on in-house data
    - Applying wholesome knowledge with LLMs and multi-agent orchestration
    - Pretraining, fine-tuning, deploying, maintaining models & agents
    - Full production CI/CD quality pipeline (requirements -> dataset -> train -> verify -> feed knowledge -> high-quality engine)
    - App integrations under RAG pipeline: ERP (Cart/Order), ASR, TTS, Voice Agents
    - List all models used, how fine-tuning is done, and how they are integrated
    - Clear Netflix-style uncluttered diagram as an image (no code syntax) with component icons and tool logos
    - Document requirements specs, all skills, and every harness to review before proceeding.
- **Actions Taken**:
  1. Created dedicated folder `D:\Data\WealthManagement\AIArch\task3_ai_arch_interview_prep\`.
  2. Invoked `image-generator` subagent to produce the Netflix-style uncluttered architecture diagram at `diagrams/ai_architecture_flow.png`.
  3. Created `TRACKING.md`, `REQUIREMENTS_AND_SPECS.md`, `MODELS_AND_FINETUNING.md`, `SKILLS_AND_HARNESS.md`, and `SYSTEM_DESIGN_AND_FLOW.md`.
  4. Updated root `D:\Data\WealthManagement\AIArch\TRACKING.md` to register Task 3.
- **Corrections Made**:
  - Updated diagram filename references from `.png` to `.jpg` (`ai_architecture_flow.jpg`).
  - Embedded the architecture diagram directly in `SYSTEM_DESIGN_AND_FLOW.md` and in the chat response after the user reported not seeing it.
- **Agent Response**: Presented all Task 3 deliverables and embedded the architecture diagram inline.

### Entry #002 — 2026-11-27T11:46:20+05:30
- **User Query**: Requested a more specific, sequential stage-by-stage map with exact production tools for each stage, plus additional specific sub-flow diagrams for each application/task/use case (not just high-level highlights).
- **Actions Taken**:
  1. Invoked 3 `image-generator` subagents to create dedicated, detailed sub-flow diagrams:
     - Sub-Flow 1: Knowledge Ingestion, Vector DB Optimization & Hybrid Retrieval Pipeline
     - Sub-Flow 2: Voice Agent + RAG + MCP ERP (Cart & Order) Transactional Flow
     - Sub-Flow 3: Model Lifecycle (Pretraining/Fine-Tuning) & Production CI/CD Quality Pipeline
  2. Expanded `SYSTEM_DESIGN_AND_FLOW.md` with exact sequential stage-by-stage production implementation specs, tool configurations, and all 3 sub-flow diagrams.
- **Corrections Made**: Upgraded from a single overview diagram + high-level flow to a granular, tool-specific sequential stage map with 3 dedicated use-case sub-flow diagrams.
- **Agent Response**: Generated Sub-Flow 1 (`subflow_1_rag_vectordb.jpg`), Sub-Flow 2 (`subflow_2_voice_mcp_erp.png`), and Sub-Flow 3 (`subflow_3_mlops_cicd.png`).

### Entry #003 — 2026-11-27T11:48:37+05:30
- **User Query**: Asked whether **Temporal** (or related durable workflow orchestration) is used in this architecture.
- **Actions Taken**:
  1. Explained **Temporal**'s role as the durable execution backbone alongside **LangGraph** (conversational/voice state) across ERP Order Sagas, Batch Ingestion, and MLOps Training.
  2. Updated `SYSTEM_DESIGN_AND_FLOW.md` with Q6 (Temporal vs. LangGraph) and embedded all 3 sub-flow diagrams.
  3. Re-rendered `subflow_2_voice_mcp_erp.png` and `subflow_3_mlops_cicd.png` to include Temporal in Stage 5 and fix minor connector-pill overlap.
- **Corrections Made**: Added Temporal explicitly to the ERP Saga layer and documentation; fixed connector arrow routing in Sub-Flow 2 & 3 diagrams.
- **Agent Response**: Answered the Temporal architecture question and embedded all 3 sub-flow diagrams inline.

### Entry #004 — 2026-11-27T11:50:53+05:30
- **User Query**: Asked whether KV Cache, proper Context Engineering, and Prompt Engineering are added.
- **Actions Taken**:
  1. Added Section 3 (*KV Cache, Context Engineering & Prompt Engineering Specs*) to `REQUIREMENTS_AND_SPECS.md` covering vLLM APC / SGLang RadixAttention prefix-stable ordering, FP8 KV-cache quantization, token budgeting, lost-in-the-middle mitigation, sub-agent context isolation, and Langfuse/MLflow versioned voice/text prompts.
  2. Added Q7 to `SYSTEM_DESIGN_AND_FLOW.md` for interview readiness.
- **Corrections Made**: Formalized KV-cache prefix ordering, context budgeting, and prompt versioning as explicit architectural specs rather than implicit assumptions.
- **Agent Response**: Summarized the KV Cache, Context Engineering, and Prompt Engineering additions with file links.

### Entry #005 — 2026-11-27T11:52:55+05:30
- **User Query**: Asked where the unified sequential stage map is.
- **Actions Taken**:
  1. Created `STAGE_MAP.md` containing a single unified sequential map (Stages 1–19 across Offline Ingestion, Runtime Voice/RAG/MCP/Temporal, and MLOps CI/CD) with exact tools, inputs/outputs, and production specs.
  2. Linked `STAGE_MAP.md` at the top of `SYSTEM_DESIGN_AND_FLOW.md`.
- **Corrections Made**: Consolidated the distributed stage tables into one master sequential `STAGE_MAP.md` file for immediate reference.
- **Agent Response**: Provided clickable link to `STAGE_MAP.md` and summarized the 19-stage sequence.

### Entry #006 — 2026-11-27T11:53:53+05:30
- **User Query**: Requested sample full-flow implementations with everything integrated in a proper integrated workflow.
- **Actions Taken**:
  1. Created `sample_implementation/` folder under `task3_ai_arch_interview_prep/` with 4 integrated reference modules:
     - `01_ingestion_vectordb.py` (Presidio PII/ACL, Parent-Child Chunking, BGE-M3 Dense+Sparse, Qdrant HNSW+Quantization)
     - `02_mcp_erp_server.py` (FastMCP Read/Write tools + Temporal OrderFulfillmentSaga with compensating rollback)
     - `03_langgraph_rag_voice_agent.py` (LangGraph + Qdrant RBAC RRF + BGE-Reranker + vLLM Prefix KV-Cache + HITL interrupt + Langfuse)
     - `04_cicd_eval_harness.yaml` (GitHub Actions + DVC + RAGAS + ERP Sandbox + Voice WER + Promptfoo + MLflow + Argo Rollouts)
- **Corrections Made**: None.
- **Agent Response**: Presented all 4 integrated sample implementation files and their end-to-end wiring.

### Entry #007 — 2026-11-27T11:56:11+05:30
- **User Query**: Noted the pipeline wasn't wired as a single runnable end-to-end flow and requested a `/` command to run and test the integrated sample task.
- **Actions Taken**:
  1. Created `integrated_pipeline_runner.py` (single executable end-to-end pipeline connecting Ingestion/PII/ACL, Hybrid Dense+Sparse RAG, Voice ASR/TTS, Guardrails, MCP ERP Read/Write, HITL Gate, Temporal Order Saga with rollback, and KV-Cache static-first prompt).
  2. Created `test_integrated_pipeline.py` (6 automated end-to-end & safety tests).
  3. Created workspace skill `/run-aiarch-pipeline` at `d:\Data\WealthManagement\.agents\skills\run-aiarch-pipeline\SKILL.md`.
  4. Executed both the runner and unit tests.
- **Corrections Made**: Unified the separate reference snippets into one executable, locally testable end-to-end pipeline with automated verification and a `/` command.
- **Agent Response**: Reported test results and `/run-aiarch-pipeline` usage.

### Entry #008 — 2026-11-27T12:07:16+05:30
- **User Query**: Checked whether 5 core AI/GenAI interview & JD requirements are covered.
- **Actions Taken**: Mapped all 5 criteria directly to existing Task 3 deliverables and verified coverage.
- **Corrections Made**: None.
- **Agent Response**: Provided a 5-point coverage matrix with file references and optional interview-depth additions (GPU sizing/unit economics).

### Entry #009 — 2026-11-27T12:07:56+05:30
- **User Query**: Requested a code-level walkthrough of the project to discuss and explain the architecture.
- **Actions Taken**: Prepared an end-to-end code walkthrough covering Ingestion/VectorDB, Hybrid RAG + KV-Cache, MCP + Temporal Saga, and CI/CD Eval Harnesses.
- **Corrections Made**: None.
- **Agent Response**: Walked through the code modules and opened interactive Q&A discussion.

### Entry #010 — 2026-11-27T14:07:58+05:30
- **User Query**: Noted that flow, traces, explicit `VectorDBAgent`, and "how to use this" were not clearly depicted.
- **Actions Taken**:
  1. Refactored `integrated_pipeline_runner.py` into explicit multi-agent classes (`VectorDBAgent`, `GuardrailAgent`, `SupervisorRouterAgent`, `ERPMCPAgent`, `KVPromptAndVoiceAgent`) with OpenTelemetry/Langfuse-style trace spans (`print_trace_report`) showing per-chunk dense/sparse/hybrid/rerank scores and stage timings.
  2. Updated `test_integrated_pipeline.py` to test `VectorDBAgent` and trace spans (6/6 tests).
  3. Updated `sample_implementation/README.md` with clear "How to Use" instructions.
- **Corrections Made**: Added explicit `VectorDBAgent`, detailed stage-by-stage trace output, and clear usage instructions.
- **Agent Response**: Executed the updated pipeline and tests and presented the full trace output and usage guide.

### Entry #011 — 2026-11-27T14:10:33+05:30
- **User Query**: Asked where the persisted traces/logs files are and noted there were no tools to inspect pipeline, agents, models, weights, tunings, precision/recall improvements, memory snapshots, and queries.
- **Actions Taken**:
  1. Added persistent observability outputs in `sample_implementation/logs/`: `traces.jsonl`, `pipeline_events.log`, `memory_snapshots.json`, and `model_registry_metrics.json`.
  2. Created `inspect_observability.py` CLI tool to inspect all models, weights, tunings, precision/recall/latency improvements, memory snapshots, and persisted query traces.
  3. Added `test_07_observability_files_persisted` to `test_integrated_pipeline.py` (7/7 tests) and updated `/run-aiarch-pipeline` skill.
- **Corrections Made**: Persisted all traces, logs, memory snapshots, and model/eval metrics to disk under `logs/` and added a dedicated inspection tool.
- **Agent Response**: Showed the persisted file paths, inspector output, and 7/7 passing test results.
