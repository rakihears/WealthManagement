# Skills, Evaluation Harnesses & CI/CD Quality Gates (Pre-Implementation Review)

> **Purpose**: Define every skill, testing harness, and CI/CD gate required to verify quality, accuracy, latency, and safety before deploying to production.

---

## 1. Agent & System Skills Matrix

| Skill Name | Owner Agent | Purpose & Contract |
| :--- | :--- | :--- |
| `hybrid-rag-retrieval` | RAG Knowledge Agent | Query rewrite + dense/sparse weighted search + cross-encoder rerank + citation formatting |
| `erp-catalog-lookup` | ERP Transaction Agent | MCP read-only lookup for SKU, price, stock availability, and specs |
| `erp-cart-order-ops` | ERP Transaction Agent | MCP stateful cart add/update/checkout with idempotency key + mandatory HITL confirmation |
| `voice-stream-orchestrator` | Voice Agent | WebRTC/LiveKit session, VAD barge-in, streaming ASR hotwords, sentence-chunked TTS |
| `guardrail-policy-check` | Verifier Agent | PII redaction, prompt-injection detection, hallucination/faithfulness check |
| `feedback-dataset-curator` | MLOps Pipeline | Harvests thumbs-up/down, escalations, and ERP failures into versioned DVC/LakeFS datasets |

---

## 2. Evaluation Harnesses (Every Harness Required)

### Harness 1: RAG Retrieval & Generation Harness (`RAGAS` + `DeepEval`)
- **Dataset**: Golden Test Set (500+ curated queries covering single-hop, multi-hop, unanswerable/negative, and SKU-exact queries).
- **Retrieval Metrics**:
  - `Context Precision@5` (>= 0.88)
  - `Context Recall@20` (>= 0.95)
  - `MRR / NDCG@10`
- **Generation Metrics**:
  - `Faithfulness` (>= 0.95 — claims must be entailed by retrieved chunks)
  - `Answer Relevance` (>= 0.90)
  - `Negative Rejection Rate` (>= 0.98 — refuses when answer is not in KB)

### Harness 2: MCP & ERP Tool-Use Harness
- **Contract Testing**: Validate 100% JSON Schema compliance on MCP tool calls.
- **Mocked Sandbox ERP**: Replay multi-turn cart/order scenarios (add item -> check stock -> apply promo -> confirm -> place order -> cancel).
- **Safety Assertions**: Verify zero write-tool executions without explicit user confirmation and valid idempotency keys.

### Harness 3: Voice & Audio Pipeline Harness
- **ASR Accuracy**: Word Error Rate (`WER < 5%`) on domain-specific product names, numbers, and noisy audio.
- **End-to-End Voice Latency**: Synthetic audio injection measuring `P50 < 500ms`, `P95 < 800ms` (end-of-speech to first audio byte).
- **Barge-In Harness**: Verify TTS stream aborts within `< 150ms` when user interrupts mid-sentence.

### Harness 4: Security & Red-Teaming Harness (`Garak` / `Promptfoo`)
- Indirect prompt injection inside ingested documents.
- Cross-tenant / RBAC data leakage attempts (user A querying user B's order or restricted HR/finance docs).
- PII leakage & jailbreak resistance.

### Harness 5: Load & Performance Harness (`Locust` / `vLLM Benchmark`)
- Measure TTFT, TPOT (Time Per Output Token), and GPU KV-cache saturation under 2x peak concurrency.

---

## 3. End-to-End CI/CD Production Quality Pipeline

1. **Stage 1 — Data & Knowledge CI**:
   - New docs/catalog updates -> Chunking & PII scan -> Embedding generation -> Shadow index build -> Retrieval regression check.
2. **Stage 2 — Model & Prompt CI**:
   - Prompt/LoRA/Code PR triggers **GitHub Actions** -> Runs Harnesses 1, 2, 3, 4 on Golden Dataset -> Blocks merge if any metric regresses below threshold.
3. **Stage 3 — Model Registry & Packaging**:
   - Artifacts versioned in **MLflow / HuggingFace Hub**; container images built and signed.
4. **Stage 4 — Progressive Delivery (CD)**:
   - **Shadow Traffic** (compare new vs prod silently) -> **Canary Rollout** (5% -> 25% -> 100% via Argo Rollouts) -> Automated rollback on latency/error spike.
5. **Stage 5 — Continuous Production Maintenance**:
   - **Langfuse / Arize Phoenix** traces every turn -> Low-confidence/escalated turns feed back into the Golden Dataset & next fine-tuning cycle.

---

## 4. Pre-Implementation Review Gate
Before writing implementation code, confirm:
- [ ] Target Vector DB choice (`Qdrant` vs `Milvus` vs `pgvector`)
- [ ] Primary LLM hosting (`Self-hosted vLLM` vs `Managed API`)
- [ ] ERP API authentication & idempotency contract
- [ ] Voice transport (`LiveKit` vs `Pipecat` custom WebRTC)
