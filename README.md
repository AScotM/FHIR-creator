# FHIR Creator 5.0.0

A standalone, terminal-oriented Python 3.10+ generator of synthetic FHIR R4 (4.0.1) fixtures for software testing. No third-party dependencies, network requests, real patient data, or server credentials. GPLv3.

**Synthetic data only. Not for clinical use.** Medication templates and their terminology codes are inherited from the earlier project and have not been independently terminology-validated. The internal validator checks this project's fixture model, not full HL7 FHIR conformance or clinical appropriateness.

## Quick start

```bash
python3 main.py --help
python3 main.py --doctor
python3 main.py --self-test
python3 main.py --count 100 --output bundle.json
python3 main.py --count 100 --seed 42 --timestamp 2026-01-01T00:00:00Z --extended --bundle-type transaction --stdout > extended.json
python3 main.py --validate extended.json
python3 main.py --inspect extended.json
```

The default bundle contains five resources per prescription: Patient, Practitioner, Medication, Observation, and MedicationRequest. Extended mode adds one shared Organization and one Encounter per prescription. Collection bundles contain resources; transaction bundles also contain POST instructions, which the generator never transmits. Both bundle modes use local UUID references.

## Options

| Option | Purpose |
| --- | --- |
| `--count N` | Generate 1–10,000 prescriptions (default 1). |
| `--seed N` | Control the random streams. |
| `--timestamp ISO` | Set a complete timezone-aware timestamp. |
| `--extended` | Include Organization and Encounter. |
| `--bundle-type collection\|transaction` | Select bundle mode. |
| `--output PATH` | Set output file (default prescription_fhir.json). |
| `--stdout` | Write JSON only to standard output. |
| `--compact` | Emit compact JSON. |
| `--overwrite` | Explicitly replace an existing output file. |
| `--quiet` | Suppress generation summary. |
| `--no-color` | Disable terminal colors. |
| `--validate PATH` / `--inspect PATH` | Validate and summarize a synthetic fixture bundle. |
| `--self-test` | Run included regression suite. |
| `--doctor` | Print runtime information. |
| `--version` | Print version. |

A fixed seed and timestamp reproduce output within this version. Version 5 changes the birth-date generation algorithm so that dates never follow the bundle timestamp; output is not byte-compatible with version 4. Timestamps are normalized to UTC and supplied fractional-second precision is retained up to microseconds.

## Internal validation

The validator checks:

- Supported resources, required fixture fields, canonical UUIDs, unique entry URLs, and synthetic-data labels on the bundle and its resources.
- Reference existence and target types; encounter subjects, participants, requesters and organization relationships.
- Selected coding structure, names and identifiers, dates and periods, administrative gender, quantity and unit fields, and dosage instruction structure.
- Transaction entry requests and collection restrictions.
- Strict JSON decoding: duplicate keys, NaN, infinity and floating-point overflow are rejected.
- Fixture numeric bounds and defensive nesting limits.

This validator is deliberately stricter than a general FHIR validator in some ways, e.g. it requires complete fixture dates, local UUID links, the project's synthetic markers and supported resource shapes. It is not designed to accept every valid FHIR R4 resource. The local positive numeric sanity limit (1,000,000,000) is an engineering constraint, not a medical threshold. Terminology code meanings, profiles, invariants, and every possible FHIR element are not verified; use an external FHIR R4 validator and terminology service for conformance checks.

The `--validate` and `--inspect` modes currently perform the same validation and summary. Invalid inputs return a nonzero exit status. Generation and inspection work in memory.

Files are published atomically. Without `--overwrite`, publication uses a hard link, requiring a filesystem that supports hard links. With `--overwrite`, an atomic replacement is used. A failed write does not leave a partially generated destination. Temporary files are cleaned up.

## Source and tests

- `main.py`: generation, validation, reporting, output and CLI.
- `test_main.py`: regression and CLI integration tests.
- `LICENSE`: GNU General Public License, version 3.

```bash
python3 -m unittest -v
```

Keep `test_main.py` next to `main.py` when using `--self-test`. Runtime generation does not require the test file. The legacy `generate_bundle`, `validate_bundle`, and `save_bundle` functions delegate to the unified implementation.

## License

GPL-3.0-only. See LICENSE.
