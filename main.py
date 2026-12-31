#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic FHIR R4 fixtures for software testing, never clinical use."""

import argparse
import os
import tempfile
from contextvars import ContextVar
from dataclasses import dataclass
import json
import math
import re
import random
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path


VERSION = "5.0.0"
SYNTHETIC_LABEL = "SYNTHETIC DATA - NOT FOR CLINICAL USE"
FHIR_VERSION = "4.0.1"
SECURITY_SYSTEM = "https://example.org/fhir/security-labels"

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
    # Keep birth dates on or before the bundle's reference date.
    latest = min(date(2000, 12, 31), parse_timestamp(utc_now()).date())
    earliest = min(date(1950, 1, 1), latest)
    birth_date = date.fromordinal(rng.randint(earliest.toordinal(), latest.toordinal()))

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
        birthDate=birth_date.isoformat(),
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


# Generation context and dataset construction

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
                "system": SECURITY_SYSTEM,
                "code": "synthetic",
                "display": SYNTHETIC_LABEL,
            }
        ]
    }


# Deliberately support only complete, timezone-aware fixture timestamps.
TIMESTAMP_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})"
)
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_timestamp(value):
    if not isinstance(value, str) or not TIMESTAMP_PATTERN.fullmatch(value):
        raise ValueError("Expected complete ISO 8601 timestamp with timezone")
    if value[-1] != "Z":
        hours, minutes = map(int, value[-5:].split(":"))
        if hours > 14 or minutes > 59 or (hours == 14 and minutes != 0):
            raise ValueError("Invalid timezone offset")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Invalid timestamp") from exc


def normalize_timestamp(value):
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Keep fractional seconds if supplied rather than silently discarding them.
    return parse_timestamp(value).isoformat(timespec="auto")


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
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 10000:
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
# Validation of this generator's synthetic fixture contract.
# This is intentionally not a comprehensive FHIR validator.
# ---------------------------------------------------------------------------

MAX_QUANTITY = 1_000_000_000  # Local fixture sanity bound, not a medical limit.

REQUIRED_FIELDS = {
    "Patient": ("identifier", "name", "gender", "birthDate"),
    "Practitioner": ("identifier", "name"),
    "Medication": ("code", "form"),
    "Observation": ("status", "category", "code", "subject", "effectiveDateTime", "valueQuantity"),
    "MedicationRequest": (
        "status", "intent", "subject", "requester", "medicationReference", "authoredOn",
        "dosageInstruction", "dispenseRequest", "substitution",
    ),
    "Organization": ("active", "name"),
    "Encounter": ("status", "class", "subject", "participant", "serviceProvider", "period"),
}

REFERENCE_TYPES = {
    "Patient": {"managingOrganization": "Organization"},
    "Observation": {"subject": "Patient", "encounter": "Encounter"},
    "MedicationRequest": {
        "subject": "Patient", "requester": "Practitioner",
        "medicationReference": "Medication", "encounter": "Encounter",
    },
    "Encounter": {"subject": "Patient", "serviceProvider": "Organization"},
}


def require(condition, location, message):
    if not condition:
        raise ValueError(f"{location}: {message}")


def object_value(value, location):
    require(isinstance(value, dict), location, "expected an object")
    return value


def array_value(value, location):
    require(isinstance(value, list) and bool(value), location, "expected a non-empty array")
    return value


def text_value(value, location):
    require(isinstance(value, str) and bool(value.strip()), location, "expected non-empty text")
    return value


def integer_value(value, location, minimum=0):
    require(
        isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= MAX_QUANTITY,
        location, f"expected integer between {minimum} and {MAX_QUANTITY}",
    )
    return value


def positive_number(value, location):
    # Check types and bounds before converting integers to floats.
    require(
        type(value) in (int, float) and 0 < value <= MAX_QUANTITY,
        location, "expected a positive, finite fixture quantity within supported bounds",
    )
    return value


def canonical_uuid(value, location):
    require(isinstance(value, str), location, "expected a UUID string")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise ValueError(f"{location}: invalid UUID") from exc
    require(str(parsed) == value, location, "expected canonical lowercase, hyphenated UUID")
    return value


