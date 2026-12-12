# FHIR Creator 4.0.0

Standalone Python 3.10+ synthetic FHIR R4 (4.0.1) fixture generator. Standard library only. GPLv3.

**Synthetic data only. Not for clinical use.** No server connections are made. Medication templates are inherited from the original project and have not been independently terminology-validated.

```bash
python3 main.py --help
python3 main.py --self-test
python3 main.py --doctor
python3 main.py --count 100 --output bundle.json
python3 main.py --count 100 --seed 42 --timestamp 2026-01-01T00:00:00Z --extended --bundle-type transaction --stdout > extended.json
python3 main.py --validate extended.json
python3 main.py --inspect extended.json
```

Default generation creates five resources per prescription. Extended generation adds one shared Organization and one Encounter per prescription. A fixed seed and timestamp reproduce the full dataset. Existing output files are protected unless `--overwrite` is supplied. `--compact` emits compact JSON. Transaction bundles contain POST instructions but are never transmitted.

Validation checks the supported fixture model, selected values, UUID uniqueness and reference targets. It is not a full HL7 validator. Use an external R4 validator and terminology service for conformance checks. Atomic publication requires a filesystem supporting hard links when overwrite is disabled.
