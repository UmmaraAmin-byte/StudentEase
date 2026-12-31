"""Search vectors from bge-small-en-v1.5. It runs on a normal processor."""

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
    options.intra_op_num_threads = 4
    session = onnxruntime.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer.compile(), session


def embed(texts: list[str]) -> list[list[float]]:
    tokenizer, session = _load()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), 16):
        encoded = tokenizer.encode_batch(texts[start : start + 16])
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        output = session.run(
            None,
            {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)},
        )[0][:, 0]
        vectors += (output / np.linalg.norm(output, axis=1, keepdims=True)).tolist()
    return vectors


def embed_question(text: str) -> list[float]:
    return embed([_QUESTION + text])[0]