def validate_security(item, location):
    meta = object_value(item.get("meta"), f"{location}.meta")
    security = array_value(meta.get("security"), f"{location}.meta.security")
    found = False
    for label in security:
        validate_coding(label, f"{location}.meta.security[]")
        if (
            label.get("system") == SECURITY_SYSTEM
            and label.get("code") == "synthetic"
            and label.get("display") == SYNTHETIC_LABEL
        ):
            found = True
    require(found, location, "synthetic-data security label missing")


def validate_coding(value, location):
    item = object_value(value, location)
    text_value(item.get("system"), f"{location}.system")
    text_value(item.get("code"), f"{location}.code")
    if "display" in item:
        text_value(item["display"], f"{location}.display")
    return item


def validate_concept(value, location, expected_system=None, expected_code=None):
    item = object_value(value, location)
    codings = array_value(item.get("coding"), f"{location}.coding")
    for coding_item in codings:
        validate_coding(coding_item, f"{location}.coding[]")
    if expected_system is not None:
        require(
            any(
                code["system"] == expected_system
                and (expected_code is None or code["code"] == expected_code)
                for code in codings
            ),
            location, "expected fixture coding system/code",
        )


def validate_names(item, location):
    for name in array_value(item.get("name"), f"{location}.name"):
        name = object_value(name, f"{location}.name[]")
        text_value(name.get("family"), f"{location}.name.family")
        for given in array_value(name.get("given"), f"{location}.name.given"):
            text_value(given, f"{location}.name.given[]")
    for identifier in array_value(item.get("identifier"), f"{location}.identifier"):
        identifier = object_value(identifier, f"{location}.identifier[]")
        text_value(identifier.get("system"), f"{location}.identifier.system")
        text_value(identifier.get("value"), f"{location}.identifier.value")


def validate_quantity(value, location, code):
    item = object_value(value, location)
    number = positive_number(item.get("value"), f"{location}.value")
    text_value(item.get("unit"), f"{location}.unit")
    require(item.get("system") == UCUM, location, "expected UCUM system")
    require(item.get("code") == code, location, f"expected fixture unit code {code}")
    return number


def validate_reference(value, expected_type, index, location):
    target = object_value(value, location).get("reference")
    require(isinstance(target, str) and target in index, location, "unresolved reference")
    item = index[target]
    require(item["resourceType"] == expected_type, location, f"expected {expected_type} target")
    return item


def validate_dosage(item, location):
    for instruction in array_value(item["dosageInstruction"], f"{location}.dosageInstruction"):
        instruction = object_value(instruction, f"{location}.dosageInstruction[]")
        text_value(instruction.get("text"), f"{location}.dosageInstruction.text")
        timing = object_value(instruction.get("timing"), f"{location}.timing")
        repeat = object_value(timing.get("repeat"), f"{location}.timing.repeat")
        integer_value(repeat.get("frequency"), f"{location}.timing.repeat.frequency", 1)
        positive_number(repeat.get("period"), f"{location}.timing.repeat.period")
        require(repeat.get("periodUnit") == "d", location, "expected fixture period unit d")
        route = object_value(instruction.get("route"), f"{location}.route")
        text_value(route.get("text"), f"{location}.route.text")
    dispense = object_value(item["dispenseRequest"], f"{location}.dispenseRequest")
    validate_quantity(dispense.get("quantity"), f"{location}.dispenseRequest.quantity", "{tbl}")
    validate_quantity(dispense.get("expectedSupplyDuration"), f"{location}.expectedSupplyDuration", "d")
    integer_value(dispense.get("numberOfRepeatsAllowed"), f"{location}.numberOfRepeatsAllowed")
    substitution = object_value(item["substitution"], f"{location}.substitution")
    require(type(substitution.get("allowedBoolean")) is bool, location, "expected substitution boolean")


