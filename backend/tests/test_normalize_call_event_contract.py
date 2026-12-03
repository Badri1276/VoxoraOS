import json
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
NODE_SOURCE = ROOT / "docs" / "automation" / "normalize-call-event.js"
EXAMPLES = ROOT / "docs" / "automation" / "example-payloads.json"

NODE_RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const event = JSON.parse(fs.readFileSync(0, 'utf8'));
const request = { json: { body: event }, binary: { fixture: 'preserved' } };
const output = vm.runInNewContext(`(() => {\n${code}\n})()`, {
  $input: { first: () => request },
});
process.stdout.write(JSON.stringify(output));
"""


class NormalizeCallEventContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("node") is None:
            raise unittest.SkipTest("Node.js is required to execute the n8n Code node source")

    def valid_event(self):
        return {
            "schema_version": "1.0",
            "event_id": "event-1",
            "event_key": "default:call:call-1:call.missed",
            "tenant_id": "default",
            "event_type": "call.missed",
            "occurred_at": "2026-12-04T10:00:00Z",
            "source": "voxoraos",
            "data": {
                "tenant_id": "default",
                "call_id": "call-1",
                "employee_id": 1,
                "status": "missed",
                "phone": "+14155550124",
            },
        }

    def execute_normalizer(self, event):
        completed = subprocess.run(
            ["node", "-e", NODE_RUNNER, str(NODE_SOURCE)],
            input=json.dumps(event),
            text=True,
            capture_output=True,
            cwd=ROOT,
        )
        if completed.returncode != 0:
            self.fail(f"Node normalizer failed: {completed.stderr}")
        return json.loads(completed.stdout)[0]

    def test_valid_missed_call_has_no_rejection_and_preserves_binary(self):
        result = self.execute_normalizer(self.valid_event())
        self.assertTrue(result["json"]["is_valid_missed"])
        self.assertIsNone(result["json"]["rejection_status"])
        self.assertIsNone(result["json"]["rejection_message"])
        self.assertEqual(result["json"]["call_status"], "missed")
        self.assertEqual(result["binary"], {"fixture": "preserved"})

    def test_malformed_envelope_returns_400(self):
        event = self.valid_event()
        del event["data"]
        result = self.execute_normalizer(event)["json"]
        self.assertFalse(result["is_valid_missed"])
        self.assertEqual(result["rejection_status"], 400)
        self.assertEqual(result["rejection_message"], "Malformed canonical event envelope")

    def test_missing_top_level_tenant_id_is_malformed_envelope(self):
        event = self.valid_event()
        del event["tenant_id"]
        result = self.execute_normalizer(event)["json"]
        self.assertFalse(result["is_valid_missed"])
        self.assertEqual(result["rejection_status"], 400)
        self.assertEqual(result["rejection_message"], "Malformed canonical event envelope")

    def test_unsupported_event_returns_422(self):
        event = self.valid_event()
        event["event_type"] = "call.completed"
        result = self.execute_normalizer(event)["json"]
        self.assertFalse(result["is_valid_missed"])
        self.assertEqual(result["rejection_status"], 422)
        self.assertEqual(result["rejection_message"], "Unsupported event type")

    def test_missing_call_id_returns_422(self):
        event = self.valid_event()
        del event["data"]["call_id"]
        self.assert_invalid_missed_data(event)

    def test_missing_or_mismatched_nested_tenant_id_returns_422(self):
        for value in (None, "other-tenant"):
            with self.subTest(tenant_id=value):
                event = self.valid_event()
                if value is None:
                    del event["data"]["tenant_id"]
                else:
                    event["data"]["tenant_id"] = value
                self.assert_invalid_missed_data(event)

    def test_invalid_employee_id_returns_422(self):
        for value in (0, "1"):
            with self.subTest(employee_id=value):
                event = self.valid_event()
                event["data"]["employee_id"] = value
                self.assert_invalid_missed_data(event)

    def test_invalid_phone_returns_422(self):
        event = self.valid_event()
        event["data"]["phone"] = "4155550124"
        self.assert_invalid_missed_data(event)

    def test_documented_example_satisfies_normalizer_contract(self):
        example = json.loads(EXAMPLES.read_text(encoding="utf-8"))["call.missed"]
        result = self.execute_normalizer(example)["json"]
        self.assertTrue(result["is_valid_missed"])
        self.assertIsNone(result["rejection_status"])
        self.assertIsNone(result["rejection_message"])

    def test_workflow_export_matches_normalizer_source(self):
        exported_workflow = json.loads(
            (ROOT / "docs" / "automation" / "missed-call-recovery.json").read_text(encoding="utf-8")
        )
        exported_node = next(
            node for node in exported_workflow["nodes"] if node.get("name") == "Normalize Call Event"
        )
        self.assertEqual(exported_node["parameters"]["jsCode"], NODE_SOURCE.read_text(encoding="utf-8"))

    def assert_invalid_missed_data(self, event):
        result = self.execute_normalizer(event)["json"]
        self.assertFalse(result["is_valid_missed"])
        self.assertEqual(result["rejection_status"], 422)
        self.assertEqual(result["rejection_message"], "Missing or mismatched missed-call identifiers")


if __name__ == "__main__":
    unittest.main()
