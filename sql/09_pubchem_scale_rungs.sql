\set ON_ERROR_STOP on
\timing on

CREATE SCHEMA pubchem_scale;

CREATE TABLE pubchem_scale.molecules_10_2m AS
SELECT source_id::bigint AS source_id,
       mol,
       morganbv_fp(mol) AS fingerprint
FROM pubchem_loader.molecules
WHERE source = 'pubchem_cid_smiles_10.2m';

CREATE INDEX molecules_10_2m_source_id_order
    ON pubchem_scale.molecules_10_2m (source_id);

CREATE TABLE pubchem_scale.molecules_1m AS
SELECT source_id, mol, fingerprint
FROM pubchem_scale.molecules_10_2m
ORDER BY source_id
LIMIT 1000000;

CREATE TABLE pubchem_scale.molecules_100k AS
SELECT source_id, mol, fingerprint
FROM pubchem_scale.molecules_10_2m
ORDER BY source_id
LIMIT 100000;

CREATE TABLE pubchem_scale.molecules_10k AS
SELECT source_id, mol, fingerprint
FROM pubchem_scale.molecules_10_2m
ORDER BY source_id
LIMIT 10000;

DO $$
DECLARE
    full_rows bigint;
    rung_rows bigint;
BEGIN
    SELECT count(*) INTO full_rows
    FROM pubchem_scale.molecules_10_2m;
    IF full_rows <> 10199166 THEN
        RAISE EXCEPTION 'Expected 10199166 full-rung molecules, found %', full_rows;
    END IF;

    SELECT count(*) INTO rung_rows
    FROM pubchem_scale.molecules_10k;
    IF rung_rows <> 10000 THEN
        RAISE EXCEPTION 'Expected 10000 rows in 10k rung, found %', rung_rows;
    END IF;

    SELECT count(*) INTO rung_rows
    FROM pubchem_scale.molecules_100k;
    IF rung_rows <> 100000 THEN
        RAISE EXCEPTION 'Expected 100000 rows in 100k rung, found %', rung_rows;
    END IF;

    SELECT count(*) INTO rung_rows
    FROM pubchem_scale.molecules_1m;
    IF rung_rows <> 1000000 THEN
        RAISE EXCEPTION 'Expected 1000000 rows in 1m rung, found %', rung_rows;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pubchem_scale.molecules_10k small
        WHERE NOT EXISTS (
            SELECT 1 FROM pubchem_scale.molecules_100k large
            WHERE large.source_id = small.source_id
        )
    ) OR EXISTS (
        SELECT 1 FROM pubchem_scale.molecules_100k small
        WHERE NOT EXISTS (
            SELECT 1 FROM pubchem_scale.molecules_1m large
            WHERE large.source_id = small.source_id
        )
    ) OR EXISTS (
        SELECT 1 FROM pubchem_scale.molecules_1m small
        WHERE NOT EXISTS (
            SELECT 1 FROM pubchem_scale.molecules_10_2m large
            WHERE large.source_id = small.source_id
        )
    ) THEN
        RAISE EXCEPTION 'PubChem scale rungs are not nested CID prefixes';
    END IF;
END
$$;

DROP INDEX pubchem_scale.molecules_10_2m_source_id_order;

ANALYZE pubchem_scale.molecules_10k;
ANALYZE pubchem_scale.molecules_100k;
ANALYZE pubchem_scale.molecules_1m;
ANALYZE pubchem_scale.molecules_10_2m;
