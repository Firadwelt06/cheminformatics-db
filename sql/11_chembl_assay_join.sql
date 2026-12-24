CREATE TABLE IF NOT EXISTS assay_join_plans (
    query_name text PRIMARY KEY,
    plan jsonb NOT NULL,
    execution_ms double precision NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);

-- Molecule-to-assay join:
-- SELECT m.chembl_id, m.pref_name, a.assay_id, x.chembl_id,
--        a.standard_type, a.standard_value, a.standard_units
-- FROM molecule_dictionary m
-- JOIN activities a ON a.molregno = m.molregno
-- JOIN assays x ON x.assay_id = a.assay_id
-- WHERE m.chembl_id = 'CHEMBL25'
-- LIMIT 100;

SELECT m.chembl_id,
       m.pref_name,
       a.assay_id,
       x.chembl_id AS assay_chembl_id,
       a.standard_type,
       a.standard_value,
       a.standard_units
FROM molecule_dictionary m
JOIN activities a ON a.molregno = m.molregno
JOIN assays x ON x.assay_id = a.assay_id
WHERE m.chembl_id = 'CHEMBL25'
LIMIT 100;
