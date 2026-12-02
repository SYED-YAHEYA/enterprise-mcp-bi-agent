import os
import json
import asyncio
import numpy as np
import asyncpg
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer
from safetensors.numpy import load_file
from agent.guardrails import validate_readonly_sql, SecurityViolationError

load_dotenv()

mcp = FastMCP("EnterpriseBI-MCP")

READONLY_DB_DSN = os.getenv(
    "READONLY_DB_DSN",
    "postgresql://analyst_readonly:readonly_safe_pass@localhost:5433/enterprise_bi",
)

_TOKENIZER = None
_WEIGHTS = None


def _get_model():
    global _TOKENIZER, _WEIGHTS
    if _TOKENIZER is None or _WEIGHTS is None:
        tok_path = hf_hub_download("sentence-transformers/all-MiniLM-L6-v2", "tokenizer.json")
        wt_path = hf_hub_download("sentence-transformers/all-MiniLM-L6-v2", "model.safetensors")
        _TOKENIZER = Tokenizer.from_file(tok_path)
        raw = load_file(wt_path)
        _WEIGHTS = {k.removeprefix("bert."): v.astype(np.float32) for k, v in raw.items()}
    return _TOKENIZER, _WEIGHTS


def _layer_norm(x: np.ndarray, weights: dict, prefix: str, eps: float = 1e-12) -> np.ndarray:
    gamma = weights.get(f"{prefix}.weight", weights.get(f"{prefix}.gamma"))
    beta = weights.get(f"{prefix}.bias", weights.get(f"{prefix}.beta"))
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    return (x - mean) / np.sqrt(var + eps) * gamma + beta


def _gelu(x: np.ndarray) -> np.ndarray:
    z = x / np.sqrt(2.0)
    sign = np.sign(z)
    az = np.abs(z)
    t = 1.0 / (1.0 + 0.3275911 * az)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-az * az)
    return 0.5 * x * (1.0 + sign * y)


def _encode_fast_numpy(text: str) -> list[float]:
    tokenizer, w = _get_model()
    enc = tokenizer.encode(text)
    ids = np.array(enc.ids[:128], dtype=np.int64)
    type_ids = np.array(enc.type_ids[:128], dtype=np.int64)
    mask = np.array(enc.attention_mask[:128], dtype=np.float32)
    seq = len(ids)

    x = (
        w["embeddings.word_embeddings.weight"][ids]
        + w["embeddings.position_embeddings.weight"][np.arange(seq)]
        + w["embeddings.token_type_embeddings.weight"][type_ids]
    )
    x = _layer_norm(x, w, "embeddings.LayerNorm")

    for i in range(6):
        p = f"encoder.layer.{i}"
        q = (x @ w[f"{p}.attention.self.query.weight"].T + w[f"{p}.attention.self.query.bias"]).reshape(seq, 12, 32).transpose(1, 0, 2)
        k = (x @ w[f"{p}.attention.self.key.weight"].T + w[f"{p}.attention.self.key.bias"]).reshape(seq, 12, 32).transpose(1, 0, 2)
        v = (x @ w[f"{p}.attention.self.value.weight"].T + w[f"{p}.attention.self.value.bias"]).reshape(seq, 12, 32).transpose(1, 0, 2)

        scores = np.matmul(q, k.transpose(0, 2, 1)) / np.sqrt(32.0)
        scores = np.where(mask[None, None, :] == 1, scores, -1e9)
        scores = scores - np.max(scores, axis=-1, keepdims=True)
        probs = np.exp(scores) / np.sum(np.exp(scores), axis=-1, keepdims=True)

        ctx = np.matmul(probs, v).transpose(1, 0, 2).reshape(seq, 384)
        attn_out = _layer_norm(
            x + (ctx @ w[f"{p}.attention.output.dense.weight"].T + w[f"{p}.attention.output.dense.bias"]),
            w,
            f"{p}.attention.output.LayerNorm",
        )
        inter = _gelu(attn_out @ w[f"{p}.intermediate.dense.weight"].T + w[f"{p}.intermediate.dense.bias"])
        x = _layer_norm(
            attn_out + (inter @ w[f"{p}.output.dense.weight"].T + w[f"{p}.output.dense.bias"]),
            w,
            f"{p}.output.LayerNorm",
        )

    pooled = (x * mask[:, None]).sum(axis=0) / np.clip(mask.sum(), 1e-9, None)
    norm = np.linalg.norm(pooled)
    return (pooled / max(norm, 1e-12)).tolist()


