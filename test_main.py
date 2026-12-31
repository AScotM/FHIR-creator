#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Regression tests for the synthetic fixture contract."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import main as fhir
from main import generate_dataset, normalize_timestamp, reference, serialize_bundle, validate_dataset, write_atomic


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


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.bundle = generate_dataset(2, 42, "2026-01-01T00:00:00Z", extended=True)

    def resource(self, kind, i=0):
        return [entry["resource"] for entry in self.bundle["entry"] if entry["resource"]["resourceType"] == kind][i]

    def assert_invalid(self, message):
        with self.assertRaisesRegex(ValueError, message):
            validate_dataset(self.bundle)

    def test_missing_resource_security_label(self):
        del self.resource("Patient")["meta"]
        self.assert_invalid("meta")

    def test_missing_bundle_security_label(self):
        del self.bundle["meta"]
        self.assert_invalid("meta")

    def test_wrong_security_label(self):
        self.resource("Patient")["meta"]["security"][0]["code"] = "other"
        self.assert_invalid("synthetic-data security label")

    def test_invalid_bundle_uuid(self):
        self.bundle["id"] = "invalid"
        self.assert_invalid("UUID")

    def test_noncanonical_uuid(self):
        entry = self.bundle["entry"][0]
        entry["resource"]["id"] = entry["resource"]["id"].replace("-", "")
        entry["fullUrl"] = "urn:uuid:" + entry["resource"]["id"]
        self.assert_invalid("canonical")

    def test_invalid_timestamp(self):
        self.bundle["timestamp"] = "yesterday"
        self.assert_invalid("timestamp")

    def test_invalid_observation_timestamp(self):
        self.resource("Observation")["effectiveDateTime"] = "2026-01-01"
        self.assert_invalid("timestamp")

    def test_invalid_gender(self):
        self.resource("Patient")["gender"] = "invalid"
        self.assert_invalid("gender")

    def test_empty_name(self):
        self.resource("Patient")["name"] = [{}]
        self.assert_invalid("family")

    def test_future_birth_date(self):
        self.resource("Patient")["birthDate"] = "2027-01-01"
        self.assert_invalid("birthDate")

    def test_invalid_medication_code(self):
        self.resource("Medication")["code"] = 42
        self.assert_invalid("code")

    def test_wrong_coding_system(self):
        self.resource("Medication")["code"]["coding"][0]["system"] = "invalid"
        self.assert_invalid("coding system")

    def test_missing_dispense_quantity(self):
        del self.resource("MedicationRequest")["dispenseRequest"]["quantity"]
        self.assert_invalid("quantity")

    def test_negative_dispense(self):
        self.resource("MedicationRequest")["dispenseRequest"]["quantity"]["value"] = -1
        self.assert_invalid("quantity")

    def test_wrong_observation_unit(self):
        self.resource("Observation")["valueQuantity"]["code"] = "g"
        self.assert_invalid("unit code")

    def test_bad_frequency(self):
        self.resource("MedicationRequest")["dosageInstruction"][0]["timing"]["repeat"]["frequency"] = True
        self.assert_invalid("frequency")

    def test_oversized_numeric_value(self):
        self.resource("Observation")["valueQuantity"]["value"] = 10 ** 400
        self.assert_invalid("quantity")

    def test_nonfinite_unknown_field(self):
        self.resource("Patient")["extra"] = float("nan")
        self.assert_invalid("non-finite")

    def test_wrong_encounter_subject(self):
        self.resource("Observation")["subject"] = reference(self.resource("Patient", 1))
        self.assert_invalid("subject differs")

    def test_wrong_encounter_requester(self):
        self.resource("MedicationRequest")["requester"] = reference(self.resource("Practitioner", 1))
        self.assert_invalid("requester not in encounter")

    def test_missing_extended_encounter(self):
        del self.resource("MedicationRequest")["encounter"]
        self.assert_invalid("requires encounter")

    def test_wrong_encounter_participant_type(self):
        self.resource("Encounter")["participant"][0]["individual"] = reference(self.resource("Patient"))
        self.assert_invalid("Practitioner")

    def test_backwards_encounter_period(self):
        self.resource("Encounter")["period"]["end"] = "2025-01-01T00:00:00Z"
        self.assert_invalid("ends before")

    def test_missing_organization_link(self):
        del self.resource("Patient")["managingOrganization"]
        self.assert_invalid("organization differs")

    def test_malformed_reference(self):
        self.resource("Patient")["managingOrganization"] = {"reference": []}
        self.assert_invalid("reference")

    def test_unresolved_nested_reference(self):
        self.resource("Patient")["other"] = {"reference": "urn:uuid:missing"}
        self.assert_invalid("unresolved")

    def test_multiple_medication_choices(self):
        self.resource("MedicationRequest")["medicationCodeableConcept"] = {"text": "test"}
        self.assert_invalid("multiple medication choices")

    def test_invalid_root(self):
        with self.assertRaises(ValueError):
            validate_dataset([])

    def test_nested_limit(self):
        nested = {}
        for _ in range(130):
            nested = {"nested": nested}
        self.bundle["extra"] = nested
        self.assert_invalid("nesting")

    def test_collection_forbids_request(self):
        self.bundle["entry"][0]["request"] = {"method": "POST", "url": "Organization"}
        self.assert_invalid("collection")

    def test_old_timestamp_generation(self):
        self.assertTrue(validate_dataset(generate_dataset(5, 42, "1920-01-01T00:00:00Z")))

    def test_fractional_timestamp_preserved(self):
        self.assertEqual(normalize_timestamp("2026-01-01T00:00:00.123Z"), "2026-01-01T00:00:00.123000+00:00")

    def test_invalid_timezone_offset(self):
        with self.assertRaises(ValueError):
            normalize_timestamp("2026-01-01T01:00:00+15:00")

    def test_invalid_count_type(self):
        with self.assertRaises(ValueError):
            generate_dataset(True)

    def test_legacy_generation_uses_same_pipeline(self):
        timestamp = "2026-01-01T00:00:00Z"
        self.assertEqual(fhir.generate_bundle(1, 42, timestamp), generate_dataset(1, 42, timestamp))


