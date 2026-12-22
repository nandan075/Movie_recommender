"""Validation-only FAISS index comparison with exact blocked references."""
import time

import faiss
import numpy as np

from src.evaluation.protocol import eligible, top_ids


def percentiles(values):
    values = np.asarray(values)
    return {f"p{p}_ms": float(np.percentile(values, p)) if values.size else None for p in (50, 95, 99)}


def unit_block(embeddings, rows):
    block = np.ascontiguousarray(embeddings[rows], dtype=np.float32)
    lengths = np.linalg.norm(block, axis=1)
    if np.any(~np.isfinite(lengths)) or np.any(lengths < 1e-12):
        raise ValueError("Semantic embeddings must contain finite nonzero vectors.")
    if not np.allclose(lengths, 1., atol=2e-4, rtol=0):
        block = np.ascontiguousarray(block / lengths[:, None])
    return block


def exact_blocks(embeddings, rows, vectors, depths, config):
    """FlatIP over disjoint blocks, exact globally without a second resident catalogue."""
    values = [np.empty(0, np.float32) for _ in vectors]
    ids = [np.empty(0, np.int32) for _ in vectors]
    elapsed = np.zeros(len(vectors))
    build = 0.
    for left in range(0, len(rows), config["exact_block_rows"]):
        chosen = rows[left:left + config["exact_block_rows"]]
        start = time.perf_counter()
        index = faiss.IndexFlatIP(embeddings.shape[1])
        index.add(unit_block(embeddings, chosen))
        build += time.perf_counter() - start
        for i, (vector, depth) in enumerate(zip(vectors, depths, strict=True)):
            start = time.perf_counter()
            scores, ids_ = index.search(vector[None], min(depth, len(chosen)))
            merged_ids = np.r_[ids[i], chosen[ids_[0]]]
            merged_scores = np.r_[values[i], scores[0]]
            ids[i] = top_ids(merged_ids, merged_scores, depth)
            sort = np.argsort(merged_ids)
            values[i] = merged_scores[sort[np.searchsorted(merged_ids[sort], ids[i])]]
            elapsed[i] += (time.perf_counter() - start) * 1000
    return ids, elapsed, build


def measure_index(index, ids, vectors, depths, nprobe=None):
    rows, durations = [], []
    old = getattr(index, "nprobe", None)
    try:
        if nprobe is not None:
            index.nprobe = min(nprobe, index.nlist)
        for vector, depth in zip(vectors, depths, strict=True):
            start = time.perf_counter()
            _, indexes = index.search(vector[None], min(depth, len(ids)))
            found = indexes[0][indexes[0] >= 0]
            rows.append(ids[found])
            durations.append((time.perf_counter() - start) * 1000)
    finally:
        if old is not None:
            index.nprobe = old
    return rows, durations