@mcp.tool()
async def inspect_database_schema() -> str:
    """Inspects all tables, columns, data types, foreign keys, and pgvector columns."""
    conn = await asyncpg.connect(READONLY_DB_DSN)
    try:
        columns_query = """
            SELECT table_name, column_name, data_type, udt_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY table_name, ordinal_position;
        """
        fk_query = """
            SELECT
                tc.table_name AS source_table,
                kcu.column_name AS source_column,
                ccu.table_name AS target_table,
                ccu.column_name AS target_column
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
                ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage AS ccu
                ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = 'public';
        """
        cols = await conn.fetch(columns_query)
        fks = await conn.fetch(fk_query)

        schema_map = {}
        for row in cols:
            tbl = row["table_name"]
            schema_map.setdefault(tbl, {"columns": [], "foreign_keys": []})
            col_type = "vector(384)" if row["udt_name"] == "vector" else row["data_type"]
            schema_map[tbl]["columns"].append(
                {
                    "name": row["column_name"],
                    "type": col_type,
                    "nullable": row["is_nullable"] == "YES",
                }
            )

        for fk in fks:
            tbl = fk["source_table"]
            if tbl in schema_map:
                schema_map[tbl]["foreign_keys"].append(
                    f"{fk['source_column']} -> {fk['target_table']}.{fk['target_column']}"
                )

        return json.dumps(schema_map, indent=2)
    finally:
        await conn.close()


@mcp.tool()
async def execute_readonly_sql(sql_query: str) -> str:
    """Validates and executes a sandboxed read-only PostgreSQL SELECT query."""
    try:
        safe_sql = validate_readonly_sql(sql_query)
    except SecurityViolationError as sec_err:
        return json.dumps({"status": "BLOCKED_BY_GUARDRAIL", "reason": str(sec_err)})

    conn = await asyncpg.connect(READONLY_DB_DSN)
    try:
        records = await conn.fetch(safe_sql)
        rows = [dict(r) for r in records]
        return json.dumps(
            {
                "status": "SUCCESS",
                "executed_sql": safe_sql,
                "row_count": len(rows),
                "rows": rows,
            },
            default=str,
        )
    except Exception as db_err:
        return json.dumps(
            {
                "status": "SQL_EXECUTION_ERROR",
                "executed_sql": safe_sql,
                "error": str(db_err),
            }
        )
    finally:
        await conn.close()


@mcp.tool()
async def semantic_product_search(search_concept: str, top_k: int = 3) -> str:
    """Finds matching products using pgvector cosine similarity search."""
    try:
        safe_k = max(1, min(top_k, 10))
        vector = await asyncio.to_thread(_encode_fast_numpy, search_concept)
        vector_literal = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"

        conn = await asyncpg.connect(READONLY_DB_DSN)
        try:
            query = """
                SELECT
                    product_id,
                    sku,
                    product_name,
                    category,
                    unit_price,
                    1 - (embedding <=> $1::vector) AS similarity_score
                FROM products
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> $1::vector
                LIMIT $2;
            """
            records = await conn.fetch(query, vector_literal, safe_k)
            return json.dumps([dict(r) for r in records], default=str)
        finally:
            await conn.close()
    except Exception as exc:
        return json.dumps({"status": "VECTOR_SEARCH_ERROR", "error": str(exc)})


if __name__ == "__main__":
    mcp.run(transport="stdio")