class InputAndCLITests(unittest.TestCase):
    def read_raw(self, payload):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            path.write_text(payload, encoding="utf-8")
            return fhir.load_bundle(path)

    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            self.read_raw('{"a":1,"a":2}')

    def test_nested_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            self.read_raw('{"a":{"b":1,"b":2}}')

    def test_nonstandard_numbers(self):
        for value in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read_raw('{"a":' + value + '}')

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(fhir.__file__).resolve()), *args],
            text=True, capture_output=True, check=False,
        )

    def test_stdout_json_only(self):
        result = self.run_cli("--count", "3", "--extended", "--bundle-type", "transaction", "--stdout")
        self.assertEqual(result.returncode, 0, result.stderr)
        bundle = json.loads(result.stdout)
        self.assertEqual(len(bundle["entry"]), 19)
        self.assertTrue(validate_dataset(bundle))

    def test_cli_malformed_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text('{"resourceType": "Bundle", "bad": NaN}', encoding="utf-8")
            result = self.run_cli("--validate", str(path))
            self.assertEqual(result.returncode, 1)
            self.assertIn("Invalid JSON number", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_cli_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            path.write_text("original", encoding="utf-8")
            self.assertEqual(self.run_cli("--output", str(path), "--quiet").returncode, 1)
            self.assertEqual(path.read_text(encoding="utf-8"), "original")
            self.assertEqual(self.run_cli("--output", str(path), "--overwrite", "--quiet").returncode, 0)
            self.assertTrue(validate_dataset(fhir.load_bundle(path)))

    def test_legacy_save_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            bundle = generate_dataset(1, 42, "2026-01-01T00:00:00Z")
            fhir.save_bundle(bundle, path)
            self.assertEqual(fhir.load_bundle(path), bundle)
            with self.assertRaises(FileExistsError):
                fhir.save_bundle(bundle, path)


if __name__ == "__main__":
    unittest.main()
