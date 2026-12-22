# Dataset registry

## ChEMBL 37 chemical representations

| Field | Value |
|---|---|
| Dataset | ChEMBL 37 chemical representations (`chemreps`) |
| Source | [ChEMBL Downloads](https://chembl.gitbook.io/chembl-interface-documentation/downloads) |
| Source file | [`chembl_37_chemreps.txt.gz`](https://ftp.ebi.ac.uk/pub/databases/chembl/ChEMBLdb/releases/chembl_37/chembl_37_chemreps.txt.gz) |
| Release | ChEMBL 37 (`chembl_37`), May 2026 |
| Release DOI | [10.6019/CHEMBL.database.37](https://doi.org/10.6019/CHEMBL.database.37) |
| License | Creative Commons Attribution-ShareAlike 3.0 Unported (CC BY-SA 3.0); see the [release license](https://ftp.ebi.ac.uk/pub/databases/chembl/ChEMBLdb/releases/chembl_37/LICENSE). |
| Required attribution | ChEMBL data is from http://www.ebi.ac.uk/chembl - the version of ChEMBL is chembl_37. |
| Citation | Mendez D, et al. ChEMBL: towards direct deposition of bioassay data. *Nucleic Acids Research*. 2019;47(D1):D930-D940. [doi:10.1093/nar/gky1075](https://doi.org/10.1093/nar/gky1075). |
| Release date | May 2026 |
| Recorded | 2026-12-21 |
| Local file | `data/chembl_37_chemreps.txt` (decompressed tab-separated text; header included) |
| Data rows | 2,897,819 (excluding the header; counted locally on 2026-12-21) |
| Local plaintext SHA-256 | `c1d2679053887c08fa111c3d5fe591f44b783ede89474ac1b1491388ab9e56cb` |
| Upstream archive SHA-256 | `ea6181ce8dc7af41974e35b92e1febb0c9dcbe2c62f7ccc4a5d983ac19f696e7` (from `data/checksums.txt`) |
| Archive checksum status | **Verified 2026-12-21.** The local `.txt.gz` SHA-256 matches `data/checksums.txt`; its decompressed content matches the local `.txt` byte-for-byte. |

The checksum manifest is published alongside the [ChEMBL 37 release files](https://ftp.ebi.ac.uk/pub/databases/chembl/ChEMBLdb/releases/chembl_37/checksums.txt). The compressed archive matched its published SHA-256, and its extracted bytes were verified against the local TSV. The local file's modification time is not treated as proof of its acquisition date.

## PubChem CID-SMILES prefix for scale benchmarks

| Field | Value |
|---|---|
| Dataset | PubChem CID-SMILES stream prefix |
| Source | [PubChem Compound Extras](https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/CID-SMILES.gz) |
| Local file | [`data/pubchem_10.2M.smi.gz`](data/pubchem_10.2M.smi.gz) |
| Format | Tab-separated CID and SMILES records |
| Recorded and verified | 2026-12-22 |
| Decompressed records | 10,200,000 (verified by fully reading the gzip stream) |
| SHA-256 of streamed gzip output | `5a61556425a4b530f1e6c4813605cb9fe00d5f3ff799b3ab93f289c47038081b` |
| Scale-rung sampling | Derive the 10k, 100k, 1M, and 10M rungs as the first N records from this same file; the 10M rung uses its first 10,000,000 records. |
| Sampling bias | This is a prefix of the upstream stream, not a random sample. It inherits the source ordering and should not be treated as representative of all PubChem compounds. |
| Acquisition date | 2026-12-22 |
| Local repository status | Not committed; `data/pubchem_10.2M.smi.gz` is ignored by Git. |

The exact Docker command used to stream the prefix was:

```powershell
docker run --rm -v E:/pubchem:/d alpine sh -c "wget -qO- https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/CID-SMILES.gz | gunzip | head -n 10200000 | gzip > /d/pubchem_10.2M.smi.gz"
```

Its output was saved under `E:\pubchem` and then placed at the repository path
listed above; the data file itself is not committed.

The gzip stream was read through its end during verification, including its
integrity trailer. It contains the **first 10,200,000 lines by CID, not a
random sample**; a full local scan verified 10,200,000 records in strictly
increasing CID order (first CID 1, last CID 11,802,247). Its compressed-file
SHA-256 is
`5a61556425a4b530f1e6c4813605cb9fe00d5f3ff799b3ab93f289c47038081b`.
The 200,000 records beyond the 10M rung are present in the local file but are
not part of that rung. Using prefixes of this one PubChem source keeps the data
source constant across the scale curve.
