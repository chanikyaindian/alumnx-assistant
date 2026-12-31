"""Local MiniLM embeddings. The server never downloads model files."""

import os
from pathlib import Path

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FILES = ("tokenizer.json", "onnx/model.onnx")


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
