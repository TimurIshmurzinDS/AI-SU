AI-For-Energy вЂ” portable database export
=========================================

Contents
--------

postgres/aiforenergy.dump
    Full PostgreSQL backup in pg_dump custom format.

postgres/schema.sql
    Human-readable schema-only PostgreSQL dump.

graphdb/semantic.nt
    RDF N-Triples export of:
    https://aiforenergy.kz/graph/semantic

graphdb/provenance.nt
    RDF N-Triples export of:
    https://aiforenergy.kz/graph/provenance

restore_data.ps1
    Restore helper for PostgreSQL + GraphDB.

manifest.json
    Export metadata and SHA-256 checksums.


Requirements on another computer
--------------------------------

1. PostgreSQL installed.
2. GraphDB installed and running.
3. An empty GraphDB repository named:
       hydro-kg
4. pg_restore available in PATH.
5. A target PostgreSQL database already created.


Example PostgreSQL preparation
------------------------------

createdb aiforenergy

PowerShell:

$env:DATABASE_URL = "postgresql://postgres:PASSWORD@localhost:5432/aiforenergy"


Restore
-------

From this export directory:

powershell -ExecutionPolicy Bypass -File .\restore_data.ps1


Important
---------

The restore script runs pg_restore with:

    --clean --if-exists

so the target PostgreSQL database is replaced by the exported state.

For GraphDB it clears ONLY these two named graphs before import:

    https://aiforenergy.kz/graph/semantic
    https://aiforenergy.kz/graph/provenance

Other named graphs in the repository are not touched.


Export snapshot
---------------

GraphDB repository:
    hydro-kg

Semantic triples:
    732

Provenance triples:
    2178
