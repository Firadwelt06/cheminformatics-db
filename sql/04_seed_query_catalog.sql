\set ON_ERROR_STOP on

INSERT INTO bench.query_catalog (query_id, description, smarts)
VALUES
    (
        'Q1',
        'Rare boron atom; one BBBP match.',
        '[B]'
    ),
    (
        'Q2',
        'Moderately rare sulfonamide.',
        'S(=O)(=O)N'
    ),
    (
        'Q3',
        'Common benzene ring.',
        'c1ccccc1'
    ),
    (
        'Q4',
        'Common carboxylic acid.',
        'C(=O)[OH]'
    ),
    (
        'Q5',
        'Carbon atom; matches essentially every molecule.',
        '[#6]'
    ),
    (
        'Q6',
        'Selenium atom; no BBBP molecules match.',
        '[Se]'
    ),
    (
        'Q7',
        'Selenium-carbon bond; tests whether carbon lowers Q6 signature collisions.',
        '[Se]C'
    ),
    (
        'Q8',
        'Carbon-selenium-carbon pattern; tests whether a second carbon lowers Q6 signature collisions.',
        'C[Se]C'
    )
ON CONFLICT (query_id) DO UPDATE
SET description = EXCLUDED.description,
    smarts = EXCLUDED.smarts;

INSERT INTO bench.query_catalog
    (query_id, description, smarts, query_kind, result_limit, query_mol_id)
VALUES
    ('S1', 'Small query molecule: nitrous oxide.', '[N-]=[N+]=O', 'similarity', 10, 1709),
    ('S2', 'Drug-like query: aspirin.', 'CC(=O)Oc1ccccc1C(=O)O', 'similarity', 10, 961),
    ('S3', 'Brominated steroid-like query.', 'C[C@]12C=C(Br)C(=O)C=C1[C@H](F)C[C@H]1[C@@H]3CCC(O)(C(=O)CO)[C@@]3(C)C[C@H](O)C12F', 'similarity', 10, 32),
    ('S4', 'Unusual-atom query: brominated indole-like structure.', 'CC(C)C[C@H]1C(=O)N2CCC[C@H]2[C@]2(O)O[C@](NC(=O)[C@@H]3C=C4c5cccc6[nH]c(Br)c(c56)C[C@H]4N(C)C3)(C(C)C)C(=O)N12', 'similarity', 10, 463),
    ('S5', 'Medium cyclic-peptide-like query.', 'CC(C)CC1NC(=O)C(CCCN)NC(=O)C(C(C)C)NC(=O)C2CCCN2C(=O)C(Cc2ccccc2)NC(=O)C(CC(C)C)NC(=O)C(CCCN)NC(=O)C(C(C)C)NC(=O)C2CCCN2C(=O)C(Cc2ccccc2)NC1=O', 'similarity', 10, 399),
    ('S6', 'Macrocyclic/complex-ring query.', 'CC[C@H]1OC(=O)[C@H](C)[C@@H](O[C@H]2C[C@@](C)(OC)[C@@H](O)[C@H](C)O2)[C@H](C)[C@@H](O[C@@H]2O[C@H](C)C[C@H](N(C)C)[C@H]2O)[C@](C)(O)C[C@@H](C)[C@@H]2N[C@@H](COCCOC)O[C@H]([C@H]2C)[C@]1(C)O', 'similarity', 10, 580),
    ('S7', 'Large glycosylated/vanyglycopeptide-like query.', 'CCCCCCCCCC(=O)N[C@H]1[C@H](Oc2c3cc4cc2Oc2ccc(cc2Cl)[C@@H](O[C@@H]2O[C@H](CO)[C@@H](O)[C@H](O)[C@H]2NC(C)=O)[C@@H]2NC(=O)[C@H](NC(=O)[C@@H]4NC(=O)[C@H]4NC(=O)[C@@H](Cc5ccc(c(Cl)c5)O3)NC(=O)[C@H](N)c3ccc(O)c(c3)Oc3cc(O)cc4c3)c3ccc(O)c(c3)-c3c(O[C@H]4O[C@H](CO)[C@@H](O)[C@H](O)[C@@H]4O)cc(O)cc3[C@H](C(=O)O)NC2=O)O[C@H](CO)[C@@H](O)[C@@H]1O', 'similarity', 10, 427),
    ('S8', 'Largest deliberately selected dataset molecule.', 'CCC(C)[C@H]1O[C@]2(CC[C@@H]1C)CC1C[C@@H](C/C=C(\C)[C@@H](O[C@H]3C[C@H](OC)[C@@H](OC4C[C@H](OC)[C@@H](O)[C@H](C)O4)[C@H](C)O3)[C@@H](C)/C=C/C=C3\CO[C@@H]4[C@H](O)C(C)=C[C@@H](C(=O)O1)[C@]34O)O2.CO[C@H]1CC(O[C@H]2[C@H](C)O[C@@H](O[C@@H]3/C(C)=C/C[C@@H]4CC(C[C@]5(CC[C@H](C)[C@@H](C(C)C)O5)O4)OC(=O)[C@@H]4C=C(C)[C@@H](O)[C@H]5OC/C(=C\C=C\[C@@H]3C)[C@]54O)C[C@@H]2OC)O[C@@H](C)[C@@H]1O', 'similarity', 10, 464)
ON CONFLICT (query_id) DO UPDATE
SET description = EXCLUDED.description,
    smarts = EXCLUDED.smarts,
    query_kind = EXCLUDED.query_kind,
    result_limit = EXCLUDED.result_limit,
    query_mol_id = EXCLUDED.query_mol_id;

INSERT INTO bench.query_catalog
    (query_id, description, smarts, query_kind, result_limit, query_mol_id)
VALUES
    ('S9', 'Out-of-sample small polar query: ethanolamine.', 'NCCO', 'similarity', 10, NULL),
    ('S10', 'Out-of-sample drug-like query: morphine.', 'CN1CCC23C4C1CC5=C2C(=CC=C5)O[C@H]3[C@@H](O)C=C4', 'similarity', 10, NULL)
ON CONFLICT (query_id) DO UPDATE
SET description = EXCLUDED.description,
    smarts = EXCLUDED.smarts,
    query_kind = EXCLUDED.query_kind,
    result_limit = EXCLUDED.result_limit,
    query_mol_id = EXCLUDED.query_mol_id;
