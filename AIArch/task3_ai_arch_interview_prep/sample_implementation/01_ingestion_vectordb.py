# pyright: reportMissingImports=false
"""
Stages 1-5: Offline Ingestion, PII/ACL Tagging, Parent-Child Chunking,
BGE-M3 Dual Vectorization (Dense + Sparse), and Qdrant HNSW Indexing.
"""
from typing import List, Dict, Any
import importlib
import uuid

_qdrant = importlib.import_module("qdrant_client")
QdrantClient, models = _qdrant.QdrantClient, _qdrant.models
BGEM3FlagModel = importlib.import_module("FlagEmbedding").BGEM3FlagModel
AnalyzerEngine = importlib.import_module("presidio_analyzer").AnalyzerEngine
AnonymizerEngine = importlib.import_module("presidio_anonymizer").AnonymizerEngine

# Initialize production clients
qdrant = QdrantClient(url="http://qdrant.internal:6333")
bge_m3 = BGEM3FlagModel("BAAI/bge-m3", use_fp16=True)
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()

COLLECTION_NAME = "enterprise_knowledge_v1"

def ensure_optimized_collection() -> None:
    """Stage 5: Create Qdrant collection with HNSW + Sparse + INT8 Quantization + ACL Payload Indexes."""
    if not qdrant.collection_exists(COLLECTION_NAME):
        qdrant.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config={"dense": models.VectorParams(size=1024, distance=models.Distance.COSINE)},
            sparse_vectors_config={"sparse": models.SparseVectorParams()},
            hnsw_config=models.HnswConfigDiff(m=16, ef_construct=200),
            quantization_config=models.ScalarQuantization(
                scalar=models.ScalarQuantizationConfig(type=models.ScalarType.INT8, always_ram=True)
            ),
        )
        # Pre-filter indexes for zero-leakage RBAC
        for field in ("tenant_id", "role_acl", "source_type"):
            qdrant.create_payload_index(COLLECTION_NAME, field, models.PayloadSchemaType.KEYWORD)

def redact_pii(text: str) -> str:
    """Stage 2: Redact sensitive PII before chunking or embedding."""
    results = analyzer.analyze(text=text, language="en")
    return anonymizer.anonymize(text=text, analyzer_results=results).text

def parent_child_chunk(doc_text: str, doc_title: str, child_tokens: int = 256, parent_tokens: int = 1024) -> List[Dict[str, Any]]:
    """Stage 3: Small-to-Big hierarchical chunking with contextual header injection."""
    words = doc_text.split()
    chunks = []
    for p_idx in range(0, len(words), parent_tokens):
        parent_text = " ".join(words[p_idx : p_idx + parent_tokens])
        parent_id = str(uuid.uuid4())
        # In prod, store parent_text in PostgreSQL/Redis keyed by parent_id
        for c_idx in range(0, len(parent_text.split()), int(child_tokens * 0.85)):
            child_slice = " ".join(parent_text.split()[c_idx : c_idx + child_tokens])
            contextual_child = f"[Document: {doc_title}] {child_slice}"
            chunks.append({"parent_id": parent_id, "parent_text": parent_text, "child_text": contextual_child})
    return chunks

def ingest_document(doc_text: str, doc_title: str, tenant_id: str, role_acl: List[str], source_type: str) -> int:
    """End-to-End Ingestion Pipeline (Stages 1 -> 5)."""
    ensure_optimized_collection()
    clean_text = redact_pii(doc_text)
    records = parent_child_chunk(clean_text, doc_title)

    # Stage 4: Single forward pass for both Dense (1024-d) and Sparse (Lexical/BM25 weights)
    texts = [r["child_text"] for r in records]
    encoded = bge_m3.encode(texts, return_dense=True, return_sparse=True)

    points = []
    for i, rec in enumerate(records):
        sparse_dict = encoded["lexical_weights"][i]
        points.append(
            models.PointStruct(
                id=str(uuid.uuid4()),
                vector={
                    "dense": encoded["dense_vecs"][i].tolist(),
                    "sparse": models.SparseVector(
                        indices=[int(k) for k in sparse_dict.keys()],
                        values=[float(v) for v in sparse_dict.values()],
                    ),
                },
                payload={
                    "tenant_id": tenant_id,
                    "role_acl": role_acl,
                    "source_type": source_type,
                    "parent_id": rec["parent_id"],
                    "parent_text": rec["parent_text"],  # Or lookup key in Redis/Postgres
                    "child_text": rec["child_text"],
                },
            )
        )
    qdrant.upsert(collection_name=COLLECTION_NAME, points=points)
    return len(points)
