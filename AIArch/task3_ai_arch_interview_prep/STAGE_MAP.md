# Master Sequential Stage Map — Production AI Architecture

> **Purpose**: Single, unified sequential map of every stage from Data/Knowledge Ingestion through Real-Time Voice + RAG + MCP + ERP + Temporal Execution to MLOps CI/CD & Drift Recovery.

---

## Phase A: Offline Knowledge & Vector DB Pipeline (Stages 1 – 5)

| Seq | Stage | Exact Production Tools | Input -> Output | Key Production Config / Spec |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Source Extraction** | `Airbyte`, `Docling`, `Unstructured.io`, `Temporal` | Raw PDFs, Confluence, ERP SQL -> Clean Markdown/JSON | Layout-aware table/header parsing; durable Temporal batch jobs |
| **2** | **PII & ACL Tagging** | `Microsoft Presidio`, `OPA / IAM Mapper` | Clean text -> Redacted text + ACL metadata | Attach `tenant_id`, `role_acl`, `updated_at`, `source_type` |
| **3** | **Hierarchical Chunking** | `LlamaIndex` (`HierarchicalNodeParser`) | Redacted docs -> Child (256t) & Parent (1024t) chunks | 15% overlap; prepend doc/section title; parents in `PostgreSQL/Redis` |
| **4** | **Dual Vectorization** | `BGE-M3` on `HuggingFace TEI` | Child chunks -> 1024-d Dense + Sparse BM25 vectors | Single forward pass; fine-tuned with Contrastive InfoNCE loss |
| **5** | **Vector DB Indexing** | `Qdrant` (or `Milvus`) | Vectors + Metadata -> Indexed Collection | HNSW (`m=16`, `ef_construct=200`, `INT8`) + Sparse + Payload Indexes |

---

## Phase B: Real-Time Runtime Execution — Voice, RAG, MCP, ERP & Temporal (Stages 6 – 14)

| Seq | Stage | Exact Production Tools | Input -> Output | Latency / Safety Spec |
| :--- | :--- | :--- | :--- | :--- |
| **6** | **Audio Ingress & VAD** | `LiveKit` (WebRTC), `Silero VAD` | User speech -> 30ms speech frames + Barge-in signal | `< 50ms` VAD; `< 150ms` TTS abort on user interruption |
| **7** | **Streaming ASR** | `Faster-Whisper Large-v3-turbo` / `Deepgram Nova-2` | Audio frames -> Streaming text | `~150ms`; SKU/ERP hotword & phrase biasing enabled |
| **8** | **Guardrails & Routing** | `NeMo Guardrails`, `Llama-Guard-3`, `LangGraph` | User text + JWT -> Safe intent (`RAG_QA`, `ERP_READ`, `ERP_WRITE`, `HYBRID`) | Blocks prompt injection & PII; isolates sub-agent context |
| **9** | **Cache, Rewrite & Pre-Filter** | `Redis` (Semantic Cache), `Qwen 2.5 7B`, `Qdrant` | Query -> Cache hit OR rewritten query + RBAC filter | `cosine > 0.96` cache hit; `tenant_id`/`role_acl` filtered **before** ANN |
| **10** | **Weighted Hybrid Search** | `Qdrant` (`Prefetch` + `RRF`) | Filtered query -> Top-50 candidate chunks | Adaptive `α`: `0.30` (exact SKUs) to `0.75` (conceptual) |
| **11** | **Rerank & Parent Hydration** | `BGE-Reranker-v2-M3` (`TEI`), `Redis/Postgres` | Top-50 children -> Top-5 1024t Parent chunks | Threshold `>= 0.35`; edge-ordered to prevent lost-in-the-middle |
| **12** | **MCP Read & Write + HITL** | `MCP Client`, `erp-catalog/cart/order-mcp`, `LangGraph interrupt()` | Tool call -> Read stock/price OR Staged Cart/Order | `UUIDv4` idempotency key; **mandatory HITL confirmation** before commit |
| **13** | **Durable Order Saga** | `Temporal` Workflow Engine | Confirmed order -> Fulfilled ERP state | `reserve_inventory -> charge_payment -> ship` with auto-rollback |
| **14** | **KV-Cached LLM & TTS Egress** | `vLLM` (APC + FP8 `Llama 3.3 70B`), `Cartesia / Kokoro TTS`, `LiveKit` | Static-first prompt -> Streamed tokens -> WebRTC audio | Prefix KV-cache cuts TTFT 50–80%; `< 500–800ms` total voice turn |

---

## Phase C: Model Lifecycle, Harnesses & Production CI/CD (Stages 15 – 19)

| Seq | Stage | Exact Production Tools | Input -> Output | Quality Gate / Spec |
| :--- | :--- | :--- | :--- | :--- |
| **15** | **Dataset Curation** | `Langfuse`, `Label Studio`, `DVC / LakeFS` | Prod traces -> Versioned Golden Eval (500+) & SFT/DPO (5k–20k) | Immutable dataset snapshots |
| **16** | **Pretrain & Fine-Tune** | `Axolotl / Unsloth / TRL`, `Sentence-Transformers` | Base models -> CPT (15% replay) -> SFT QLoRA -> DPO -> BGE tuning | 8B fast model distilled to match 70B MCP/voice accuracy |
| **17** | **Eval & Red-Team Harness** | `RAGAS`, `DeepEval`, `Garak`, `Promptfoo`, `ERP Sandbox` | Candidate build -> Pass/Fail Scorecard | `Recall@20 >= 0.95`, `Faithfulness >= 0.95`, `WER < 5%`, `0` RBAC leaks |
| **18** | **CI/CD & Progressive Rollout** | `GitHub Actions`, `MLflow`, `Kubernetes`, `Argo Rollouts` | Passing build -> Signed OCI -> Shadow -> 5% Canary -> 100% | Auto-rollback on P95 latency or error-rate spike |
| **19** | **Observability & Drift Loop** | `Langfuse`, `Arize Phoenix`, `Prometheus`, `Grafana` | Live traces -> Drift alerts -> Back to **Stage 15** | Closed-loop continuous improvement |
