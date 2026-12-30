# Installed Python package benchmark

Measured on 30 December 2026 using the `cinematch` wheel on Linux x86-64 in WSL2 on the existing 16 GB Windows laptop. The guest exposed 7,531.66 MiB to Linux. The virtual environment used the previously verified CPU dependencies. The installed wheel and its runtime sources were imported from site-packages with the repository outside the import path. The model and fixtures were local and read-only, and the process had networking disabled. The inference process ran alone.

| Measurement | Installed package result |
| --- | ---: |
| Model ID | `cinematch-08-ecc3331475380f9d` |
| Canonical movies | 1,538,596 |
| Runtime files including manifest | 19 |
| Model and catalogue on disk | 5,523,289,381 bytes (5.14 GiB) |
| Load with verification | 67.49 s |
| Process RSS after load | 6,313.41 MiB |
| Peak process RSS | 6,778.04 MiB |
| Movie top-10 P50 / P95 / P99 | 34.01 / 76.67 / 452.39 ms |
| Personalized top-10 P50 / P95 / P99 | 11.17 / 56.63 / 136.96 ms |

Each latency row covers 100 sequential resident requests with four CPU threads. Movie requests rotate 20 canonical seeds. Personal requests rotate six three-rating profiles. Times include the Python API and ranking and exclude catalogue title-search latency. One known cold anchor, canonical ID 302019, returned ten distinct `nb7_rollback` recommendations without returning the seed. Empty and one-rating histories also returned results. One benchmark run demonstrates compatibility on the tested laptop. Peak usage, paging and high tail latency warrant extra headroom for concurrent workloads.

Run separately from training or another loaded inference process. The verification script reports a JSON object.

```bash
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python benchmarks/benchmark_inference.py artifacts/final --requests 100
```

The saved Notebook 08 movie P95 was 21.37 ms and personal P95 was 20.58 ms on the historical cohort. Those measurements used the original workload and timing boundary. The packaging benchmark uses a local laptop, selected live inputs and a different history mixture. [Historical metrics](model_evaluation.md) · [Runtime inventory](release_artifacts.json)
