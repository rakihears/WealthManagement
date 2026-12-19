# End-to-End System Design, Sequential Stage Map & Sub-Flows

> **Unified Sequential Stage Map (Stages 1–19)**: See [STAGE_MAP.md](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/STAGE_MAP.md)
> **Master Overview Diagram**: [ai_architecture_flow.jpg](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/diagrams/ai_architecture_flow.jpg)

![Enterprise AI System Architecture & End-to-End Pipeline](diagrams/ai_architecture_flow.jpg)

---

## Sub-Flow 1: In-House Knowledge Ingestion, Vector DB Optimization & Hybrid Retrieval

> **Diagram**: [subflow_1_rag_vectordb.jpg](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/diagrams/subflow_1_rag_vectordb.jpg)

![Sub-Flow 1: Knowledge Ingestion, Vector DB Optimization & Hybrid Retrieval](diagrams/subflow_1_rag_vectordb.jpg)

### A. Offline Ingestion & Vector Optimization (Sequential Stages)

| Stage | Component / Action | Exact Production Tool(s) | Production Implementation Spec |
| :--- | :--- | :--- | :--- |
| **1.1** | **Source Extraction** | **Airbyte** + **Docling** / **Unstructured.io** | Extract PDFs (layout-aware tables/headers), Confluence, ERP SQL schemas, and support tickets via incremental CDC/webhooks. |
| **1.2** | **PII & ACL Tagging** | **Microsoft Presidio** + **OPA / IAM Mapper** | Redact SSN/credit cards/tokens; attach `tenant_id`, `role_acl`, `doc_version`, `updated_at`, `source_type` metadata. |
| **1.3** | **Hierarchical & Contextual Chunking** | **LlamaIndex** (`HierarchicalNodeParser`) | **Child chunks** = 256 tokens (15% overlap) for vector precision; **Parent chunks** = 1024 tokens stored in **Redis / PostgreSQL** docstore. Prepend document + section title to each child chunk. |
| **1.4** | **Dual Vectorization** | **BGE-M3** on **HuggingFace TEI** | Single forward pass produces **1024-d Dense Vector** (semantic) + **Sparse Lexical Weights** (BM25/SPLADE equivalent for exact SKUs/codes). |
| **1.5** | **Vector DB Indexing** | **Qdrant** (or **Milvus**) | HNSW index (`m=16`, `ef_construct=200`, scalar quantization `INT8` for 4x RAM reduction) + Sparse Inverted Index + **Payload Indexes** on `tenant_id` & `role_acl`. |

### B. Online Query & Relevance Optimization (Sequential Stages)

| Stage | Component / Action | Exact Production Tool(s) | Production Implementation Spec |
| :--- | :--- | :--- | :--- |
| **1.6** | **Semantic Cache & Query Rewrite** | **Redis** (Vector Cache) + **Qwen 2.5 7B** | Check semantic cache (`cosine > 0.96`); if miss, rewrite/expand acronyms and generate **HyDE** or multi-hop sub-queries. |
| **1.7** | **RBAC Pre-Filtering** | **Qdrant** Filter Engine | Filter `tenant_id` & `role_acl` **before** HNSW traversal to guarantee zero cross-tenant leakage. |
| **1.8** | **Adaptive Weighted Hybrid Search** | **Qdrant** (`Prefetch` + `RRF`) | Dynamic weight `α`: SKU/ID queries use `α=0.30` (boost Sparse/BM25); conceptual queries use `α=0.75` (boost Dense). Fetch **Top-50** candidates. |
| **1.9** | **Cross-Encoder Reranking** | **BGE-Reranker-v2-M3** on **TEI** | Jointly scores `(query, child_chunk)` for Top-50 -> selects **Top-5** above confidence threshold (`>= 0.35`). |
| **1.10** | **Parent Hydration & Citation** | **Redis / PostgreSQL** Docstore | Fetch 1024-token parent chunks for Top-5 children, deduplicate, and pass to LLM with `[source_id, page]` citation tags. |

---

## Sub-Flow 2: Real-Time Voice Agent + RAG + MCP ERP (Cart & Order) Flow

> **Diagram**: [subflow_2_voice_mcp_erp.png](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/diagrams/subflow_2_voice_mcp_erp.png)

![Sub-Flow 2: Real-Time Voice Agent + RAG + MCP ERP Flow](diagrams/subflow_2_voice_mcp_erp.png)