def validate_resource_values(item, location, bundle_timestamp):
    kind = item["resourceType"]
    if kind in ("Patient", "Practitioner"):
        validate_names(item, location)
    if kind == "Patient":
        require(item["gender"] in ("male", "female", "other", "unknown"), location, "invalid administrative gender")
        birth = item["birthDate"]
        require(isinstance(birth, str) and DATE_PATTERN.fullmatch(birth), location, "expected complete birthDate")
        require(date.fromisoformat(birth) <= bundle_timestamp.date(), location, "birthDate after bundle timestamp")
    elif kind == "Medication":
        validate_concept(item["code"], f"{location}.code", RXNORM)
        validate_concept(item["form"], f"{location}.form", SNOMED)
    elif kind == "Observation":
        require(item["status"] == "final", location, "unsupported Observation status")
        for category in array_value(item["category"], f"{location}.category"):
            validate_concept(category, f"{location}.category[]")
        validate_concept(item["code"], f"{location}.code", LOINC, "29463-7")
        parse_timestamp(item["effectiveDateTime"])
        validate_quantity(item["valueQuantity"], f"{location}.valueQuantity", "kg")
    elif kind == "MedicationRequest":
        require(item["status"] == "active" and item["intent"] == "order", location, "unsupported status or intent")
        require("medicationCodeableConcept" not in item, location, "multiple medication choices")
        parse_timestamp(item["authoredOn"])
        validate_dosage(item, location)
    elif kind == "Organization":
        require(type(item["active"]) is bool, location, "expected active boolean")
        text_value(item["name"], f"{location}.name")
    elif kind == "Encounter":
        require(item["status"] == "finished", location, "unsupported Encounter status")
        validate_coding(item["class"], f"{location}.class")
        period = object_value(item["period"], f"{location}.period")
        start = parse_timestamp(period.get("start"))
        end = parse_timestamp(period.get("end"))
        require(start <= end, location, "encounter period ends before it starts")


def validate_json_tree(root):
    """Reject non-JSON values and non-finite numbers; collect reference targets."""
    references = []
    stack = [(root, 0)]
    while stack:
        value, depth = stack.pop()
        require(depth <= 128, "JSON", "nesting exceeds supported depth")
        if isinstance(value, dict):
            if "reference" in value:
                target = value["reference"]
                require(isinstance(target, str) and bool(target), "reference", "expected non-empty string")
                references.append(target)
            for key, child in value.items():
                require(isinstance(key, str), "JSON", "object keys must be strings")
                stack.append((child, depth + 1))
        elif isinstance(value, list):
            stack.extend((child, depth + 1) for child in value)
        elif type(value) is float:
            require(math.isfinite(value), "JSON", "non-finite number")
        else:
            require(value is None or type(value) in (str, bool, int), "JSON", "unsupported value type")
    return references


def validate_relationships(item, index, location):
    kind = item["resourceType"]
    if kind == "Encounter":
        patient = index[item["subject"]["reference"]]
        require(
            patient.get("managingOrganization", {}).get("reference") == item["serviceProvider"]["reference"],
            location, "encounter organization differs from patient's organization",
        )
    elif kind in ("Observation", "MedicationRequest"):
        patient = index[item["subject"]["reference"]]
        if "managingOrganization" in patient:
            require("encounter" in item, location, "extended patient requires encounter reference")
        if "encounter" not in item:
            return
        encounter = index[item["encounter"]["reference"]]
        require(
            item["subject"]["reference"] == encounter["subject"]["reference"],
            location, "subject differs from encounter patient",
        )
        if kind == "MedicationRequest":
            participants = {p["individual"]["reference"] for p in encounter["participant"]}
            require(item["requester"]["reference"] in participants, location, "requester not in encounter participants")


