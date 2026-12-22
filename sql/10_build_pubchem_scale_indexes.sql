\set ON_ERROR_STOP on
\timing on

CREATE INDEX :"mol_index"
    ON pubchem_scale.:"table_name" USING gist (mol);

CREATE INDEX :"fingerprint_index"
    ON pubchem_scale.:"table_name" USING gist (fingerprint gist_bfp_ops);

ANALYZE pubchem_scale.:"table_name";
