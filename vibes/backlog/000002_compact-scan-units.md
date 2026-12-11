# Compact the unit files of finished scans

project: ca_gold_pan
type: optimization
priority: low
status: open
created: 2026-12-11
updated: 2026-12-11
related: vibes/000003_scanner-plan.md (M3, decision 4); ca_gold_pan/python/ca_gold_pan/scan.py

## Description

A scan writes one Parquet file per unit of 65 536 index slots. A finished scan could be
compacted into a few larger files (fewer files to open, bigger row groups, better
compression), e.g. `ca_gold_pan scan compact NAME`, keeping the unit layout's guarantees
(resume, `find_row` by index) or replacing them with a marker that the scan is final.

## Impact

Small today: at ~500 runs/s a unit is ~2 minutes of work, so even a day-long scan has ~700
files, which DuckDB reads without trouble. Worth doing if scans reach 10^4+ units, if query
times over many scans suffer from the file count, or together with a codec change (e.g. a
higher zstd level for archived scans).
