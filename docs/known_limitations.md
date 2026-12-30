# Known limitations

- Notebook 08 remains the validated baseline. In the held-out top ten both selected routes recorded zero relevant cold items. Notebook 09's better experimental shortlist retention did not qualify any challenger for promotion. [Notebook 09 analysis](notebook09_implementation_report.md)
- Temporal checks prevent future interactions from becoming features. Repeated historical cohorts, biased exposure and absent counterfactual feedback limit generalization. Case coverage differs by language, release age and whether a title was linked to MovieLens. [Evaluation protocol](evaluation_protocol.md)
- The full bundle uses fixed metadata and embeddings from the reviewed catalogue. Title aliases, missing language, missing dates and missing overview affect lookup and signal quality. Anonymized source identifiers and ratings are private artifacts and must stay out of published notebooks.
- Historical fallback behavior helps new users and sparse histories. Reliable prediction of interest in unheard-of cold items remains unverified. The selected engine can serve recommendations for cold catalogue anchors using the signals present in the frozen artefacts.
- Reproducing the exact release requires checksum-matched source exports. Later bulk dataset snapshots can alter canonical IDs or leave the original review scope.
- The reviewed CPU environment uses patched PyArrow wheels. Remaining advisories concern paths outside CineMatch's supported inference interface. Use the pinned manifest and trusted artifact storage. [Dependency security review](dependency_security.md)