def validate_dataset(bundle):
    """Validate generated fixtures only; not arbitrary or clinical FHIR data."""
    references = validate_json_tree(bundle)
    bundle = object_value(bundle, "Bundle")
    require(bundle.get("resourceType") == "Bundle", "Bundle", "expected Bundle resource type")
    bundle_type = bundle.get("type")
    require(bundle_type in ("collection", "transaction"), "Bundle.type", "unsupported bundle type")
    canonical_uuid(bundle.get("id"), "Bundle.id")
    validate_security(bundle, "Bundle")
    bundle_timestamp = parse_timestamp(bundle.get("timestamp"))
    entries = array_value(bundle.get("entry"), "Bundle.entry")
    index = {}

    for i, entry in enumerate(entries):
        location = f"Bundle.entry[{i}]"
        entry = object_value(entry, location)
        item = object_value(entry.get("resource"), f"{location}.resource")
        kind = item.get("resourceType")
        require(isinstance(kind, str) and kind in REQUIRED_FIELDS, location, "unsupported resource type")
        identifier = canonical_uuid(item.get("id"), f"{location}.id")
        url = entry.get("fullUrl")
        require(url == f"urn:uuid:{identifier}" and url not in index, location, "duplicate or mismatched fullUrl")
        validate_security(item, location)
        for field in REQUIRED_FIELDS[kind]:
            require(field in item and item[field] is not None, location, f"missing {kind}.{field}")
        if bundle_type == "transaction":
            require(entry.get("request") == {"method": "POST", "url": kind}, location, "invalid transaction request")
        else:
            require("request" not in entry, location, "collection contains transaction request")
        validate_resource_values(item, f"{location}.{kind}", bundle_timestamp)
        index[url] = item

    for url, item in index.items():
        kind = item["resourceType"]
        location = f"{kind}({url})"
        for field, expected_type in REFERENCE_TYPES.get(kind, {}).items():
            if field in item:
                validate_reference(item[field], expected_type, index, f"{location}.{field}")
        # Validate nested participant targets before the relationship pass.
        if kind == "Encounter":
            for participant in array_value(item["participant"], f"{location}.participant"):
                participant = object_value(participant, f"{location}.participant[]")
                validate_reference(participant.get("individual"), "Practitioner", index, f"{location}.participant.individual")

    for target in references:
        require(target in index, "Bundle", f"unresolved internal reference: {target}")
    for url, item in index.items():
        validate_relationships(item, index, f"{item['resourceType']}({url})")
    return True


# Backward-compatible names now use the same implementation.
def generate_bundle(count, seed=None, timestamp=None, bundle_type="collection", extended=False):
    return generate_dataset(count, seed, timestamp, bundle_type, extended)


def validate_bundle(bundle):
    return validate_dataset(bundle)


def reject_json_constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("JSON number exceeds finite floating-point range")
    return parsed


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_bundle(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(
            handle, object_pairs_hook=unique_object,
            parse_constant=reject_json_constant, parse_float=finite_float,
        )


# ---------------------------------------------------------------------------
# Output and reporting
# ---------------------------------------------------------------------------

def count_resources(bundle):
    counts = {}
    for entry in bundle["entry"]:
        kind = entry["resource"]["resourceType"]
        counts[kind] = counts.get(kind, 0) + 1
    return counts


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


def save_bundle(bundle, path, overwrite=False):
    """Compatibility wrapper for atomic pretty-printed JSON output."""
    validate_dataset(bundle)
    write_atomic(path, serialize_bundle(bundle), overwrite)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Synthetic FHIR R4 dataset generator")
    parser.add_argument("--count", type=int, default=1, help="Number of prescriptions (1–10000)")
    parser.add_argument("--seed", type=int, help="Reproducible random seed")
    parser.add_argument("--timestamp", help="Fixed ISO 8601 timestamp with timezone")
    parser.add_argument("--output", default="prescription_fhir.json")
    parser.add_argument("--bundle-type", choices=("collection", "transaction"), default="collection")
    parser.add_argument("--extended", action="store_true", help="Add Organization and Encounter resources")
    parser.add_argument("--stdout", action="store_true", help="Write only JSON to standard output")
    parser.add_argument("--compact", action="store_true", help="Emit compact JSON")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output file")
    parser.add_argument("--quiet", action="store_true", help="Suppress generation summary")
    parser.add_argument("--no-color", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--validate", type=Path, help="Check a synthetic fixture bundle")
    modes.add_argument("--inspect", type=Path, help="Validate and summarize a synthetic fixture bundle")
    modes.add_argument("--self-test", action="store_true", help="Run the included regression suite")
    modes.add_argument("--doctor", action="store_true", help="Report Python/runtime information")
    parser.add_argument("--version", action="version", version=VERSION)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.self_test:
            import unittest
            suite = unittest.defaultTestLoader.discover(
                str(Path(__file__).resolve().parent), pattern="test_main.py",
            )
            if suite.countTestCases() == 0:
                raise ValueError("Regression tests not found; keep test_main.py next to main.py")
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if result.wasSuccessful() else 1

        if args.doctor:
            print(f"Python: {sys.version.split()[0]}")
            print(f"FHIR target: R4 ({FHIR_VERSION})")
            print("Dependencies: Python standard library")
            return 0 if sys.version_info >= (3, 10) else 1

        if args.validate or args.inspect:
            path = args.validate or args.inspect
            bundle = load_bundle(path)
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
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
