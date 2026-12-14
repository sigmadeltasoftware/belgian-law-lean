"""Optional multilingual E5 embeddings for titles and ruling excerpts."""
from collections import Counter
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

    def encode(self, texts, role, *, max_length=None):
        self.tokenizer.enable_truncation(max_length=max_length or (48 if role == "passage" else 128))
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


def ruling_embedding_rows(connection):
    """Use a bounded lead excerpt while keeping the SQLite document row ID."""
    return connection.execute(
        "SELECT substr(t.body, 1, 1200), d.rowid FROM documents d JOIN document_text t ON d.rowid=t.rowid "
        "WHERE d.kind = 'Ruling' AND t.body <> ''"
    )


def embed_index(connection, generation, path, model_dir, threads, *, rulings=False):
    encoder = Encoder(model_dir, threads)
    np = encoder.np
    profile = "ruling-lead" if rulings else "title"
    # Group repeated texts and batch texts of roughly equal length to reduce padding.
    source = ruling_embedding_rows(connection) if rulings else connection.execute("SELECT title, rowid FROM documents")
    rows = sorted(source, key=lambda row: (len(row[0]), row[0], row[1]))
    text_index = {}
    previous_vectors = np.empty((0, DIMENSIONS), dtype=np.float16)
    if path.exists():
        with np.load(path, allow_pickle=False) as previous:
            rowids = previous["rowids"]
            if (previous["revision"].item() == REVISION
                    and (previous["profile"].item() if "profile" in previous else "title") == profile
                    and append_prefix(connection, generation, previous["generation"].item(), rowids.tolist(), rows)):
                previous_positions = dict(zip(rowids.tolist(), previous["positions"].tolist()))
                text_index = {body: previous_positions[rowid] for body, rowid in rows if rowid in previous_positions}
                previous_vectors = previous["vectors"]
    # Every input and its generation is fixed before releasing the SQLite read snapshot.
    connection.commit()
    texts = [body for body in dict.fromkeys(body for body, _ in rows) if body not in text_index]
    reused = len(previous_vectors)
    text_index.update((body, i) for i, body in enumerate(texts, reused))
    vectors = np.empty((reused + len(texts), DIMENSIONS), dtype=np.float16)
    vectors[:reused] = previous_vectors
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        vectors[reused + start:reused + start + len(batch)] = encoder.encode(
            batch, "passage", max_length=128 if rulings else 48)
        if start % (32 * BATCH_SIZE) == 0:
            print(f"Embedded {start + len(batch):,}/{len(texts):,} distinct {profile} texts", file=sys.stderr, flush=True)
    rowids = np.array([rowid for _, rowid in rows], dtype=np.int64)
    positions = np.array([text_index[body] for body, _ in rows], dtype=np.int32)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".vectors-") as directory:
        temporary = Path(directory) / "vectors.npz"
        np.savez(temporary, generation=generation, revision=REVISION, profile=profile, rowids=rowids,
                 positions=positions, vectors=vectors)
        temporary.replace(path)
    count_type = "excerpts" if rulings else "titles"
    return {"documents": len(rows), f"distinct_{count_type}": len(vectors), f"reused_{count_type}": reused,
            "encoder": MODEL, "vectors": str(path)}


def merge_semantic_ranks(title_rank, ruling_rank, limit):
    scores = Counter()
    for ranked in (ruling_rank, title_rank):
        for rank, rowid in enumerate(ranked, 1):
            scores[rowid] += 1 / (60 + rank)
    return [rowid for rowid, _ in scores.most_common(limit)]


def semantic_search(path, generation, model_dir, *, ruling_path=None):
    import numpy as np

    with np.load(path, allow_pickle=False) as index:
        profile = index["profile"].item() if "profile" in index else "title"
        if index["generation"].item() != generation or index["revision"].item() != REVISION or profile != "title":
            raise ValueError("the vectors belong to a different index or encoder; rerun embed")
        titles = index["vectors"].astype(np.float32), index["rowids"], index["positions"]
    rulings = None
    if ruling_path is not None and ruling_path.is_file():
        with np.load(ruling_path, allow_pickle=False) as index:
            if (index["generation"].item() == generation and index["revision"].item() == REVISION
                    and "profile" in index and index["profile"].item() == "ruling-lead"):
                rulings = index["vectors"].astype(np.float32), index["rowids"], index["positions"]
    encoder = Encoder(model_dir, threads=2)

    def rank_rows(index, vector, limit, allowed):
        matrix, rowids, positions = index
        scores = (matrix @ vector)[positions]
        candidate_rows = np.arange(len(rowids)) if allowed is None else np.flatnonzero(np.isin(rowids, allowed))
        if not len(candidate_rows):
            return []
        best = candidate_rows[np.argsort(-scores[candidate_rows], kind="stable")[:limit]]
        return rowids[best].tolist()

    def rank(query, limit, allowed):
        vector = encoder.encode([query], "query")[0]
        title_rank = rank_rows(titles, vector, limit, allowed)
        if rulings is None:
            return title_rank
        return merge_semantic_ranks(title_rank, rank_rows(rulings, vector, limit, allowed), limit)

    return rank
