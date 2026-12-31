"""Optional offline embeddings. The server never downloads model files."""

import logging
import os
from pathlib import Path
from threading import Lock

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FILES = ("tokenizer.json", "onnx/model.onnx")
log = logging.getLogger(__name__)


def model_path(model=MODEL, revision=REVISION):
    custom = os.getenv("MINILM_PATH") if model == MODEL else None
    if custom:
        return Path(custom)
    default = Path(os.getenv("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    cache = Path(os.getenv("HF_HUB_CACHE", default))
    return cache / ("models--" + model.replace("/", "--")) / "snapshots" / revision


class Encoder:
    """Bound CPU usage and pool token representations with the attention mask."""

    def __init__(self, directory):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        self.tokenizer = Tokenizer.from_file(str(directory / FILES[0]))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(max_length=192)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(directory / FILES[1]),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, texts):
        np = self.np
        blocks = []
        for start in range(0, len(texts), 12):
            batch = self.tokenizer.encode_batch(texts[start : start + 12])
            mask = np.asarray([r.attention_mask for r in batch], dtype=np.int64)
            feeds = {
                "input_ids": np.asarray([r.ids for r in batch], dtype=np.int64),
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask),
            }
            hidden = self.session.run(None, feeds)[0]
            pooled = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
            blocks.append(
                pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
            )
        return np.concatenate(blocks)


def passages(docs):
    """Use identical search examples and source text for both vector backends."""
    phrases = (
        Path(__file__).with_name("topics.tsv").read_text(encoding="utf8").splitlines()
    )
    examples = [row.split("\t", 1) for row in phrases if row]
    facts = [(k, d["source"] + " " + d["answer"]) for k, d in docs.items()]
    if not all(key in docs for key, _ in examples):
        raise ValueError("Unknown evidence ID in topics.tsv")
    return examples + facts


class SemanticIndex:
    """Compute document vectors once. Keep no query text or vectors after scoring."""

    label = "Local MiniLM"

    def __init__(self, docs):
        self.docs = docs
        self.lock = Lock()
        self.encoder = None
        self.disabled = False

    def _load(self):
        path = model_path()
        if not all((path / f).is_file() for f in FILES):
            self.disabled = True
            return
        self.keys, texts = zip(*passages(self.docs))
        encoder = Encoder(path)
        self.matrix = encoder.encode(list(texts))
        self.encoder = encoder

    def scores(self, question):
        if self.disabled or os.getenv("SEMANTIC_SEARCH", "1") == "0":
            return {}
        with self.lock:
            if self.disabled:
                return {}
            try:
                if self.encoder is None:
                    self._load()
                if self.encoder is None:
                    return {}
                similarities = self.matrix @ self.encoder.encode([question])[0]
                result = {}
                for k, s in zip(self.keys, similarities):
                    result[k] = max(result.get(k, 0), float(s))
                return result
            except Exception as exc:  # noqa: BLE001 - optional native runtimes have backend-specific errors
                log.warning(
                    "Local embeddings disabled (%s). Using keyword search.",
                    type(exc).__name__,
                )
                self.disabled = True
                return {}