| Stage | Component / Action | Exact Production Tool(s) | Production Implementation Spec |
| :--- | :--- | :--- | :--- |
| **2.1** | **Audio Ingress & VAD** | **LiveKit** (WebRTC) + **Silero VAD** | 30ms audio frames; Silero VAD detects speech start/end and triggers **Barge-In** (`< 150ms` TTS abort if user interrupts). |
| **2.2** | **Streaming ASR** | **Faster-Whisper Large-v3-turbo** / **Deepgram Nova-2** | Streaming WebSocket transcription (`~150ms`) with **Hotword / Phrase Biasing** loaded from active ERP product/SKU catalog. |
| **2.3** | **Input Guardrails & Router** | **NeMo Guardrails** + **Llama-Guard-3** -> **LangGraph** | Blocks prompt injection/PII; **LangGraph Supervisor** classifies intent: `RAG_QA`, `ERP_READ`, `ERP_WRITE`, or `HYBRID`. |
| **2.4** | **Parallel Knowledge & MCP Read** | **Qdrant** (RAG) + **MCP Client** -> `erp-catalog-mcp` | For hybrid queries (*"Does X support 64GB RAM, and is it in stock?"*), fan out in parallel to RAG Sub-Flow 1 and MCP `check_inventory` / `get_price`. |
| **2.5** | **MCP Write (Cart / Order)** | **MCP Client** -> `erp-cart-mcp` & `erp-order-mcp` | Strict JSON Schema validation + **UUIDv4 Idempotency Key** on every mutation (`add_to_cart`, `apply_promo`, `place_order`). |
| **2.6** | **HITL Confirmation Gate** | **LangGraph `interrupt()`** | **Mandatory pause** before `place_order` or `cancel_order`: agent reads back item, qty, total price, and waits for explicit user *"Yes, confirm"*. |
| **2.7** | **Grounded LLM Streaming** | **vLLM** (FP8 **Llama 3.3 70B** / **Qwen 2.5 72B**) | PagedAttention continuous batching (`TTFT < 200ms`); system prompt enforces concise, spoken-word formatting (no markdown tables). |
| **2.8** | **Sentence-Chunked TTS Egress** | **Cartesia Sonic** / **Kokoro-82M** -> **LiveKit** | Streams audio as soon as the first clause/sentence completes (`~150ms`), keeping total voice turn-around **`< 500–800 ms`**. |

---

## Sub-Flow 3: Model Lifecycle (Pretraining, Fine-Tuning) & Production CI/CD Pipeline

