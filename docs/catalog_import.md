# Import a canonical movie catalogue

For an isolated Compose database, use the [container import commands](phase1_docker_verification.md#prepare-once-or-reuse-existing-data). The named volume and native PostgreSQL directory are independent. Check the target database identity before any rerun.

Use the extracted private Notebook 01 output pinned by the reviewed Notebook 08 manifest. Substitute `"$HOME\Downloads\01_preprocessing"` for the source path below if using the default release input directory. Required files are manifest.json, catalogue.parquet, movielens_id_map.parquet, tmdb_id_map.parquet and preprocessing_report.json. The script verifies the completed stage, schema, sizes, SHA-256 hashes, source count and identity. It never reads historical ratings or creates accounts.

From the root after following [setup](development_setup.md), run the importer twice with different report names.

```powershell
.\.venv\Scripts\python.exe scripts/catalog.py artifacts/01_preprocessing --batch-size 2000 --report reports/local/first.json
.\.venv\Scripts\python.exe scripts/catalog.py artifacts/01_preprocessing --report reports/local/repeat.json
.\.venv\Scripts\python.exe scripts/catalog.py artifacts/01_preprocessing --resolve 0 123 456 --report reports/local/ids.json
```

The resolve option checks the configured database and reports unavailable IDs. IDs are only meaningful within the correct snapshot. Compare the full engine identity with CatalogSnapshot before linking them. Use a separate database for fixtures and a different database for a changed source snapshot. Never reassign an integer ID to a new key in place.

## Behavior

- PyArrow streams bounded batches. A compact integer array indexes the TMDB map. A dictionary retains every MovieLens alias. Source keys preserve the existing TMDB or unlinked MovieLens namespace. Valid unique IMDb strings keep their prefix and zeroes. Ambiguous or malformed optional IMDb links are omitted. No numeric cross-source joins occur.
- Original language und and empty strings become null. Dates use the date component of Notebook 01 timestamps. Optional art, runtime, popularity and aggregate ratings remain null when absent. Source titles are retained as supplied, including upstream fallbacks. The importer creates no titles.
- The first import records a snapshot. Each batch uses a transaction, a temporary typed staging table and parameterized JSON records. Conflict updates apply only to changed metadata. Relationship inserts ignore existing identical links. The importer does not remove curated links or change availability. An advisory lock allows one importer at a time. A new run clears verifiedRows until dense canonical coverage is established again. Interrupted imports leave browsing available but block ranking.
- Duplicate canonical rows count separately. Invalid records are rejected. A conflicting external owner rolls back the affected batch, then splitting isolates the bad row. A malformed map or fingerprint aborts the run. Already successful batches remain committed. Correct the source or deployment issue, review the report and rerun against the same snapshot.
- A complete report requires every expected canonical integer to resolve uniquely. Check rejected entries, missing canonical IDs, external counts, missing values, languages, genre links, and the second run’s unchanged count. A failed database connection or interruption can prevent writing a report.

See the [first](import-first.json), [repeat](import-repeat.json) and [recommendation ID](fixture_resolution.json) fixture reports. These are synthetic measurements. Only a complete verified Notebook 01 export can establish full coverage.

Expect 1,538,596 rows, no missing IDs and a fully unchanged repeat. Reports include elapsed seconds and the total database size in bytes. Run `scripts/benchmark.py` for separate lookup timings. Inspect the actual plans on the full database before inferring index performance. A smoke source requires the CLI flag `--fixture` and a separate database ending in `_test`.
