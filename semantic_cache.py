import sqlite3
import pickle

import numpy as np
from sentence_transformers import SentenceTransformer, util

DB_PATH = "semantic_cache.db"
MODEL_NAME = "all-MiniLM-L6-v2"
DEFAULT_THRESHOLD = 0.70
model = SentenceTransformer('all-MiniLM-L6-v2')


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    return conn


def embedding_to_blob(embedding: np.ndarray) -> bytes:
    return embedding.astype(np.float32).tobytes()


def blob_to_embedding(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def store_in_cache(conn, model, prompt_text, sql_query, sql_result, output_json):
    embedding = model.encode(prompt_text)
    conn.execute(
        "INSERT INTO semantic_cache (prompt_text, embedding, sql_query, sql_result, output_json) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            prompt_text,
            embedding_to_blob(embedding),
            sql_query,
            pickle.dumps(sql_result),
            output_json,
        ),
    )
    conn.commit()


def check_cache(conn, model, query_text, threshold: float = DEFAULT_THRESHOLD):
    rows = conn.execute(
        "SELECT id, prompt_text, embedding, sql_result, output_json FROM semantic_cache"
    ).fetchall()

    if not rows:
        return None

    query_embedding = model.encode(query_text)
    stored_embeddings = np.stack([blob_to_embedding(row[2]) for row in rows])
    scores = util.cos_sim(stored_embeddings, query_embedding)

    best_index = int(scores.argmax())
    possible_hit = float(scores[0][best_index])

    if possible_hit >= threshold:
        row = rows[best_index]
        return {
            "matched_prompt": row[1],
            "sql_result": pickle.loads(row[3]),
            "output_json": row[4],
            "similarity": possible_hit,
        }
    return None