def ann_sweep(engine, samples, input_bytes, config, path, skipped):
    vectors, queries = [], []
    for query, history in samples:
        profile = engine.contexts(query, history)[1]
        if profile is not None:
            vectors.append(profile)
            queries.append(query)
    if not vectors:
        raise ValueError("ANN screening needs validation queries with an anchor or content history.")
    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    attached = engine.index
    query_k = min(config["ann_k"], len(engine.ids))
    depths = [min(len(engine.ids), max(query_k * 3, query_k + len(query.seen) + len(query.anchors)))
              for query in queries]
    rows = engine.ids
    # Verify normalized embeddings across the catalogue before reusing the attached index.
    for left in range(0, len(rows), config["exact_block_rows"]):
        block = engine.embeddings[left:left + config["exact_block_rows"]]
        if not np.allclose(np.linalg.norm(block, axis=1), 1., atol=2e-4, rtol=0):
            raise ValueError("Notebook 02 embeddings must be L2-normalized to reuse its FAISS index.")
    full_exact, exact_ms, exact_build = exact_blocks(engine.embeddings, rows, vectors, depths, config)
    results = []
    best = None
    saved = path / "ann_selected.faiss"

    def evaluate(name, kind, mapping, predictions, durations, reference, seconds, bytes_, params, eligible_choice):
        nonlocal best
        top = min(query_k, len(mapping))
        overlap, rec, covered, by_mode = [], [], [], {"movie": [], "personal": []}
        for ids, exact, query in zip(predictions, reference, queries, strict=True):
            overlap.append(len(set(ids[:top]) & set(exact[:top])) / top)
            candidates = ids[eligible(ids, query, engine.release)][:top]
            value = len(set(candidates) & query.relevant) / len(query.relevant)
            rec.append(value)
            by_mode["personal" if query.user is not None else "movie"].append(value)
            covered.append(len(candidates))
        record = dict(name=name, kind=kind, rows=len(mapping), full_catalogue=len(mapping) == len(rows),
                      k=top, queries=len(queries), ann_recall=float(np.mean(overlap)),
                      candidate_recall=float(np.mean(rec)), candidates=float(np.mean(covered)),
                      candidate_recall_by_mode={mode: float(np.mean(values)) if values else None
                                                for mode, values in by_mode.items()},
                      build_seconds=seconds, size_bytes=bytes_, parameters=params, **percentiles(durations))
        results.append(record)
        threshold = results[0]["p95_ms"] * config["ann_speed_ratio"]
        if (eligible_choice and record["ann_recall"] >= config["ann_min_recall"]
                and record["p95_ms"] <= threshold
                and (best is None or record["p95_ms"] < best["p95_ms"])):
            best = record
            return True
        return False

    evaluate("flat_exact", "flat", rows, full_exact, exact_ms, full_exact, exact_build,
             int(len(rows) * engine.embeddings.shape[1] * 4 + 45), {}, False)
    settings = [None] if not hasattr(attached, "nlist") else sorted(
        {min(int(n), attached.nlist) for n in config["nprobe_values"] + [int(attached.nprobe)]})
    default = None
    for probe in settings:
        kind = "attached_ivf" if probe is not None else "attached_flat"
        params = {"nprobe": probe, "nlist": attached.nlist} if probe is not None else {}
        predictions, ms = measure_index(attached, rows, vectors, depths, probe)
        if evaluate(f"{kind}_{probe}" if probe is not None else kind, kind, rows, predictions, ms,
                    full_exact, None, input_bytes, params, probe is not None) and saved.exists():
            saved.unlink()
        if probe is None or probe == getattr(attached, "nprobe", None):
            default = results[-1]

    max_rows = config["ann_rebuild_rows"]
    if len(rows) > max_rows:
        rng = np.random.default_rng(config["seed"])
        subset = np.sort(rng.choice(rows, max_rows, replace=False))
        exact, ms, seconds = exact_blocks(engine.embeddings, subset, vectors, depths, config)
        evaluate("subset_flat_exact", "flat", subset, exact, ms, exact, seconds,
                 int(len(subset) * engine.embeddings.shape[1] * 4 + 45), {}, False)
        skipped.append({"experiment": "full-catalogue HNSW and alternate IVF builds", "status": "skipped",
                        "reason": "Configured build row limit. Approximate rebuilds benchmarked on the same sampled corpus."})
    else:
        subset, exact = rows, full_exact
    for kind, settings in (("hnsw", config["hnsw_m"]), ("ivf", config["ivf_nlist"])):
        for setting in settings:
            if kind == "ivf" and len(subset) < setting * 4:
                skipped.append({"experiment": f"ivf_nlist_{setting}", "status": "skipped",
                                "reason": "Insufficient vectors for this number of lists"})
                continue
            try:
                start = time.perf_counter()
                d = engine.embeddings.shape[1]
                if kind == "hnsw":
                    index = faiss.IndexHNSWFlat(d, setting, faiss.METRIC_INNER_PRODUCT)
                    index.hnsw.efConstruction = config["hnsw_ef_construction"]
                    variants = config["hnsw_ef"]
                else:
                    index = faiss.IndexIVFFlat(faiss.IndexFlatIP(d), d, setting, faiss.METRIC_INNER_PRODUCT)
                    index.cp.seed = config["seed"]
                    rng = np.random.default_rng(config["seed"])
                    train = rng.choice(subset, min(len(subset), max(setting * 40, config["ann_train_rows"])), replace=False)
                    index.train(unit_block(engine.embeddings, train))
                    variants = sorted({min(n, setting) for n in config["nprobe_values"] if n > 0})
                for left in range(0, len(subset), config["exact_block_rows"]):
                    index.add(unit_block(engine.embeddings, subset[left:left + config["exact_block_rows"]]))
                build = time.perf_counter() - start
                # Size of the serialized FAISS representation without copying the entire index to RAM.
                temporary = path / "ann_benchmark.tmp"
                faiss.write_index(index, str(temporary))
                bytes_ = temporary.stat().st_size
                temporary.unlink()
                for variant in variants:
                    params = {"M": setting, "efSearch": variant, "efConstruction": config["hnsw_ef_construction"]}
                    if kind == "hnsw":
                        index.hnsw.efSearch = variant
                    else:
                        params = {"nlist": setting, "nprobe": variant}
                    predictions, ms = measure_index(index, subset, vectors, depths, params.get("nprobe"))
                    if evaluate(f"{kind}_{setting}_{variant}", kind, subset, predictions, ms, exact, build, bytes_,
                                params, len(subset) == len(rows) and bytes_ <= config["max_index_artifact_mib"] * 2**20):
                        faiss.write_index(index, str(saved))
                        np.save(path / "ann_selected_ids.npy", subset, allow_pickle=False)
                del index
            except (RuntimeError, MemoryError) as error:
                skipped.append({"experiment": f"{kind}_{setting}", "status": "failed", "reason": str(error)})
    chosen = best or default
    if chosen["kind"] in {"ivf", "hnsw"}:
        restore_ann(engine, chosen, path)
    else:
        engine.select_index(attached, rows, chosen["kind"], chosen["parameters"])
        for file in (saved, path / "ann_selected_ids.npy"):
            file.unlink(missing_ok=True)
    created = chosen["kind"] in {"ivf", "hnsw"}
    return results, {**chosen, "used_attached_fallback": best is None,
                     "index_path": "ann_selected.faiss" if created else "02_content/semantic.faiss",
                     "index_row_ids": "ann_selected_ids.npy" if created else "02_content/embedding_movie_ids.npy"}


def restore_ann(engine, chosen, path):
    if chosen["kind"] in {"ivf", "hnsw"}:
        index = faiss.read_index(str(path / "ann_selected.faiss"))
        ids = np.load(path / "ann_selected_ids.npy", allow_pickle=False)
        if chosen["kind"] == "hnsw":
            index.hnsw.efSearch = chosen["parameters"]["efSearch"]
    else:
        index, ids = engine.legacy.content.index, engine.ids
    engine.select_index(index, ids, chosen["kind"], chosen["parameters"])
