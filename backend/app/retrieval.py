"""Local-only BGE and project/version-scoped lexical + pgvector retrieval."""

import logging
import os
import tempfile
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from app import db

MODEL = "BAAI/bge-small-zh-v1.5"
RERANK = "BAAI/bge-reranker-base"


@lru_cache
def models():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    import torch
    from sentence_transformers import CrossEncoder, SentenceTransformer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    root = Path(os.getenv("HF_HOME", "D:/huggingface_cache")) / "hub"

    def source(name):
        folder = root / ("models--" + name.replace("/", "--"))
        revision = (folder / "refs/main").read_text().strip()
        return str(folder / "snapshots" / revision)

    return (
        SentenceTransformer(source(MODEL), local_files_only=True, device="cpu"),
        CrossEncoder(source(RERANK), local_files_only=True, device="cpu"),
    )


def make_index(pid, blocks):
    import jieba
    from rank_bm25 import BM25Okapi

    encoder, _ = models()
    missing = [b for b in blocks if b["embedding_model"] != MODEL]
    for i in range(0, len(missing), 32):
        part = missing[i : i + 32]
        vectors = encoder.encode([b["content"] for b in part], normalize_embeddings=True)
        with db.engine().begin() as conn:
            conn.execute(
                text("""
                UPDATE app.blocks SET embedding=CAST(:vec AS vector),embedding_model=:model
                WHERE project_id=:pid AND id=:id"""),
                [
                    {"pid": pid, "id": b["id"], "model": MODEL, "vec": str(v.tolist())}
                    for b, v in zip(part, vectors, strict=True)
                ],
            )
    jieba.setLogLevel(logging.WARNING)
    with tempfile.TemporaryDirectory() as tmp:
        tokenizer = jieba.Tokenizer()
        tokenizer.tmp_dir = tmp
        tokenizer.initialize()

    def tokenize(s):
        return [t for t in tokenizer.lcut_for_search(s.lower()) if t.strip()] or ["_"]

    bm = BM25Okapi([tokenize(b["content"]) for b in blocks])
    lookup = {b["id"]: b for b in blocks}

    def search(query):
        scores = bm.get_scores(tokenize(query))
        lexical = [blocks[i]["id"] for i in scores.argsort()[::-1][:15]]
        vector = encoder.encode(
            "为这个句子生成表示以用于检索相关文章：" + query, normalize_embeddings=True
        )
        with db.engine().connect() as conn:
            dense = conn.scalars(
                text("""
                SELECT id FROM app.blocks WHERE project_id=:pid AND version_id=ANY(:vids)
                AND embedding_model=:model ORDER BY embedding <=> CAST(:vec AS vector),id LIMIT 15
            """),
                {
                    "pid": pid,
                    "vids": list({b["version_id"] for b in blocks}),
                    "vec": str(vector.tolist()),
                    "model": MODEL,
                },
            ).all()
        fused = {}
        for ranking in [lexical, dense]:
            for rank, key in enumerate(ranking, 1):
                fused[key] = fused.get(key, 0) + 1 / (60 + rank)
        top = sorted(fused, key=fused.get, reverse=True)[:8]
        _, reranker = models()
        values = reranker.predict([(query, lookup[k]["content"]) for k in top])
        return [lookup[top[i]] for i in values.argsort()[::-1][:5]]

    return search
