"""Contract and failure tests for synthetic integrations, independent of Portal and PostgreSQL."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"backend"), str(ROOT/"operator")]
from bootstrap import Conflict, PROVIDERS, delivery_enabled, documents, run
from contract import contracts
from bootstrap import capabilities, profile
import native


def inputs(combo=(0, 0, 0), strategy="Existing", scenario="ready"):
    return dict(selection={c: dict(provider=providers[i], strategy=strategy)
                           for (c, providers), i in zip(PROVIDERS.items(), combo)}, scenario=scenario)


class Bootstrap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validators = contracts()

    def perform(self, state, action, data=None):
        if data is None:
            data = {"digest": state["plan"]["digest"]}
        run(state, "north", action, data, self.validators)
        return state["plan"]

    def test_lite_without_external_services(self):
        state = {}
        with patch("adapters.HTTPServer", side_effect=AssertionError("unexpected mock server")):
            first = self.perform(state, "discover", {"profile":"Lite"})
            self.assertEqual(first["phase"], "Complete")
            self.assertEqual(self.perform(state, "discover", {"profile":"Lite"}), first)
            self.assertTrue(delivery_enabled(first))
            self.assertEqual(state["inventory"], {})
            self.assertEqual(profile(first["selection"]), "Lite")
            self.assertEqual({r["state"] for r in capabilities(first)}, {"Basic"})
            docs = documents("north", first)
            self.assertEqual(len(docs), 6)
            for doc in docs:
                self.assertNotIn("credentialRef", doc["spec"])
            with patch.object(native.Local, "available", return_value=False):
                self.assertIn("Blocked", [r["state"] for r in capabilities(first)])
                self.assertRaises(Conflict, self.perform, state, "initialize")
        self.assertRaises(ValueError, self.perform, {}, "discover", {"profile":"Lite", "token":"no"})
        self.assertRaises(ValueError, self.perform, {}, "discover", inputs(strategy="Native"))
        self.assertRaises(ValueError, self.perform, {}, "discover", inputs((2, 2, 2), "Install"))

    def test_all_native_and_remote_mixes(self):
        for combo in product(range(3), repeat=3):
            with self.subTest(combo=combo):
                data = inputs(combo)
                for c, i in zip(PROVIDERS, combo):
                    if i == 2:
                        data["selection"][c]["strategy"] = "Native"
                state = {}
                plan = self.perform(state, "discover", data)
                if plan["phase"] != "Complete":
                    self.perform(state, "accept-plan")
                    self.perform(state, "initialize")
                self.assertTrue(delivery_enabled(plan))
                self.assertEqual(len(documents("north", plan)), 9-combo.count(2))
                self.assertEqual(profile(plan["selection"]), ("Enterprise", "Community", "Lite")[combo[0]]
                                 if len(set(combo)) == 1 else "Custom")
                if combo != (2, 2, 2):
                    switch = self.perform(state, "discover", {"profile":"Lite"})
                    self.assertEqual(switch["phase"], "AwaitingApproval")
                    self.assertFalse(delivery_enabled(switch))
                    self.assertRaises(Conflict, self.perform, state, "initialize")
                    self.perform(state, "accept-plan")
                    self.perform(state, "initialize")
                    self.assertTrue(delivery_enabled(switch))

    def test_eight_product_combinations(self):
        for combo in product([0, 1], repeat=3):
            with self.subTest(combo=combo):
                state = {}
                plan = self.perform(state, "discover", inputs(combo))
                self.assertEqual(plan["phase"], "AwaitingApproval")
                self.assertEqual(plan["steps"][2]["path"],
                                 "/api/v2/" if combo[2] else "/api/controller/v2/")
                self.assertEqual(bool(plan["warnings"]), any(combo))
                self.perform(state, "accept-plan")
                self.perform(state, "initialize")
                self.assertEqual(state["inventory"], {})
                self.assertEqual(plan["phase"], "Complete")

    def test_delivery_gates_and_external_instances(self):
        self.assertTrue(delivery_enabled(None))
        for component, strategy, allowed in (("fleet", "Disabled", False), ("delivery", "Mock", False),
                                              ("automation", "Disabled", True)):
            data = inputs((1, 0, 1), "External")
            data["selection"][component]["strategy"] = strategy
            state = {}
            plan = self.perform(state, "discover", data)
            self.assertFalse(delivery_enabled(plan))
            self.perform(state, "accept-plan")
            self.perform(state, "initialize")
            self.assertEqual(delivery_enabled(plan), allowed)
            self.assertFalse(state["inventory"])
        data = inputs(strategy="Disabled")
        self.assertIn("no-components", self.perform({}, "discover", data)["blockers"])

    def test_capabilities_and_ownership(self):
        for scenario in ("empty", "foreign", "missing", "unsupported", "unhealthy"):
            state = {}
            self.assertEqual(self.perform(state, "discover", inputs(scenario=scenario))["phase"], "Blocked")
            self.assertRaises(Conflict, self.perform, state, "accept-plan")
        for scenario in ("foreign", "ready"):
            state = {}
            plan = self.perform(state, "discover", inputs(strategy="Install", scenario=scenario))
            self.assertIn("fleet-ownership", plan["blockers"])
            self.assertRaises(Conflict, self.perform, state, "initialize")
            self.assertFalse(state["inventory"])

    def test_resume_after_serialization_and_recheck(self):
        state = {}
        data = inputs((1, 1, 1), "Install", "interrupt")
        self.perform(state, "discover", data)
        self.perform(state, "accept-plan")
        self.assertEqual(self.perform(state, "initialize")["phase"], "Failed")
        restored = json.loads(json.dumps(state, sort_keys=True))
        for field in ("owner", "uid", "provider"):
            changed = deepcopy(restored)
            changed["inventory"]["fleet"][field] = "foreign"
            self.assertRaises(Conflict, self.perform, changed, "initialize")
            self.assertEqual(changed["creates"], 1)
        self.assertEqual(self.perform(restored, "initialize")["phase"], "Complete")
        self.perform(restored, "initialize")
        self.assertEqual(restored["creates"], 3)
        self.assertEqual(restored["plan"]["attempts"], 2)
        self.perform(restored, "discover", data)
        self.perform(restored, "accept-plan")
        self.perform(restored, "initialize")
        self.perform(restored, "initialize")
        self.assertEqual(restored["creates"], 3)

    def test_approval_and_input_validation(self):
        state = {}
        data = inputs()
        plan = self.perform(state, "discover", data)
        self.perform(state, "reject-plan")
        self.assertRaises(Conflict, self.perform, state, "initialize")
        plan["steps"][0]["version"] = "changed"
        self.assertRaises(Conflict, self.perform, state, "accept-plan")
        for change in [{"provider":"AWX"}, {"strategy":"Delete"}, {"token":"secret"}, {"url":"external"}]:
            wrong = deepcopy(data)
            wrong["selection"]["fleet"].update(change)
            self.assertRaises(ValueError, self.perform, state, "discover", wrong)

    def test_disabled_external_and_preview(self):
        state = {}
        data = inputs(strategy="Disabled")
        self.assertEqual(self.perform(state, "discover", data)["phase"], "Blocked")
        data["selection"]["automation"]["strategy"] = "External"
        data["selection"]["delivery"]["strategy"] = "Mock"
        plan = self.perform(state, "discover", data)
        self.perform(state, "accept-plan")
        self.perform(state, "initialize")
        self.assertEqual(plan["completed"], ["delivery", "automation"])
        self.assertFalse(state["inventory"])
        resources = documents("north", plan)
        self.assertEqual(len(resources), 9)
        for obj in resources:
            self.assertEqual(obj["metadata"]["namespace"], "north-demo")
            if obj["kind"] == "CredentialBinding":
                self.assertEqual(obj["spec"]["access"], "Observe")
                obj["spec"]["password"] = "forbidden"
                self.assertFalse(self.validators[obj["kind"]].is_valid(obj))


if __name__ == "__main__":
    unittest.main(verbosity=2)
