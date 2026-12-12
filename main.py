#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic FHIR R4 fixtures for software testing, never clinical use."""

import argparse
import os
import tempfile
import unittest
from contextvars import ContextVar
from dataclasses import dataclass
import json
import random
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path


VERSION = "4.0.0"
SYNTHETIC_LABEL = "SYNTHETIC DATA - NOT FOR CLINICAL USE"
FHIR_VERSION = "4.0.1"

RXNORM = "http://www.nlm.nih.gov/research/umls/rxnorm"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
SNOMED = "http://snomed.info/sct"

SYNTHETIC_MEDICATIONS = [
    {
        "code": "29046",
        "name": "Lisinopril 10 MG Oral Tablet",
        "form_code": "385055001",
        "form": "Tablet",
        "strength": "10 mg",
        "quantity": 30,
        "dosage": "Take one tablet by mouth once daily",
        "frequency": 1,
        "duration": 30,
    },
    {
        "code": "860975",
        "name": "Metformin hydrochloride 500 MG Oral Tablet",
        "form_code": "385055001",
        "form": "Tablet",
        "strength": "500 mg",
        "quantity": 60,
        "dosage": "Take one tablet by mouth twice daily",
        "frequency": 2,
        "duration": 30,
    },
]

FIRST_NAMES = [
    "Alex",
    "Jordan",
    "Morgan",
    "Taylor",
    "Casey",
    "Robin",
]

LAST_NAMES = [
    "Example",
    "Sample",
    "Demo",
    "Test",
    "Synthetic",
]

GENDERS = ["male", "female", "other"]


def utc_now():
    context = CURRENT_CONTEXT.get()
    if context is not None:
        return context.timestamp
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def resource_id():
    context = CURRENT_CONTEXT.get()
    if context is not None:
        return str(uuid.UUID(int=context.identifiers.getrandbits(128), version=4))
    return str(uuid.uuid4())


def resource(resource_type, **fields):
    return {
        "resourceType": resource_type,
        "id": resource_id(),
        "meta": synthetic_meta(),
        **fields,
    }


def reference(item):
    return {
        "reference": f"urn:uuid:{item['id']}",
    }


def coding(system, code, display=None):
    value = {
        "system": system,
        "code": code,
    }

    if display is not None:
        value["display"] = display

    return {"coding": [value]}