> **Diagram**: [subflow_3_mlops_cicd.png](file:///D:/Data/WealthManagement/AIArch/task3_ai_arch_interview_prep/diagrams/subflow_3_mlops_cicd.png)

![Sub-Flow 3: Model Lifecycle & Production CI/CD Pipeline](diagrams/subflow_3_mlops_cicd.png)

| Stage | Component / Action | Exact Production Tool(s) | Production Implementation Spec |
| :--- | :--- | :--- | :--- |
| **3.1** | **Requirements & Golden Dataset** | **Langfuse** + **Label Studio** + **DVC / LakeFS** | Curate 500+ Golden Eval queries & 5k–20k SFT/DPO pairs from production traces; version datasets immutably in DVC/LakeFS. |
| **3.2** | **Pretraining & Fine-Tuning** | **Axolotl / Unsloth / TRL** + **Sentence-Transformers** | **CPT** (15% replay) for deep domain jargon -> **SFT (QLoRA NF4, r=32)** for MCP JSON & voice style -> **DPO** for groundedness -> **Contrastive InfoNCE** for `BGE-M3` & `BGE-Reranker`. |
| **3.3** | **Automated Eval & Red-Team Harness** | **RAGAS** + **DeepEval** + **Garak / Promptfoo** + **ERP Sandbox** | Quality Gates: `Recall@20 >= 0.95`, `Faithfulness >= 0.95`, `ASR WER < 5%`, `100%` MCP schema & HITL compliance, `0` RBAC leaks. |
| **3.4** | **CI/CD Gate & Model Registry** | **GitHub Actions** + **MLflow** + **Cosign / OCI** | PRs trigger automated eval harness; passing models/prompts register in **MLflow** and build signed **Docker/OCI** containers. |
| **3.5** | **Progressive Production Rollout** | **Kubernetes** + **Argo Rollouts** + **vLLM / Ray Serve** | **Shadow Traffic** (silent comparison) -> **5% Canary** -> **25%** -> **100%**, with automated rollback on P95 latency or error-rate spikes. |
| **3.6** | **Observability & Drift Feedback Loop** | **Langfuse** + **Arize Phoenix** + **Prometheus / Grafana** | Track TTFT, reranker score distribution, embedding drift, and user thumbs-down; auto-route low-confidence traces back to **Stage 3.1**. |

---

## Top AI Architecture Interview Questions & Crisp Answers

### Q1: Why Hybrid Search + Reranking instead of pure Vector Search?
- **Answer**: Dense vectors capture semantic intent (*"how to reset billing"*) but fail on exact tokens (*"SKU-9942-X"*, error codes). Sparse/BM25 nails exact matches. Combining both with adaptive weights + a Cross-Encoder Reranker (which attends jointly to query + chunk) boosts Precision@5 significantly while keeping latency under ~80ms.

### Q2: How do you prevent hallucinations in an ERP/Order Voice Agent?
- **Answer**: Three layers: (1) **Retrieval-grounded prompting** with strict refusal if reranker score < threshold; (2) **DPO fine-tuning** penalizing ungrounded claims; (3) **MCP schema validation + Human-in-the-Loop confirmation** before any state-changing ERP write.

### Q3: When do you use RAG vs. Fine-Tuning vs. Continual Pretraining?
- **Answer**: **RAG** for dynamic, verifiable, access-controlled facts (inventory, SOPs, order status). **SFT/LoRA + DPO** for behavior, formatting (voice-friendly output), tool-calling accuracy, and latency distillation (70B -> 8B). **CPT** only when the model lacks foundational understanding of a massive proprietary corpus.

### Q4: How do you keep Voice Agent latency under 500–800ms?
- **Answer**: Stream everything end-to-end (no waiting for full turns): WebRTC transport + Silero VAD + streaming ASR + speculative/fast 8B router LLM + vLLM continuous batching + sentence-chunked streaming TTS. Cache frequent semantic queries in Redis.

### Q5: How do you prove production quality in CI/CD before shipping?
- **Answer**: Automated quality gates on a versioned Golden Dataset using **RAGAS/DeepEval** (Faithfulness >= 0.95, Recall@20 >= 0.95), **MCP contract & sandbox ERP tests**, **ASR WER & latency benchmarks**, and **Garak/Promptfoo** security red-teaming, followed by Shadow -> Canary rollout with Langfuse drift alerts.

### Q6: Where does Temporal fit vs. LangGraph in this architecture?
- **Answer**: **LangGraph** is the *cognitive/conversational router* for low-latency, turn-by-turn agent state and voice streaming (milliseconds to seconds, backed by Redis). **Temporal** is the *durable execution backbone* for long-running, fault-tolerant workflows that must survive worker crashes or multi-hour/multi-day pauses:
  1. **ERP Order & Payment Sagas** (Sub-Flow 2): `reserve_inventory -> charge_payment -> create_shipment` with automatic retries and compensating rollbacks if a step fails.
  2. **Batch Knowledge Ingestion** (Sub-Flow 1): Durable Docling parsing & embedding of 100k+ docs without losing progress on pod restarts.
  3. **MLOps Training & Eval Runs** (Sub-Flow 3): Orchestrating multi-hour CPT/QLoRA/DPO jobs and RAGAS evaluation gates.

### Q7: How do you optimize KV Cache, Context Engineering, and Prompt Engineering in production?
- **Answer**:
  - **KV Cache (Prefix Caching)**: Use **vLLM Automatic Prefix Caching (APC)** or **SGLang RadixAttention** and structure prompts **static-first, dynamic-last** (`System + MCP Schemas -> Session Summary -> Retrieved RAG Chunks -> User Query`) so the static prefix KV-cache is computed once and reused, cutting TTFT by 50–80%. Never put timestamps/UUIDs in the system prompt.
  - **Context Engineering**: Enforce strict token budgets, compact older turns into `Redis` summaries, isolate sub-agent contexts in `LangGraph`, and place top-reranked chunks at the edges of `<retrieved_context>` to avoid *lost-in-the-middle* degradation.
  - **Prompt Engineering**: Version prompts in **Langfuse/MLflow** with CI/CD eval gates, separate Voice vs. Text output formatting, and enforce strict groundedness/refusal contracts.
