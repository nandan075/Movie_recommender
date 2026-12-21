# Known limitations

- No full Notebook 08 run or real release assembly has been completed here. Do not infer production accuracy or capacity from synthetic tests.
- The frozen ranker learned a different candidate distribution. A cold candidate can still disappear at either stage. Semantic eligibility does not establish relevance. Unobserved items are unlabeled, and TMDB-only movies generally lack MovieLens labels.
- The exact cold-only comparison uses at most five queries. The existing IVF search is approximate. A full separate cold index has no measured latency advantage yet. A low fill rate can also reflect too few eligible movies.
- A release-date cutoff uses the historical preprocessing conventions. Missing dates can pass it. Historical interaction splits do not turn the metadata snapshot into a historical catalogue.
- Sparse-history thresholds are evaluated on the existing retrospective query mix. New app users have no matching trained user factor unless the operator supplies a trusted mapping. Explicit preference filters can return few or no results.
- The frozen full index is Notebook 02 IVFFlat, with the Notebook 06 probe setting for semantic augmentation. The small fixture uses FlatIP. This integration disables incremental changes to both base indexes and any replacement IVF/HNSW index. All require coordinated mapping and feature releases. Only the offline FlatIP sidecar accepts newly encoded rows during a rebuild. It requires eligible, released titles and a stable ordered input snapshot. It provides semantic search only.
- Offline ingestion tests use a fixture encoder. Live ingestion, external key reconciliation, remote model downloads, network latency, load testing, FastAPI, NestJS and React are outside this validation.
- Private inputs include historical interactions and trained factors. Plan data access, retention and licensing review before any external use.
