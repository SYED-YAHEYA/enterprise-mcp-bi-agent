import asyncio
import asyncpg
from sentence_transformers import SentenceTransformer

ADMIN_DSN = "postgresql://admin:admin_strong_password@localhost:5433/enterprise_bi"


async def populate_vectors():
    print("Loading free local embedding model (all-MiniLM-L6-v2)...")
    model = SentenceTransformer("all-MiniLM-L6-v2")

    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        rows = await conn.fetch("SELECT product_id, product_name, category, description FROM products;")
        for row in rows:
            text = f"{row['product_name']} ({row['category']}): {row['description']}"
            vec = model.encode(text).tolist()
            vec_str = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
            await conn.execute(
                "UPDATE products SET embedding = $1::vector WHERE product_id = $2;",
                vec_str,
                row["product_id"],
            )
            print(f"Embedded product: {row['product_name']}")
        print("SUCCESS! All product vector embeddings saved to PostgreSQL.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(populate_vectors())
