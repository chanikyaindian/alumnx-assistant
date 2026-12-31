"""Optional CPU reranker for ambiguous retrieval during provider outages."""

import logging
from functools import lru_cache
from threading import Lock

from .semantic import model_path

MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
FILES = ("tokenizer.json", "onnx/model_quint8_avx2.onnx")
_lock = Lock()
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def load():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    path = model_path(MODEL, REVISION)
    if not all((path / f).is_file() for f in FILES):
        return None
    tokenizer = Tokenizer.from_file(str(path / FILES[0]))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=192)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(
        str(path / FILES[1]), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def rescue(question, docs, keys, dense):
    """Require agreement with dense retrieval and separation from the runner-up."""
    import numpy as np

    if not dense:
        return None
    neighbors = sorted(dense, key=dense.get, reverse=True)[:8]
    pool = list(dict.fromkeys(keys[:7] + neighbors))
    if len(pool) < 2:
        return None

    def lead(k):
        text = docs[k]["answer"]
        return text.partition("•")[0].strip() or text

    try:
        with _lock:
            model = load()
            if not model:
                return None
            tokenizer, session = model
            batch = tokenizer.encode_batch([(question, lead(k)) for k in pool])
            feeds = {
                name: np.asarray([getattr(row, attr) for row in batch], dtype=np.int64)
                for name, attr in (
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                )
            }
            logits = session.run(None, feeds)[0].reshape(-1)
    except Exception as exc:  # noqa: BLE001 - optional native runtime failures must fail closed
        log.warning("Offline reranking unavailable (%s)", type(exc).__name__)
        return None
    best, second = logits.argsort()[-2:][::-1]
    key = pool[best]
    if (
        key in neighbors[:4]
        and logits[best] > -8
        and logits[best] - logits[second] >= 1
    ):
        return key
    return None
