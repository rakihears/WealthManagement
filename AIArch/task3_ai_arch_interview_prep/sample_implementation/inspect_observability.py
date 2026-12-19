"""
Observability & Evaluation Inspector CLI
Reads persisted logs/traces.jsonl, logs/memory_snapshots.json, and logs/model_registry_metrics.json
to display pipeline agents, models, weights, tunings, precision/recall improvements, memory snapshots, and query traces.
"""
import json
import os

LOGS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")


def inspect_all() -> None:
    print("\n" + "=" * 84)
    print("AIARCH PRODUCTION OBSERVABILITY, MODELS, TUNINGS & MEMORY INSPECTOR")
    print("=" * 84)

    # 1. Models, Weights & Eval Improvements
    metrics_path = os.path.join(LOGS_DIR, "model_registry_metrics.json")
    if os.path.exists(metrics_path):
        with open(metrics_path, "r", encoding="utf-8") as f:
            m = json.load(f)
        print("\n[1] ACTIVE MODELS & TUNINGS:")
        for role, info in m["models"].items():
            print(f"  - {role:16s}: {info}")
        print("\n[2] WEIGHTS & CHUNKING CONFIG:")
        for k, v in m["weights_and_tunings"].items():
            print(f"  - {k:30s}: {v}")
        print("\n[3] PRECISION / RECALL / FAITHFULNESS / LATENCY IMPROVEMENTS:")
        for metric, vals in m["eval_improvements"].items():
            print(f"  - {metric:18s}: baseline={vals['baseline']} -> tuned={list(vals.values())[1]} ({vals['delta']})")

    # 2. Memory Snapshots
    mem_path = os.path.join(LOGS_DIR, "memory_snapshots.json")
    if os.path.exists(mem_path):
        with open(mem_path, "r", encoding="utf-8") as f:
            mem = json.load(f)
        print("\n[4] MEMORY SNAPSHOT (VECTOR DB, CACHE, ERP STATE, KV-CACHE):")
        print(f"  - Timestamp             : {mem['timestamp']}")
        print(f"  - Vector DB Chunks      : {mem['vector_db_chunks_indexed']}")
        print(f"  - KV-Cache Prefix Bytes : {mem['kv_cache_prefix_bytes']}")
        print(f"  - Active Carts          : {mem['active_carts']}")
        print(f"  - Committed Orders      : {mem['committed_orders']}")
        print(f"  - Live Inventory        : {mem['catalog_inventory']}")

    # 3. Persisted Query Traces
    traces_path = os.path.join(LOGS_DIR, "traces.jsonl")
    if os.path.exists(traces_path):
        print("\n[5] PERSISTED QUERY TRACES (logs/traces.jsonl):")
        with open(traces_path, "r", encoding="utf-8") as f:
            for idx, line in enumerate(f, 1):
                tr = json.loads(line)
                print(f"\n  --- Trace #{idx}: {tr['trace_id']} ({tr['total_latency_ms']} ms) ---")
                print(f"  Query  : {tr['normalized_query']}")
                print(f"  Intent : {tr['intent']} | KV-Prefix Stable: {tr['kv_prefix_stable']}")
                for sp in tr["spans"]:
                    print(f"    * {sp['stage']} [{sp['agent']}] ({sp['duration_ms']} ms)")
                    if isinstance(sp["detail"], list):
                        for h in sp["detail"]:
                            print(f"        chunk={h['chunk_id']} dense={h['dense']} sparse={h['sparse']} hybrid={h['hybrid']} rerank={h['rerank']}")
                    else:
                        print(f"        {sp['detail']}")


if __name__ == "__main__":
    inspect_all()
