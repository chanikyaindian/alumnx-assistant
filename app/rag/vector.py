"""Build immutable MiniLM collections offline and retrieve distinct evidence IDs."""

import hashlib
import json
import logging
import os
from contextlib import contextmanager

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ApiException

from .semantic import FILES, Encoder, model_path

log = logging.getLogger(__name__)
DIMENSIONS = 384
BATCH = 64
TOP_K = 24


@contextmanager
def client():
    url = os.getenv("QDRANT_URL")
    if url:
        if os.getenv("QDRANT_API_KEY") and not url.startswith("https://"):
            raise ValueError("QDRANT_API_KEY requires an HTTPS QDRANT_URL.")
        db = QdrantClient(
            url=url,
            api_key=os.getenv("QDRANT_API_KEY") or None,
            timeout=3,
            check_compatibility=False,
        )
    else:
        db = QdrantClient(path=os.getenv("QDRANT_PATH") or "data/qdrant")
    try:
        yield db
    finally:
        db.close()


def collection_name(rows):
    # Include the actual model and tokenizer, including custom MINILM_PATH files.
    digest = hashlib.sha256(b"alumnx-minilm-mean192-cosine-v1")
    for file in FILES:
        with (model_path() / file).open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    digest.update(json.dumps(rows, ensure_ascii=False).encode())
    return "alumnx_" + digest.hexdigest()[:24]


class VectorIndex:
    label = "MiniLM + Qdrant"

    def __init__(self, db, docs, *, rows, expansions=None, encoder=None):
        self.db = db
        self.docs = docs
        self.rows = rows
        self.name = collection_name(self.rows)
        self.encoder = encoder or Encoder(model_path())
        self.search = None
        if expansions:
            self.search = VectorIndex(
                db,
                docs,
                rows=[(key, q) for key in docs for q in expansions[key]],
                encoder=self.encoder,
            )

    def ready(self):
        return (
            (not self.search or self.search.ready())
            and self.db.collection_exists(self.name)
            and (self.db.count(self.name, exact=True).count == len(self.rows))
        )

    def available(self):
        try:
            return self.ready()
        except (ApiException, OSError, ValueError) as error:
            log.warning("Vector readiness failed (%s)", type(error).__name__)
            return False

    def build(self):
        if self.search:
            self.search.build()
        if self.ready():
            return
        if not self.db.collection_exists(self.name):
            self.db.create_collection(
                self.name,
                vectors_config=models.VectorParams(
                    size=DIMENSIONS, distance=models.Distance.COSINE
                ),
            )
        for start in range(0, len(self.rows), BATCH):
            batch = self.rows[start : start + BATCH]
            vectors = self.encoder.encode([text for _, text in batch])
            self.db.upsert(
                self.name,
                points=[
                    models.PointStruct(
                        id=start + i, vector=vector.tolist(), payload={"key": key}
                    )
                    for i, ((key, _), vector) in enumerate(
                        zip(batch, vectors, strict=True)
                    )
                ],
                wait=True,
            )
        if not self.ready():
            raise RuntimeError("Incomplete Qdrant index. Retry the index build.")

    def scores(self, question):
        return self.lookup(self.encoder.encode([question])[0].tolist())

    def views(self, question):
        vector = self.encoder.encode([question])[0].tolist()
        return self.lookup(vector), self.search.lookup(vector) if self.search else {}

    def lookup(self, vector):
        try:
            result = self.db.query_points_groups(
                self.name,
                group_by="key",
                query=vector,
                limit=TOP_K,
                group_size=1,
                with_payload=False,
                with_vectors=False,
            )
        except (ApiException, OSError, ValueError) as error:
            # A failed lookup cannot authorize a semantic answer.
            log.warning(
                "Qdrant unavailable (%s). Using lexical search.", type(error).__name__
            )
            return {}
        return {
            group.id: max(0.0, group.hits[0].score)
            for group in result.groups
            if group.id in self.docs and group.hits
        }
