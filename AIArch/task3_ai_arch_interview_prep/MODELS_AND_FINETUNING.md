# Models Inventory, Fine-Tuning Strategy & Integration Architecture

> **Purpose**: Interview-ready breakdown of every model in the stack, why it is chosen, how it is pretrained/fine-tuned, and how it integrates into the production pipeline.

---

## 1. Complete Model Inventory

| Layer | Role | Recommended Production Models | Serving / Runtime |
| :--- | :--- | :--- | :--- |
| **Primary Reasoning LLM** | Complex orchestration, tool/MCP calling, grounded synthesis | **Llama 3.3 70B** / **Qwen 2.5 72B** (self-hosted) or **GPT-4o / Claude 3.5 Sonnet** (API fallback) | **vLLM** / **SGLang** (PagedAttention, FP8/AWQ) |
| **Fast / Edge / Voice LLM** | Low-latency voice turns, intent routing, query rewriting | **Qwen 2.5 7B/14B** or **Llama 3.1 8B** (fine-tuned) | **vLLM** (dedicated low-latency GPU pool) |
| **Embedding Model** | Dense + Sparse hybrid vector representation | **BGE-M3** (supports dense + sparse + multi-vector) or **OpenAI text-embedding-3-large** | **Triton / TEI (Text Embeddings Inference)** |
| **Cross-Encoder Reranker** | High-precision top-50 -> top-5 relevance scoring | **BGE-Reranker-v2-M3** or **Cohere Rerank 3** | **TEI / Triton** |
| **ASR (Speech-to-Text)** | Streaming voice transcription with domain hotwords | **Faster-Whisper (Large-v3-turbo)** (self-hosted) or **Deepgram Nova-2** | **CTranslate2 / Triton / WebSocket** |
| **TTS (Text-to-Speech)** | Ultra-low-latency streaming voice synthesis | **Kokoro-82M / XTTS-v2** (self-hosted) or **Cartesia Sonic / ElevenLabs Flash v2.5** | **Streaming Audio Server** |
| **VAD (Voice Activity)** | Speech start/end & barge-in detection | **Silero VAD** | **In-process (ONNX)** |
| **Guardrail / Safety** | Prompt injection, PII, toxicity, policy check | **Llama-Guard-3-8B** + **Presidio** (PII) | **vLLM / NeMo Guardrails** |

---

## 2. Pretraining & Fine-Tuning Strategy (How Each Model Is Trained)

### A. Continual Pretraining (CPT) — *Domain Knowledge Injection*
- **When used**: Only when the in-house domain has heavy proprietary vocabulary, internal protocols, or massive unlabelled corpora (e.g., proprietary ERP schemas, legal/medical/financial archives) that RAG alone struggles to parse.
- **How**: Unsupervised next-token prediction on curated internal docs/logs mixed with 15–20% general replay data (to prevent *catastrophic forgetting*).
- **Rule of Thumb (Interview Gold)**: *"Use RAG for facts that change (prices, inventory, policies); use Fine-Tuning for style, format, tool-calling syntax, and domain reasoning; use CPT only for deep domain language."*

### B. Supervised Fine-Tuning (SFT) with LoRA / QLoRA — *LLM & Voice Agent*
- **Dataset**: 5,000–20,000 high-quality `(system + retrieved_context + conversation_history -> ideal_tool_call / grounded_answer)` pairs curated from production logs and synthetic teacher-model generation (filtered by human/LLM-as-a-judge).
- **Method**: **QLoRA** (4-bit NF4 base weights + BF16 LoRA adapters on attention & MLP layers, rank `r=16–64`, `alpha=32–128`).
- **Target**:
  - Train the **8B Fast Model** to match 70B accuracy on intent routing, MCP JSON tool-calling, and concise voice-friendly responses (no markdown tables in voice!).

### C. Preference Alignment (DPO — Direct Preference Optimization)
- **Dataset**: `(prompt, chosen_response, rejected_response)` triplets where `chosen` is strictly grounded in RAG context and follows ERP confirmation rules, while `rejected` hallucinates or skips confirmation.
- **Method**: **DPO** (simpler and more stable than PPO/RLHF) to suppress hallucinations and enforce refusal when context is insufficient.

### D. Embedding & Reranker Fine-Tuning — *Biggest ROI for RAG Relevance*
- **Why**: Off-the-shelf embeddings miss internal acronyms, product codes, and domain-specific similarity.
- **Method**: **Contrastive Learning (MultipleNegativesRankingLoss / InfoNCE)** using `(query, positive_chunk, hard_negative_chunks)` mined from BM25/dense near-misses.
- **Impact**: Typically improves Recall@10 and NDCG@10 by **10–25%** on in-house data without changing the LLM.

### E. ASR Fine-Tuning / Adaptation
- **Method**: LoRA fine-tuning on Whisper for domain accents/acronyms + **Hotword / Phrase Biasing** (injecting active catalog SKUs and ERP terms into the ASR decoder).

---

## 3. How Models Integrate at Runtime
1. **Voice Turn**: `Silero VAD` detects speech -> `Faster-Whisper` streams text -> `8B Router LLM` classifies intent & rewrites query.
2. **Retrieval**: `BGE-M3` generates dense + sparse vectors -> `Qdrant` executes weighted hybrid search with ACL filters -> `BGE-Reranker-v2-M3` scores top-50 down to top-5.
3. **Reasoning & Action**: `70B/8B LLM` (with LoRA adapter) synthesizes answer or emits `MCP` tool call -> `NeMo Guardrails` validates -> `ERP MCP Server` executes read/write (with HITL confirmation for cart/order writes).
4. **Voice Output**: LLM streams tokens -> sentence chunker feeds `Kokoro/Cartesia TTS` -> WebRTC streams audio back to user.
