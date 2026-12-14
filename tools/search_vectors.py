"""Optional multilingual E5 title embeddings for the local search index."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.request import urlopen

MODEL = "Xenova/multilingual-e5-small"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "onnx/model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
}
BATCH_SIZE = 128
DIMENSIONS = 384


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download_model(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = directory / Path(name).name
        if target.is_file() and file_hash(target) == digest:
            continue
        with tempfile.TemporaryDirectory(dir=directory, prefix=".model-") as work:
            pending = Path(work) / target.name
            with urlopen(f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}", timeout=90) as response:
                with pending.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
            if file_hash(pending) != digest:
                raise ValueError(f"{name}: encoder file checksum mismatch")
            pending.replace(target)
    return {"model": MODEL, "revision": REVISION, "directory": str(directory)}


class Encoder:
    def __init__(self, path, threads):
        import numpy as np
        import onnxruntime as runtime
        from tokenizers import Tokenizer

        for name, expected in FILES.items():
            filename = path / Path(name).name
            if file_hash(filename) != expected:
                raise ValueError(f"{filename}: encoder file checksum mismatch")
        if threads <= 0:
            raise ValueError("the encoder needs at least one thread")
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = runtime.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = runtime.InferenceSession(str(path / "model_quantized.onnx"), options,
                                                providers=["CPUExecutionProvider"])

    def encode(self, texts, role):
        self.tokenizer.enable_truncation(max_length=48 if role == "passage" else 128)
        encodings = self.tokenizer.encode_batch([f"{role}: {text}" for text in texts])
        np = self.np
        mask = np.array([row.attention_mask for row in encodings], dtype=np.int64)
        hidden, = self.session.run(None, {
            "input_ids": np.array([row.ids for row in encodings], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(mask),
        })
        vectors = np.einsum("ijk,ij->ik", hidden, mask, dtype=np.float32, casting="unsafe")
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def append_prefix(connection, generation, previous, rowids, rows):
    marker = connection.execute("SELECT value FROM metadata WHERE name=?", (f"append:{previous}",)).fetchone()
    if marker is not None:
        expected = [rowid for _, rowid in rows if rowid <= int(marker[0])]
    elif previous == generation:
        expected = [rowid for _, rowid in rows]
    else:
        return False
    return sorted(expected) == sorted(rowids)


def embed_index(connection, generation, path, model_dir, threads):
    encoder = Encoder(model_dir, threads)
    np = encoder.np
    # Group repeated titles and batch titles of roughly equal length to reduce padding.
    rows = sorted(connection.execute("SELECT title, rowid FROM documents"),
                  key=lambda row: (len(row[0]), row[0], row[1]))
    title_index = {}
    previous_vectors = np.empty((0, DIMENSIONS), dtype=np.float16)
    if path.exists():
        with np.load(path, allow_pickle=False) as previous:
            rowids = previous["rowids"]
            if (previous["revision"].item() == REVISION
                    and append_prefix(connection, generation, previous["generation"].item(), rowids.tolist(), rows)):
                previous_positions = dict(zip(rowids.tolist(), previous["positions"].tolist()))
                title_index = {title: previous_positions[rowid] for title, rowid in rows if rowid in previous_positions}
                previous_vectors = previous["vectors"]
    titles = [title for title in dict.fromkeys(title for title, _ in rows) if title not in title_index]
    reused = len(previous_vectors)
    title_index.update((title, i) for i, title in enumerate(titles, reused))
    vectors = np.empty((reused + len(titles), DIMENSIONS), dtype=np.float16)
    vectors[:reused] = previous_vectors
    for start in range(0, len(titles), BATCH_SIZE):
        batch = titles[start:start + BATCH_SIZE]
        vectors[reused + start:reused + start + len(batch)] = encoder.encode(batch, "passage")
        if start % (32 * BATCH_SIZE) == 0:
            print(f"Embedded {start + len(batch):,}/{len(titles):,} distinct titles", file=sys.stderr, flush=True)
    rowids = np.array([rowid for _, rowid in rows], dtype=np.int64)
    positions = np.array([title_index[title] for title, _ in rows], dtype=np.int32)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".vectors-") as directory:
        temporary = Path(directory) / "vectors.npz"
        np.savez(temporary, generation=generation, revision=REVISION, rowids=rowids,
                 positions=positions, vectors=vectors)
        temporary.replace(path)
    return {"documents": len(rows), "distinct_titles": len(vectors), "reused_titles": reused,
            "encoder": MODEL, "vectors": str(path)}


def semantic_search(path, generation, model_dir):
    import numpy as np

    with np.load(path, allow_pickle=False) as index:
        if index["generation"].item() != generation or index["revision"].item() != REVISION:
            raise ValueError("the vectors belong to a different index or encoder; rerun embed")
        matrix = index["vectors"].astype(np.float32)
        rowids = index["rowids"]
        positions = index["positions"]
    encoder = Encoder(model_dir, threads=2)

    def rank(query, limit, allowed):
        vector = encoder.encode([query], "query")[0]
        scores = (matrix @ vector)[positions]
        candidate_rows = np.arange(len(rowids)) if allowed is None else np.flatnonzero(np.isin(rowids, allowed))
        if not len(candidate_rows):
            return []
        best = candidate_rows[np.argsort(-scores[candidate_rows], kind="stable")[:limit]]
        return rowids[best].tolist()

    return rank
