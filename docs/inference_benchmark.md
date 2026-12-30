# Installed Python package benchmark

Measured on 30 December 2026 using installed CPU wheels in WSL2 on the same 16 GB Windows laptop. A pre-v2 comparison used PyArrow 23.0.1. The v2 measurement used PyArrow 27.0.0. Both used the pinned model and 100 warm requests per ranking route. The model and fixtures were read-only and the inference container had networking disabled.

| Measurement | v2.0.0 with PyArrow 27.0.0 | Earlier package baseline |
| --- | ---: | ---: |
| Model ID | `cinematch-08-ecc3331475380f9d` | Same |
| Canonical movies | 1,538,596 | Same |
| Runtime files including manifest | 19 | Same |
| Model and catalogue on disk | 5,523,289,381 bytes (5.14 GiB) | Same |
| Load with verification | 149.10 s | 67.49 s |
| Process RSS after load | 6,365.26 MiB | 6,313.41 MiB |
| Peak process RSS | 6,696.29 MiB | 6,778.04 MiB |
| Movie top-10 P50 / P95 / P99 | 39.60 / 169.50 / 665.26 ms | 34.01 / 76.67 / 452.39 ms |
| Personalized top-10 P50 / P95 / P99 | 14.76 / 127.44 / 295.79 ms | 11.17 / 56.63 / 136.96 ms |

Each latency row covers 100 sequential resident requests with four CPU threads. Movie requests rotate 20 canonical seeds. Personal requests rotate six three-rating profiles. Times include the Python API and ranking and exclude catalogue title-search latency. One known cold anchor, canonical ID 302019, returned ten distinct `nb7_rollback` recommendations without returning the seed. Empty and one-rating histories also returned results. The v2 run was slower on this host, including about 2.2× the earlier P95 for both routes. The guest exposed 7,531.65 MiB and was paging during the v2 run. Timing also includes catalogue loading and host I/O. These sequential runs establish functionality and observed performance under their respective conditions. They cannot isolate PyArrow as the cause of the slowdown. Peak memory and tail latency remain important when scheduling concurrent workloads.

Run separately from training or another loaded inference process. The verification script reports a JSON object.

```bash
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python benchmarks/benchmark_inference.py artifacts/final --requests 100
```

The saved Notebook 08 movie P95 was 21.37 ms and personal P95 was 20.58 ms on the historical cohort. Those measurements used the original workload and timing boundary. The packaging benchmark uses a local laptop, selected live inputs and a different history mixture. [Historical metrics](model_evaluation.md) · [Runtime inventory](release_artifacts.json)
