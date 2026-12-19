# Requirements & Technical Specifications — Production AI Architecture

> **Scope**: Enterprise RAG + MCP + Voice Agents + ERP (Cart/Order) + Full MLOps/CI-CD Lifecycle
> **Goal**: Interview-grade, production-ready system specification for review before any implementation.

---

## 1. Functional Requirements

### FR-1: In-House Knowledge Ingestion & Vector Storage
- **Multi-Format Ingestion**: Support PDFs, Confluence/Notion, SQL/ERP schemas, product catalogs, SOPs, and support tickets.
- **Advanced Chunking**:
  - *Semantic + Structural Chunking* (respecting headers, tables, and code/JSON blocks) with 10–15% overlap.
  - *Parent-Child (Small-to-Big) Indexing*: Index small child chunks (200–350 tokens) for precise vector matching; retrieve parent chunks (800–1200 tokens) for full LLM context.
  - *Contextual Retrieval*: Prepend document/section summary metadata to each chunk before embedding.
- **Metadata & Access Control**: Attach `tenant_id`, `role_acl`, `source_type`, `updated_at`, and `entity_id` to every vector payload for pre-filtering.

### FR-2: Hybrid Retrieval, Weighting & Relevance Optimization
- **Hybrid Search**: Combine **Dense Vectors** (semantic meaning) + **Sparse Vectors / BM25** (exact SKUs, order IDs, error codes, domain jargon).
- **Dynamic Weighting (RRF / Alpha Tuning)**:
  - Reciprocal Rank Fusion (RRF) or weighted linear combination (`score = α * dense + (1 - α) * sparse`).
  - Query-adaptive routing: exact IDs/SKUs boost sparse weight (`α = 0.3`); conceptual questions boost dense weight (`α = 0.75`).
- **Two-Stage Reranking**: Retrieve top-50 candidates via hybrid search -> apply Cross-Encoder Reranker -> pass top-5 to top-8 high-precision chunks to the LLM.
- **Query Transformation**: HyDE (Hypothetical Document Embeddings), query decomposition for multi-hop questions, and synonym/acronym expansion for in-house terminology.

### FR-3: MCP (Model Context Protocol) & ERP (Cart / Order) Integration
- **Standardized Tool Layer**: Expose ERP capabilities as MCP Servers (`erp-catalog-mcp`, `erp-cart-mcp`, `erp-order-mcp`) with strict JSON Schema contracts.
- **Read vs. Write Separation**:
  - *Read Tools* (search products, check inventory, get order status): Auto-executed by agents.
  - *Write / Transactional Tools* (add to cart, apply discount, place order, cancel/refund): Require **Idempotency Keys**, **Policy Validation**, and **Human-in-the-Loop (HITL) Confirmation** before execution.

### FR-4: Voice Agent Pipeline (ASR -> RAG/MCP -> TTS)
- **Real-Time Streaming**: Full-duplex audio over WebRTC (LiveKit / Pipecat) with Voice Activity Detection (VAD) and **Barge-in / Interruption handling**.
- **ASR Integration**: Streaming speech-to-text with custom vocabulary/hotword boosting for in-house product names and SKUs.
- **TTS Integration**: Low-latency streaming text-to-speech with sentence-level chunking so audio starts playing on the first completed clause.

### FR-5: Multi-Agent Orchestration
- **Supervisor / Router Agent**: Classifies intent (Knowledge Q&A, Cart/Order Action, Escalation) and routes to specialized agents.
- **RAG Knowledge Agent**: Executes hybrid retrieval, reranking, and grounded citation generation.
- **ERP Transaction Agent**: Calls MCP tools, validates cart/order state, and enforces confirmation gates.
- **Guardrail & Verifier Agent**: Checks PII, prompt injection, hallucination/faithfulness against retrieved context, and policy compliance.

### FR-6: Full Production MLOps & CI/CD Pipeline
- **End-to-End Flow**: Requirements -> Golden Dataset Curation -> Continual Pretraining / Fine-Tuning -> Automated Eval Harness -> CI/CD Promotion -> Canary/Blue-Green Deployment -> Drift & Feedback Monitoring.

