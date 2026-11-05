# Data storage and publication

Publish application code, schemas, ingestion tools and synthetic test fixtures to GitHub. Do not commit source datasets, geographic data exports, observation series, derived evidence manifests or data-bearing acceptance reports. Keep their local working copies.

The private dataset repository is `TimurIshmurzinDS/AI-Su-dataset` on Hugging Face. The incremental basin package uses `ili-balkhash/2026-11-04`; it is not a complete database backup. Original global archives remain references where the package manifest says so.

Install the publication client with `python -m pip install -r requirements-data-publication.txt`. Stage locally with `python scripts/publish_basin_hf.py`. Inspect the manifest under `release/staging/ili-balkhash-2026-11-04` before publication. With valid local Hugging Face credentials, publish using `python scripts/publish_basin_hf.py --publish`. The tool requires the existing repository to be private, preserves existing remote paths and verifies checksums at the returned commit.

Credential lookup prefers process `HF_TOKEN`, then `.env` `HF_TOKEN` / `Hugging_face_token`, then the Hugging Face login cache. A stale `.env` token takes precedence over a refreshed cached login. Never put credentials in Git or send them in chat.

After successful publication, the ignored `release/basin_hf_publication.json` contains the immutable commit and manifest hash. Restore into a clean checkout with `python scripts/publish_basin_hf.py --restore --revision <commit> --manifest-sha256 <hash>`. Existing files with different contents are refused. Restore first, then run the local data/acceptance tools.

Current handoff: the user authorized this private package; upload is pending refreshed Hugging Face authentication. Do not claim the staged files have been uploaded until remote checksum verification succeeds. Older datasets outside the basin package require their own migration; this policy does not assert that all historic repository artifacts have been purged.

The local package also contains historical JRC monthly classifications, WorldPop population rasters and the standalone evidence explorer. Rebuild the explorer with `python scripts/build_basin_evidence_explorer.py`; its output belongs in the private dataset package. JRC no-observation cells remain unknown. WorldPop counts are historical model baselines, not people affected by a hydropower plant. `/api/analytics/assessment/basin-evidence-bundle` joins reviewed zone IDs and calendar months, retains each layer's coverage and source proofs, and explicitly labels population as a different-vintage baseline.
