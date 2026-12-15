"""Optional multilingual E5 embeddings for titles and source passages."""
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
PASSAGE_CHARS = 640
PASSAGE_OVERLAP = 160
RULING_PROFILE = "ruling-passages"
LEGISLATION_PROFILE = "legislation-passages"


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
    """Cover the ruling body with overlapping passages and their original character offsets."""
    rows = connection.execute(
        "SELECT t.body, d.rowid FROM documents d JOIN document_text t ON d.rowid=t.rowid "
        "WHERE d.kind = 'Ruling' AND t.body <> ''"
    )
    yield from overlapping_passages(rows)


def legislation_embedding_rows(connection):
    from tools.search import PASSAGE_LEGISLATION

    rows = connection.execute(
        "SELECT t.body, d.rowid FROM documents d JOIN document_text t ON d.rowid=t.rowid "
        f"WHERE {PASSAGE_LEGISLATION} AND t.body <> ''"
    )
    yield from overlapping_passages(rows)


def overlapping_passages(rows):
    step = PASSAGE_CHARS - PASSAGE_OVERLAP
    for body, rowid in rows:
        for offset in range(0, max(1, len(body) - PASSAGE_OVERLAP), step):
            yield body[offset:offset + PASSAGE_CHARS], rowid, offset


def embed_index(connection, generation, path, model_dir, threads, *, rulings=False, legislation=False):
    if rulings and legislation:
        raise ValueError("choose one passage corpus per vector file")
    encoder = Encoder(model_dir, threads)
    np = encoder.np
    body_passages = rulings or legislation
    if rulings:
        profile, source = RULING_PROFILE, ruling_embedding_rows(connection)
    elif legislation:
        profile, source = LEGISLATION_PROFILE, legislation_embedding_rows(connection)
    else:
        profile, source = "title", connection.execute("SELECT title, rowid, 0 FROM documents")
    # Group repeated texts and batch texts of roughly equal length to reduce padding.
    rows = sorted(source, key=lambda row: (len(row[0]), row[0], row[1]))
    unique = dict.fromkeys(body for body, _, _ in rows)
    passage_hashes = {body: hashlib.sha256(body.encode()).digest() for body in unique} if body_passages else {}
    text_index = {}
    previous_vectors = np.empty((0, DIMENSIONS), dtype=np.float16)
    if path.exists():
        # Gazette passages used the same encoding and can still be reused by hash.
        reusable_profiles = (profile, "gazette-legislation-passages") if legislation else (profile,)
        with np.load(path, allow_pickle=False) as previous:
            if (previous["revision"].item() == REVISION
                    and (previous["profile"].item() if "profile" in previous else "title") in reusable_profiles):
                if body_passages:
                    old_positions = {key.tobytes(): i for i, key in enumerate(previous["passage_hashes"])}
                    matches = {body: old_positions[key] for body, key in passage_hashes.items() if key in old_positions}
                    text_index = {body: i for i, body in enumerate(matches)}
                    previous_vectors = previous["vectors"][list(matches.values())]
                elif append_prefix(connection, generation, previous["generation"].item(), previous["rowids"].tolist(),
                                   ((body, rowid) for body, rowid, _ in rows)):
                    previous_positions = dict(zip(previous["rowids"].tolist(), previous["positions"].tolist()))
                    text_index = {body: previous_positions[rowid] for body, rowid, _ in rows if rowid in previous_positions}
                    previous_vectors = previous["vectors"]
    # Every input and its generation is fixed before releasing the SQLite read snapshot.
    connection.commit()
    texts = [body for body in unique if body not in text_index]
    reused = len(previous_vectors)
    text_index.update((body, i) for i, body in enumerate(texts, reused))
    vectors = np.empty((reused + len(texts), DIMENSIONS), dtype=np.float16)
    vectors[:reused] = previous_vectors
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        vectors[reused + start:reused + start + len(batch)] = encoder.encode(
            batch, "passage", max_length=192 if body_passages else 48)
        if start % (32 * BATCH_SIZE) == 0:
            print(f"Embedded {start + len(batch):,}/{len(texts):,} distinct {profile} texts", file=sys.stderr, flush=True)
    rowids = np.array([rowid for _, rowid, _ in rows], dtype=np.int64)
    positions = np.array([text_index[body] for body, _, _ in rows], dtype=np.int32)
    extra = {}
    if body_passages:
        extra["offsets"] = np.array([offset for _, _, offset in rows], dtype=np.int32)
        extra["passage_hashes"] = np.frombuffer(b"".join(passage_hashes[body] for body in text_index),
                                               dtype=np.uint8).reshape(len(vectors), 32)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".vectors-") as directory:
        temporary = Path(directory) / "vectors.npz"
        np.savez(temporary, generation=generation, revision=REVISION, profile=profile, rowids=rowids,
                 positions=positions, vectors=vectors, **extra)
        temporary.replace(path)
    count_type = "passages" if body_passages else "titles"
    return {"documents": len(set(rowids.tolist())) if body_passages else len(rows),
            f"distinct_{count_type}": len(vectors), f"reused_{count_type}": reused,
            "encoder": MODEL, "vectors": str(path)}


