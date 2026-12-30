# Reconstructing the reviewed release

## Local CPU release

Use the checksum-matched outputs from Notebooks 01–04, 06 and 07, along with the saved `08_final_models.zip`. Stage 05 remains part of the original Notebook 08 Kaggle validation. Keep the source private and use the attached files or authorized versions. `CineMatch.from_artifacts` accepts the assembled runtime directory, while `08_final_models.zip` is a validation archive. Use a fixed input directory with one stage folder or archive per required stage. When both exist, the release verifier prefers a stage folder. Preserve the original manifest bytes.

```bash
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.11.0+cpu'
python -m pip install '.[research]'
python -m scripts.release08 reference --inputs artifacts/inputs08
python -m scripts.release08 check --inputs artifacts/inputs08
python -m scripts.release08 assemble --inputs artifacts/inputs08 --dest artifacts/final
python -m scripts.release08 verify --dest artifacts/final
python -m scripts.release08 replay --inputs artifacts/inputs08 --dest artifacts/final
```

`reference` verifies the original saved metrics files. `check` verifies stage compatibility and required upstream bytes. `assemble` copies the approved payloads into a previously nonexistent destination. Skip assembly when a verified bundle already exists. `verify` checks the pinned manifest and all payload SHA-256 digests without creating a resident engine. `replay` loads the standalone package, verifies the original query sets, requires identical ordered IDs and compares scores using `atol=1e-6`, `rtol=1e-5` and metrics within `1e-10`.

Keep the package dependencies fixed for faithful comparison. On a 16 GB machine, run inference benchmarks and evaluation sequentially. Disk usage also includes private stage archives and temporary files while reading ZIP inputs. [Artifact file contract](artifact_manifest.md)

## Historical validation on Kaggle

1. Import [Notebook 08](../notebooks/08_final_model_validation.ipynb) into a private Kaggle notebook.
2. Attach Notebook 01–07 outputs by exact upstream fingerprint and original manifest. A flat stage ZIP or the complete folder is accepted. Prefer folder inputs for large data.
3. Use CPU, `smoke=False` and the recorded configuration. The notebook validates saved models and compares policies. It does not train a new model or use held-out scores to choose a policy.
4. Save and run all. Confirm control replay, complete validation manifest, and the generated `08_final_models.zip`. Preserve all required source exports for local assembly.
5. Inspect the selected policies, historical counts, cold coverage and paired comparisons. Any difference from the approved output requires separate review and must stay separate from the pinned release. [Kaggle notebook sequence](kaggle_execution_guide.md)

For a release sourced from different inputs, build and evaluate it independently. The public loader is intentionally pinned to this one validated model. [Dataset rights and provenance](../DATA_CARD.md)
