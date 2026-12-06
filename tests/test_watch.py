import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import watch  # noqa: E402

# Shape copied from the live OVH response (6 Dec 2026), trimmed.
SAMPLE = {
    "models": [
        {
            "planCode": "vps-2027-model1",
            "datacenters": [
                {"datacenter": "WAW", "remoteStorage": False, "status": "out-of-stock",
                 "linuxStatus": "out-of-stock", "windowsStatus": "out-of-stock", "daysBeforeDelivery": 0},
            ],
        },
        {
            "planCode": "vps-2027-model2",
            "datacenters": [
                # "available" overall but only for Windows -> must be ignored
                {"datacenter": "GRA", "remoteStorage": False, "status": "available",
                 "linuxStatus": "out-of-stock", "windowsStatus": "available", "daysBeforeDelivery": 0},
                # Linux available but outside the EU -> ignored by default
                {"datacenter": "SGP", "remoteStorage": False, "status": "available",
                 "linuxStatus": "available", "windowsStatus": "out-of-stock", "daysBeforeDelivery": 0},
                # Linux available in Warsaw, two storage variants -> one entry
                {"datacenter": "WAW", "remoteStorage": False, "status": "available",
                 "linuxStatus": "available", "windowsStatus": "available", "daysBeforeDelivery": 0},
                {"datacenter": "WAW", "remoteStorage": True, "status": "available",
                 "linuxStatus": "available", "windowsStatus": "available", "daysBeforeDelivery": 0},
            ],
        },
        {
            "planCode": "vps-2027-model2.LZ",
            "datacenters": [
                {"datacenter": "EU-CENTRAL-LZ-PRG", "remoteStorage": True, "status": "available",
                 "linuxStatus": "available", "windowsStatus": "out-of-stock", "daysBeforeDelivery": 0},
            ],
        },
        {
            "planCode": "vps-2027-model3",
            "datacenters": [
                {"datacenter": "UK", "remoteStorage": False, "status": "available",
                 "linuxStatus": "available", "windowsStatus": "available", "daysBeforeDelivery": 0},
            ],
        },
    ]
}

PLANS = ["vps-2027-model2", "vps-2027-model3", "vps-2027-model4"]
DCS = watch.DEFAULT_DATACENTERS.split(",")


class FindAvailable(unittest.TestCase):
    def test_only_linux_in_wanted_datacenters(self):
        found = watch.find_available(SAMPLE, PLANS, DCS)
        keys = [watch.key_of(e) for e in found]
        self.assertEqual(keys, ["vps-2027-model2@WAW", "vps-2027-model3@UK"])

    def test_storage_variants_merged(self):
        found = watch.find_available(SAMPLE, PLANS, DCS)
        waw = next(e for e in found if e["datacenter"] == "WAW")
        self.assertEqual(waw["storage"], ["local", "remote"])

    def test_local_zones_only_when_requested(self):
        with_lz = PLANS + [p + ".LZ" for p in PLANS]
        found = watch.find_available(SAMPLE, with_lz, DCS)
        self.assertIn("vps-2027-model2.LZ@EU-CENTRAL-LZ-PRG", [watch.key_of(e) for e in found])

    def test_unwatched_plan_ignored(self):
        found = watch.find_available(SAMPLE, ["vps-2027-model1"], DCS)
        self.assertEqual(found, [])


class Fetch(unittest.TestCase):
    def test_official_api_shape(self):
        per_plan = {"datacenters": [{"datacenter": "WAW", "linuxStatus": "available"}]}
        with mock.patch.object(watch, "_get_json", return_value=per_plan) as get:
            data = watch.fetch_availability("PL", ["vps-2027-model2", "vps-2027-model3"])
        self.assertEqual(get.call_count, 2)
        self.assertIn("eu.api.ovh.com", get.call_args_list[0][0][0])
        self.assertEqual([m["planCode"] for m in data["models"]], ["vps-2027-model2", "vps-2027-model3"])
        found = watch.find_available(data, ["vps-2027-model2"], ["WAW"])
        self.assertEqual(found[0]["storage"], ["local"])

    def test_falls_back_to_website_endpoint(self):
        calls = []

        def fake(url):
            calls.append(url)
            if "eu.api.ovh.com" in url:
                raise OSError("blocked")
            return SAMPLE

        with mock.patch.object(watch, "_get_json", side_effect=fake):
            data = watch.fetch_availability("PL", PLANS)
        self.assertIs(data, SAMPLE)
        self.assertIn("aggregated", calls[-1])


class MainFlow(unittest.TestCase):
    def run_main(self, state_dir, extra_env=None):
        env = {
            "STATE_FILE": os.path.join(state_dir, "state.json"),
            "DRY_RUN": "1",
            "PLANS": ",".join(PLANS),
        }
        env.update(extra_env or {})
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(watch, "fetch_availability", return_value=SAMPLE), \
             mock.patch.object(watch, "notify") as notify:
            watch.main()
        return notify

    def test_notifies_once_then_stays_quiet(self):
        with tempfile.TemporaryDirectory() as d:
            first = self.run_main(d)
            self.assertEqual(first.call_count, 1)
            self.assertEqual(len(first.call_args[0][0]), 2)
            second = self.run_main(d)
            self.assertEqual(second.call_count, 0)

    def test_notifies_again_after_stock_returns(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_main(d)
            # stock disappears
            with open(os.path.join(d, "state.json"), "w") as fh:
                json.dump({"available": []}, fh)
            again = self.run_main(d)
            self.assertEqual(again.call_count, 1)

    def test_fetch_error_does_not_crash(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {"STATE_FILE": os.path.join(d, "s.json")}), \
             mock.patch.object(watch, "fetch_availability", side_effect=OSError("boom")):
            self.assertEqual(watch.main(), 0)


if __name__ == "__main__":
    unittest.main()