---

## 2. Non-Functional Requirements (SLAs & Targets)

| Metric | Target | Notes |
| :--- | :--- | :--- |
| **Voice End-to-End Latency (Turn-around)** | `< 500–800 ms` | VAD (50ms) + Streaming ASR (150ms) + LLM TTFT (200ms) + Streaming TTS (150ms) |
| **Text RAG TTFT (Time to First Token)** | `< 400 ms` | Cached embeddings + Qdrant HNSW + vLLM continuous batching |
| **Retrieval Precision@5 / Recall@20** | `>= 0.88 / >= 0.95` | Measured on domain-specific Golden Eval Set |
| **Answer Faithfulness (Groundedness)** | `>= 0.95` | Zero unsupported claims; strict citation enforcement |
| **Hallucination / Policy Violation Rate** | `< 1%` | Enforced by Guardrails + Cross-check Verifier |
| **ERP Transaction Accuracy** | `100%` schema & HITL | Zero unauthorized cart/order mutations |
| **Availability** | `99.9%` | Multi-replica vLLM, HA Vector DB, circuit breakers on ERP |
| **Security & Compliance** | RBAC + PII Redaction | Document-level ACL filtering before vector retrieval |

---

## 3. KV Cache, Context Engineering & Prompt Engineering Specs

### A. KV Cache & Prefix Caching (`vLLM` APC / `SGLang` RadixAttention)
- **Prefix-Stable Prompt Ordering**: Always order prompt segments from **most static to most dynamic** so GPU KV-cache blocks are reused across requests (cutting TTFT by 50–80%):
  1. **Immutable Prefix (Cached Globally)**: System Persona + Guardrail Rules + MCP Tool JSON Schemas.
  2. **Session-Stable Middle (Cached per Session)**: Rolling Conversation Summary + User Tenant/Role Context.
  3. **Dynamic Suffix (Computed per Turn)**: Top-5 Hydrated RAG Chunks + Current User Query.
- **Cache-Busting Prevention**: Never inject dynamic timestamps, `request_id`s, or changing tool order at the top of the system prompt.
- **Memory Management**: `vLLM` PagedAttention (`FP8` KV-cache quantization when concurrency scales) + `Redis` Semantic Query Cache (`cosine > 0.96`) for zero-LLM-cost repeat hits.

### B. Context Engineering (Window Budgeting & Anti-Degradation)
- **Strict Token Budget** (example 16k active budget):
  - System + MCP Schemas: `~2,000 tokens` (cached)
  - Rolling Summary + Last 4 Turns: `~2,000 tokens` (compacted asynchronously in `Redis`)
  - Top-5 Hydrated Parent RAG Chunks: `~5,000 tokens`
  - Tool Outputs / Scratchpad + Generation Headroom: `~7,000 tokens`
- **Lost-in-the-Middle Mitigation**: Place highest-reranked chunks (`#1` and `#2`) at the start and end of the `<retrieved_context>` block; wrap every chunk with explicit `<doc id="..." source="..." score="...">` tags.
- **Sub-Agent Context Isolation**: `LangGraph` Supervisor passes only task-specific state slices to the RAG Agent or ERP Agent to prevent context pollution.

### C. Production Prompt Engineering (Versioned & Mode-Aware)
- **Prompt Registry**: All prompts are versioned, A/B tested, and promoted via CI/CD in **Langfuse / MLflow** (never hardcoded).
- **Channel-Specific Personas**:
  - *Voice Prompt*: Short spoken clauses, no markdown/tables/URLs, natural currency/SKU phrasing, explicit read-back before order commit.
  - *Text Prompt*: Structured markdown, exact `[source_id, page]` inline citations.
- **Grounding & Refusal Contract**: Explicit negative constraint — if reranker confidence `< 0.35` or context lacks the answer, refuse cleanly rather than extrapolating.