def generate_patient(index, rng):
    first = rng.choice(FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    birth_year = rng.randint(1950, 2000)
    birth_month = rng.randint(1, 12)
    birth_day = rng.randint(1, 28)

    return resource(
        "Patient",
        identifier=[
            {
                "system": "https://example.org/synthetic/patients",
                "value": f"PAT-{index:06d}",
            }
        ],
        name=[
            {
                "use": "official",
                "family": last,
                "given": [first],
            }
        ],
        gender=rng.choice(GENDERS),
        birthDate=date(
            birth_year,
            birth_month,
            birth_day,
        ).isoformat(),
    )


def generate_practitioner(index):
    return resource(
        "Practitioner",
        identifier=[
            {
                "system": "https://example.org/synthetic/practitioners",
                "value": f"DOC-{index:06d}",
            }
        ],
        name=[
            {
                "use": "official",
                "family": "Example",
                "given": ["Jane"],
                "prefix": ["Dr"],
            }
        ],
    )


def generate_medication(template):
    return resource(
        "Medication",
        code=coding(
            RXNORM,
            template["code"],
            template["name"],
        ),
        form=coding(
            SNOMED,
            template["form_code"],
            template["form"],
        ),
    )


def generate_observation(patient, rng):
    weight = round(rng.uniform(55, 105), 1)

    return resource(
        "Observation",
        status="final",
        category=[
            coding(
                "http://terminology.hl7.org/CodeSystem/observation-category",
                "vital-signs",
                "Vital Signs",
            )
        ],
        code=coding(
            LOINC,
            "29463-7",
            "Body weight",
        ),
        subject=reference(patient),
        effectiveDateTime=utc_now(),
        valueQuantity={
            "value": weight,
            "unit": "kg",
            "system": UCUM,
            "code": "kg",
        },
    )


def generate_medication_request(
    patient,
    practitioner,
    medication,
    template,
):
    return resource(
        "MedicationRequest",
        status="active",
        intent="order",
        medicationReference=reference(medication),
        subject=reference(patient),
        requester=reference(practitioner),
        authoredOn=utc_now(),
        dosageInstruction=[
            {
                "text": template["dosage"],
                "timing": {
                    "repeat": {
                        "frequency": template["frequency"],
                        "period": 1,
                        "periodUnit": "d",
                    }
                },
                "route": {
                    "text": "Oral",
                },
            }
        ],
        dispenseRequest={
            "quantity": {
                "value": template["quantity"],
                "unit": "tablet",
                "system": UCUM,
                "code": "{tbl}",
            },
            "expectedSupplyDuration": {
                "value": template["duration"],
                "unit": "days",
                "system": UCUM,
                "code": "d",
            },
            "numberOfRepeatsAllowed": 0,
        },
        substitution={
            "allowedBoolean": True,
        },
    )


def generate_prescription(index, rng):
    patient = generate_patient(index, rng)
    practitioner = generate_practitioner(index)

    selected = rng.choice(SYNTHETIC_MEDICATIONS)

    medication = generate_medication(selected)

    observation = generate_observation(patient, rng)

    request = generate_medication_request(
        patient,
        practitioner,
        medication,
        selected,
    )

    return [
        patient,
        practitioner,
        medication,
        observation,
        request,
    ]


def build_bundle(resources):
    return {
        "resourceType": "Bundle",
        "id": resource_id(),
        "type": "collection",
        "meta": synthetic_meta(),
        "timestamp": utc_now(),
        "entry": [
            {
                "fullUrl": f"urn:uuid:{item['id']}",
                "resource": item,
            }
            for item in resources
        ],
    }


def validate_bundle(bundle):
    if bundle.get("resourceType") != "Bundle":
        raise ValueError("Invalid Bundle resource type")

    if bundle.get("type") != "collection":
        raise ValueError("Invalid Bundle type")

    entries = bundle.get("entry")

    if not isinstance(entries, list) or not entries:
        raise ValueError("Bundle has no entries")

    urls = set()

    for entry in entries:
        item = entry.get("resource")

        if not isinstance(item, dict):
            raise ValueError("Invalid Bundle entry")

        if not item.get("resourceType") or not item.get("id"):
            raise ValueError("Resource type or ID missing")

        expected = f"urn:uuid:{item['id']}"
        actual = entry.get("fullUrl")

        if actual != expected:
            raise ValueError("Resource fullUrl mismatch")

        if actual in urls:
            raise ValueError("Duplicate resource fullUrl")

        urls.add(actual)

    required_references = {
        "Observation": ["subject"],
        "MedicationRequest": [
            "subject",
            "requester",
            "medicationReference",
        ],
    }

    for entry in entries:
        item = entry["resource"]
        kind = item["resourceType"]

        for field in required_references.get(kind, []):
            target = item.get(field, {}).get("reference")

            if target not in urls:
                raise ValueError(
                    f"Unresolved reference in {kind}.{field}"
                )

    return True


def count_resources(bundle):
    counts = {}

    for entry in bundle["entry"]:
        kind = entry["resource"]["resourceType"]
        counts[kind] = counts.get(kind, 0) + 1

    return counts


def generate_bundle(count, seed):
    rng = random.Random(seed)

    resources = []

    for index in range(1, count + 1):
        resources.extend(
            generate_prescription(index, rng)
        )

    bundle = build_bundle(resources)
    validate_bundle(bundle)

    return bundle


def save_bundle(bundle, path, overwrite):
    path = Path(path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    mode = "w" if overwrite else "x"

    with path.open(mode, encoding="utf-8") as handle:
        json.dump(
            bundle,
            handle,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        handle.write("\n")


def print_summary(bundle, count, destination):
    counts = count_resources(bundle)

    print()
    print("FHIR Creator 4.0")
    print("=" * 52)
    print(f"FHIR version       : R4 ({FHIR_VERSION})")
    print(f"Bundle type        : {bundle['type']}")
    print(f"Prescriptions      : {count}")
    print(f"Total resources    : {len(bundle['entry'])}")
    print(f"Generated UTC      : {bundle['timestamp']}")
    print(f"Output             : {destination}")
    print()

    print("Resource Summary")
    print("-" * 52)

    width = max(len(name) for name in counts)

    for name, total in sorted(counts.items()):
        print(f"{name:<{width}} : {total}")

    print()
    print("Internal reference validation: passed")
    print("Full FHIR conformance validation: not performed")
    print()


# ---------------------------------------------------------------------------
# Generation context and synthetic provenance
# ---------------------------------------------------------------------------

@dataclass
class GenerationContext:
    """Keep the identity stream independent from demographic randomness."""

    identifiers: random.Random
    timestamp: str


CURRENT_CONTEXT = ContextVar("generation_context", default=None)


def synthetic_meta():
    """Use a local security label, not a claimed standard terminology code."""
    return {
        "security": [
            {
                "system": "https://example.org/fhir/security-labels",
                "code": "synthetic",
                "display": SYNTHETIC_LABEL,
            }
        ]
    }


def normalize_timestamp(value):
    """Require an explicit timezone and normalize to UTC."""
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")

    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def generate_organization():
    return resource(
        "Organization",
        active=True,
        name="Synthetic Example Clinic",
    )


def generate_encounter(patient, practitioner, organization):
    return resource(
        "Encounter",
        status="finished",
        **{
            "class": {
                "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                "code": "AMB",
                "display": "ambulatory",
            }
        },
        subject=reference(patient),
        participant=[
            {"individual": reference(practitioner)}
        ],
        serviceProvider=reference(organization),
        period={"start": utc_now(), "end": utc_now()},
    )


def generate_dataset(count, seed=None, timestamp=None, bundle_type="collection", extended=False):
    """Generate an isolated dataset without using global random state.

    A seed plus a fixed timestamp reproduces the complete JSON object.
    The default resource model preserves the original five resource types.
    """
    if not 1 <= count <= 10000:
        raise ValueError("Count must be between 1 and 10000")

    if bundle_type not in ("collection", "transaction"):
        raise ValueError("Unsupported bundle type")

    rng = random.Random(seed)
    context = GenerationContext(
        identifiers=random.Random(rng.getrandbits(128)),
        timestamp=normalize_timestamp(timestamp),
    )
    token = CURRENT_CONTEXT.set(context)

    try:
        resources = []
        organization = None

        if extended:
            organization = generate_organization()
            resources.append(organization)

        for index in range(1, count + 1):
            group = generate_prescription(index, rng)
            patient, practitioner, medication, observation, request = group

            if organization is not None:
                encounter = generate_encounter(patient, practitioner, organization)
                patient["managingOrganization"] = reference(organization)
                observation["encounter"] = reference(encounter)
                request["encounter"] = reference(encounter)
                group.append(encounter)

            resources.extend(group)

        bundle = build_bundle(resources)
        bundle["type"] = bundle_type

        if bundle_type == "transaction":
            for entry in bundle["entry"]:
                entry["request"] = {
                    "method": "POST",
                    "url": entry["resource"]["resourceType"],
                }

        validate_dataset(bundle)
        return bundle
    finally:
        CURRENT_CONTEXT.reset(token)


# ---------------------------------------------------------------------------
# Structural and reference validation (not a complete HL7 validator)
# ---------------------------------------------------------------------------

REQUIRED_FIELDS = {
    "Patient": ("name", "birthDate"),
    "Practitioner": ("name",),
    "Medication": ("code",),
    "Observation": ("status", "code", "subject"),
    "MedicationRequest": ("status", "intent", "subject", "requester", "medicationReference"),
    "Organization": ("name",),
    "Encounter": ("status", "class", "subject"),
}

REFERENCE_TYPES = {
    "Patient": {"managingOrganization": "Organization"},
    "Observation": {"subject": "Patient", "encounter": "Encounter"},
    "MedicationRequest": {
        "subject": "Patient",
        "requester": "Practitioner",
        "medicationReference": "Medication",
        "encounter": "Encounter",
    },
    "Encounter": {"subject": "Patient", "serviceProvider": "Organization"},
}


def validate_reference(value, expected_type, index, location):
    if not isinstance(value, dict):
        raise ValueError(f"Invalid reference object: {location}")

    target = value.get("reference")

    if not isinstance(target, str) or target not in index:
        raise ValueError(f"Unresolved reference: {location}")

    if index[target]["resourceType"] != expected_type:
        raise ValueError(f"Incorrect reference target type: {location}")


def iter_references(value):
    """Walk nested dictionaries and lists to find local UUID references."""
    if isinstance(value, dict):
        target = value.get("reference")

        if isinstance(target, str):
            yield target

        for child in value.values():
            yield from iter_references(child)

    elif isinstance(value, list):
        for child in value:
            yield from iter_references(child)


def validate_resource_values(item):
    """Check selected value constraints of the generator's resource model.

    These checks intentionally do not claim to implement the entire R4
    specification or terminology binding rules.
    """
    kind = item["resourceType"]

    if kind == "Patient":
        birth_date = item["birthDate"]

        if not isinstance(birth_date, str):
            raise ValueError("Patient birthDate must be a string")

        date.fromisoformat(birth_date)

    if kind in ("Patient", "Practitioner"):
        names = item["name"]

        if not isinstance(names, list) or not names:
            raise ValueError(f"Invalid {kind} name list")

        for name in names:
            if not isinstance(name, dict):
                raise ValueError(f"Invalid {kind} name object")

    if kind == "Observation":
        if item["status"] != "final":
            raise ValueError("Unsupported Observation status")

        quantity = item.get("valueQuantity")

        if not isinstance(quantity, dict):
            raise ValueError("Observation requires valueQuantity")

        validate_positive_number(quantity.get("value"), "Observation value")

        if quantity.get("system") != UCUM:
            raise ValueError("Observation quantity must use UCUM")

    if kind == "MedicationRequest":
        if item["status"] != "active" or item["intent"] != "order":
            raise ValueError("Unsupported MedicationRequest status or intent")

        instructions = item.get("dosageInstruction")

        if not isinstance(instructions, list) or not instructions:
            raise ValueError("Missing dosage instructions")

        for instruction in instructions:
            if not isinstance(instruction, dict):
                raise ValueError("Invalid dosage instruction")

            if not isinstance(instruction.get("text"), str):
                raise ValueError("Missing dosage text")

    if kind == "Encounter":
        if item["status"] != "finished":
            raise ValueError("Unsupported Encounter status")

        if not isinstance(item["class"], dict):
            raise ValueError("Invalid Encounter class")


def validate_positive_number(value, location):
    """Reject booleans, non-numeric values and non-finite quantities."""
    import math

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid numeric value: {location}")

    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"Expected a positive finite value: {location}")


def validate_dataset(bundle):
    """Validate the supported synthetic dataset contract, not arbitrary FHIR."""
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise ValueError("Expected a Bundle object")

    bundle_type = bundle.get("type")

    if bundle_type not in ("collection", "transaction"):
        raise ValueError("Unsupported Bundle type")

    entries = bundle.get("entry")

    if not isinstance(entries, list) or not entries:
        raise ValueError("Bundle must contain entries")

    index = {}

    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid entry object")

        item = entry.get("resource")

        if not isinstance(item, dict):
            raise ValueError("Missing entry resource")

        kind = item.get("resourceType")
        identifier = item.get("id")

        if not isinstance(kind, str) or kind not in REQUIRED_FIELDS or not isinstance(identifier, str):
            raise ValueError("Unsupported resource or missing ID")

        try:
            uuid.UUID(identifier)
        except ValueError as exc:
            raise ValueError("Resource ID must be a UUID") from exc

        url = entry.get("fullUrl")

        if url != f"urn:uuid:{identifier}" or url in index:
            raise ValueError("Duplicate or mismatched fullUrl")

        for field in REQUIRED_FIELDS[kind]:
            if field not in item or item[field] is None:
                raise ValueError(f"Missing {kind}.{field}")

        if bundle_type == "transaction":
            expected = {"method": "POST", "url": kind}

            if entry.get("request") != expected:
                raise ValueError("Invalid transaction request")

        elif "request" in entry:
            raise ValueError("Collection must not contain transaction requests")

        index[url] = item

    for item in index.values():
        kind = item["resourceType"]

        for field, expected_type in REFERENCE_TYPES.get(kind, {}).items():
            if field in item:
                validate_reference(item[field], expected_type, index, f"{kind}.{field}")

        validate_resource_values(item)

        for target in iter_references(item):
            if target not in index:
                raise ValueError(f"Unresolved internal reference in {kind}")

        if kind == "Encounter":
            participants = item.get("participant", [])
            if not isinstance(participants, list):
                raise ValueError("Invalid Encounter participants")
            for participant in participants:
                if not isinstance(participant, dict):
                    raise ValueError("Invalid Encounter participant")
                validate_reference(participant.get("individual"), "Practitioner", index, "Encounter.participant")

    return True


# ---------------------------------------------------------------------------
# Output and reporting
# ---------------------------------------------------------------------------


def serialize_bundle(bundle, compact=False):
    return json.dumps(
        bundle,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
        ensure_ascii=False,
        allow_nan=False,
    ) + "\n"


def write_atomic(path, content, overwrite=False):
    """Publish a complete file; never silently replace an existing file."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

        if overwrite:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def render_report(bundle, destination, no_color=False):
    counts = count_resources(bundle)
    color = sys.stdout.isatty() and not no_color and "NO_COLOR" not in os.environ
    cyan = "\033[36m" if color else ""
    reset = "\033[0m" if color else ""
    print(f"{cyan}FHIR CREATOR / {VERSION}{reset}")
    print(SYNTHETIC_LABEL)
    print("=" * 68)
    print(f"FHIR R4 ({FHIR_VERSION}) | {bundle['type']}")
    print(f"Timestamp : {bundle.get('timestamp', 'unknown')}")
    print(f"Resources : {len(bundle['entry']):,}")
    print(f"Output    : {destination}")
    print("-" * 68)
    maximum = max(counts.values(), default=1)

    for kind, count in sorted(counts.items()):
        width = round(24 * count / maximum)
        bar = "#" * width + "." * (24 - width)
        print(f"{kind:20} [{cyan}{bar}{reset}] {count:8,}")

    print("-" * 68)
    print("Internal structural/reference checks: PASS")
    print("Full HL7 conformance and terminology validation: NOT PERFORMED")


# ---------------------------------------------------------------------------
# Regression tests and command-line interface
# ---------------------------------------------------------------------------


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.timestamp = "2026-01-01T00:00:00Z"
        self.bundle = generate_dataset(2, 42, self.timestamp)

    def test_default_count(self):
        self.assertEqual(len(self.bundle["entry"]), 10)

    def test_reproducibility(self):
        self.assertEqual(self.bundle, generate_dataset(2, 42, self.timestamp))

    def test_different_seed(self):
        self.assertNotEqual(self.bundle, generate_dataset(2, 43, self.timestamp))

    def test_extended(self):
        bundle = generate_dataset(2, 42, self.timestamp, extended=True)
        self.assertEqual(len(bundle["entry"]), 13)
        self.assertTrue(validate_dataset(bundle))

    def test_transaction(self):
        bundle = generate_dataset(2, 42, self.timestamp, "transaction")
        self.assertTrue(validate_dataset(bundle))
        self.assertEqual(bundle["entry"][0]["request"]["method"], "POST")

    def test_duplicate(self):
        self.bundle["entry"].append(self.bundle["entry"][0])
        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_wrong_target(self):
        request = self.bundle["entry"][4]["resource"]
        request["subject"] = reference(self.bundle["entry"][1]["resource"])
        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_missing_target(self):
        self.bundle["entry"].pop(0)
        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_bad_count(self):
        with self.assertRaises(ValueError):
            generate_dataset(0)

    def test_naive_timestamp(self):
        with self.assertRaises(ValueError):
            normalize_timestamp("2026-01-01T00:00:00")

    def test_serialization(self):
        self.assertEqual(json.loads(serialize_bundle(self.bundle, True)), self.bundle)

    def test_invalid_quantity(self):
        observation = self.bundle["entry"][3]["resource"]
        observation["valueQuantity"]["value"] = -1

        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_invalid_birth_date(self):
        patient = self.bundle["entry"][0]["resource"]
        patient["birthDate"] = "2026-02-31"

        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_security_labels(self):
        for entry in self.bundle["entry"]:
            labels = entry["resource"]["meta"]["security"]
            self.assertEqual(labels[0]["code"], "synthetic")

    def test_transaction_missing_request(self):
        bundle = generate_dataset(1, 42, self.timestamp, "transaction")
        del bundle["entry"][0]["request"]

        with self.assertRaises(ValueError):
            validate_dataset(bundle)

    def test_empty_bundle(self):
        self.bundle["entry"] = []

        with self.assertRaises(ValueError):
            validate_dataset(self.bundle)

    def test_timezone_normalization(self):
        result = normalize_timestamp("2026-01-01T02:00:00+02:00")
        self.assertEqual(result, "2026-01-01T00:00:00+00:00")

    def test_atomic_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            write_atomic(path, "first")
            with self.assertRaises(FileExistsError):
                write_atomic(path, "second")
            self.assertEqual(path.read_text(), "first")
            write_atomic(path, "second", True)
            self.assertEqual(path.read_text(), "second")


def parse_args():
    parser = argparse.ArgumentParser(description="Synthetic FHIR R4 dataset generator")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--timestamp", help="Fixed ISO 8601 timestamp with timezone")
    parser.add_argument("--output", default="prescription_fhir.json")
    parser.add_argument("--bundle-type", choices=("collection", "transaction"), default="collection")
    parser.add_argument("--extended", action="store_true", help="Add Organization and Encounter resources")
    parser.add_argument("--stdout", action="store_true")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--no-color", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--validate", type=Path)
    modes.add_argument("--inspect", type=Path)
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--doctor", action="store_true")
    parser.add_argument("--version", action="version", version=VERSION)
    return parser.parse_args()


def main():
    args = parse_args()

    try:
        if args.self_test:
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(RegressionTests)
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if result.wasSuccessful() else 1

        if args.doctor:
            print(f"Python: {sys.version.split()[0]}")
            print(f"FHIR target: R4 ({FHIR_VERSION})")
            print("Dependencies: Python standard library")
            return 0 if sys.version_info >= (3, 10) else 1

        if args.validate or args.inspect:
            path = args.validate or args.inspect
            with path.open(encoding="utf-8") as handle:
                bundle = json.load(handle)
            validate_dataset(bundle)
            render_report(bundle, path, args.no_color)
            return 0

        bundle = generate_dataset(args.count, args.seed, args.timestamp, args.bundle_type, args.extended)
        content = serialize_bundle(bundle, args.compact)

        if args.stdout:
            sys.stdout.write(content)
        else:
            write_atomic(args.output, content, args.overwrite)
            if not args.quiet:
                render_report(bundle, args.output, args.no_color)

        return 0
    except (ValueError, OSError, TypeError, KeyError, RecursionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
