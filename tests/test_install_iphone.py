import base64
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install_iphone import device_seeds, select_iphone


def device(udid, transport="localNetwork", paired="paired", kind="iPhone"):
    return {"hardwareProperties": {"deviceType": kind, "udid": udid},
            "connectionProperties": {"transportType": transport, "pairingState": paired}}


class InstallPhoneTests(unittest.TestCase):
    def test_seed_includes_offline_macs_without_unrelated_devices(self):
        peer = dict(name="第二台 Mac", url="https://two.demo.ts.net:47631/", online=False)
        host, encoded = device_seeds(("100.64.0.1", "one.demo.ts.net", "工作 Mac", {"phone": "ignored"},
                                      [peer, peer, dict(peer, url="https://other.test.ts.net:47631/")]))
        self.assertEqual(json.loads(base64.b64decode(encoded)),
                         [{"name": "工作 Mac", "host": host}, {"name": "第二台 Mac", "host": "two.demo.ts.net"}])

    def test_single_signed_paired_wifi_phone(self):
        phone = device("a")
        nearby = [phone, device("b", kind="iPad"), device("c", paired="unpaired")]
        self.assertIs(select_iphone(nearby, ["a", "b", "c"]), phone)
        with self.assertRaises(ValueError):
            select_iphone(nearby, ["z"])

    def test_never_guess_when_ambiguous(self):
        with self.assertRaises(ValueError):
            select_iphone([device("a"), device("b")], ["a", "b"])
        wired = device("a", "wired")
        self.assertIs(select_iphone([wired, device("b")], ["a", "b"]), wired)
        with self.assertRaises(ValueError):
            select_iphone([wired, device("b")], ["b"])
