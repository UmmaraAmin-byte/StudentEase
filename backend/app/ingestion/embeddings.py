"""Search vectors from bge-small-en-v1.5. It runs on a normal processor."""

import os
from functools import lru_cache
from typing import Any

import numpy as np

from app.config import get_settings

MODEL = "BAAI/bge-small-en-v1.5"
# The model was trained with this sentence in front of questions, but not of passages.
_QUESTION = "Represent this sentence for searching relevant passages: "


@lru_cache
def _load() -> tuple[Any, Any]:
    import onnxruntime
    from tokenizers import Padding, Tokenizer, Truncation

    folder = get_settings().models_dir
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.truncation = Truncation(max_length=512)
    tokenizer.padding = Padding()
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
    # Without this, the memory of the longest texts is kept for good.
    options.enable_cpu_mem_arena = False
    session = onnxruntime.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer.compile(), session


def embed(texts: list[str]) -> list[list[float]]:
    tokenizer, session = _load()
    vectors: list[list[float]] = [[]] * len(texts)
    # Texts of about the same length go together, because short ones are filled up to the longest.
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    for start in range(0, len(texts), 16):
        batch = order[start : start + 16]
        encoded = tokenizer.encode_batch([texts[i] for i in batch])
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        output = session.run(
            None,
            {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)},
        )[0][:, 0]
        output = output / np.linalg.norm(output, axis=1, keepdims=True)
        for i, vector in zip(batch, output.tolist(), strict=True):
            vectors[i] = vector
    return vectors


def embed_question(text: str) -> list[float]:
    return embed([_QUESTION + text])[0]