def merge_semantic_ranks(title_rank, ruling_rank, limit):
    scores = Counter()
    for ranked in (ruling_rank, title_rank):
        for rank, rowid in enumerate(ranked, 1):
            scores[rowid] += 1 / (3 + rank)
    return [rowid for rowid, _ in scores.most_common(limit)]


def semantic_search(path, generation, model_dir, *, ruling_path=None, ruling_generation=None,
                    legislation_path=None, legislation_generation=None):
    import numpy as np

    with np.load(path, allow_pickle=False) as index:
        profile = index["profile"].item() if "profile" in index else "title"
        if index["generation"].item() != generation or index["revision"].item() != REVISION or profile != "title":
            raise ValueError("the vectors belong to a different index or encoder; rerun embed")
        titles = index["vectors"].astype(np.float32), index["rowids"], index["positions"]
    passage_indexes = []
    for sidecar, expected_generation, expected_profile in (
            (ruling_path, ruling_generation, RULING_PROFILE),
            (legislation_path, legislation_generation, LEGISLATION_PROFILE)):
        if sidecar is None or not sidecar.is_file():
            continue
        with np.load(sidecar, allow_pickle=False) as index:
            if (index["generation"].item() == (expected_generation or generation) and index["revision"].item() == REVISION
                    and "profile" in index and index["profile"].item() == expected_profile):
                passage_indexes.append((index["vectors"].astype(np.float32), index["rowids"],
                                        index["positions"], index["offsets"]))
    encoder = Encoder(model_dir, threads=2)

    def rank_rows(index, vector, allowed):
        matrix, rowids, positions = index
        scores = (matrix @ vector)[positions]
        candidate_rows = np.arange(len(rowids)) if allowed is None else np.flatnonzero(np.isin(rowids, allowed))
        return candidate_rows[np.argsort(-scores[candidate_rows], kind="stable")], scores

    def rank(query, limit, allowed):
        vector = encoder.encode([query], "query")[0]
        ranked_titles, _ = rank_rows(titles, vector, allowed)
        title_rank = titles[1][ranked_titles[:limit]].tolist()
        if not passage_indexes:
            return title_rank
        passages = {}
        for group in passage_indexes:
            ranked, scores = rank_rows(group[:3], vector, allowed)
            best_in_group = {}
            for index in ranked:
                best_in_group.setdefault(int(group[1][index]), (scores[index], int(group[3][index])))
                if len(best_in_group) >= limit:
                    break
            passages.update(best_in_group)
        passage_rank = sorted(passages, key=lambda rowid: -passages[rowid][0])[:limit]
        offsets = {rowid: passages[rowid][1] for rowid in passage_rank}
        return {rowid: offsets.get(rowid) for rowid in merge_semantic_ranks(title_rank, passage_rank, limit)}

    return rank
