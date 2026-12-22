CREATE SCHEMA IF NOT EXISTS pubchem_loader;

CREATE TABLE IF NOT EXISTS pubchem_loader.load_batches (
    source      text,
    batch_no    int,
    row_count   int,
    status      text NOT NULL DEFAULT 'pending',
    finished_at timestamptz,
    PRIMARY KEY (source, batch_no)
);

CREATE TABLE IF NOT EXISTS pubchem_loader.molecules (
    mol_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source   text NOT NULL,
    source_id text NOT NULL,
    batch_no int NOT NULL,
    mol      mol NOT NULL,
    UNIQUE (source, source_id)
);

CREATE TABLE IF NOT EXISTS pubchem_loader.rejects (
    source    text,
    source_id text,
    batch_no  int,
    smiles    text,
    PRIMARY KEY (source, source_id)
);
