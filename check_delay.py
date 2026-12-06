import base64
import unittest

from tests.support import BroadcastCase


class OriginalBroadcast(BroadcastCase):
    def test_original_single_clock(self):
        a = self.permit("E", [4, 5])
        self.air(a, 202)
        self.advance(4)
        b = self.permit("E", [5, 6])
        self.air(b, 202)
        self.advance(12)
        edition = self.call("POST", "/close")
        saved = self.call("GET", "/archive", edition_id=edition["edition_id"])
        self.assertEqual([(a, 4, "r1"), (b, 5, "r1")], [
            (row["permit_id"], row["actual_start"], row["source"]["revision"])
            for row in saved["entries"]
        ])

    def test_original_close_before_final_beat(self):
        self.advance(1)
        self.assertFalse(self.call("POST", "/close")["entries"])
        self.assertTrue(self.call("GET", "/performance")["closed"])


class DelayedBroadcast(BroadcastCase):
    def enable(self):
        a = self.permit("E", [4, 5])
        request = dict(permit_id=a, skip_beats=[5, 7], sync_beat=8)
        setting = self.call("POST", "/delay", **request)
        self.assertEqual(dict(request, show_id=self.show_id), setting)
        return a, request, setting

    def performance(self):
        return self.call("GET", "/performance")

    def test_late_promise_survives_through_archive(self):
        a, request, setting = self.enable()
        self.advance(3)
        self.call("POST", "/close", 409)
        self.assertFalse(self.performance()["closed"])
        self.advance(4)
        self.assertEqual(setting, self.call("POST", "/delay", **dict(request, skip_beats=[7, 5])))
        b = self.permit("E", [5, 6])
        c = self.permit("E", [7, 8])
        self.assertEqual(self.air(b, 202), self.air(b, 202))
        self.air(c, 409)
        self.reopen()
        self.air(b, 202)
        result = self.advance(8)
        self.assertIn({"beat": 8, "state": "skipped", "program_beat": 7}, result["events"])
        self.air(c, 409)
        performance = self.performance()
        facts = [(row["output_beat"], row["program_beat"], row["kind"], row["permit_id"])
                 for row in performance["timeline"] if row["output_beat"] >= 4]
        self.assertEqual([(4, None, "insertion", a), (5, 4, "program", None),
                          (6, 5, "oral", b), (7, 6, "program", None),
                          (8, 8, "program", None)], facts)
        self.assertEqual([7], performance["skipped"])
        receipt = self.status(b)["receipt"]
        self.assertEqual((5, 6, 7), (receipt["program_beat"], receipt["actual_start"], receipt["end"]))
        self.assertEqual(receipt, self.air(b)["receipt"])
        original = self.call("GET", "/asset", asset_id="E", revision="r1")
        self.advance(12)
        final = self.performance()
        self.assertEqual(list(range(12)), [row["output_beat"] for row in final["timeline"]])
        edition = self.call("POST", "/close")
        self.reopen()
        changed = bytearray(base64.b64decode(original["audio_base64"]))
        changed[-1] ^= 1
        self.call("POST", "/asset", 201, asset_id="E", revision="r2", kind="description", beats=1,
                  audio_base64=base64.b64encode(changed).decode("ascii"))
        saved = self.call("GET", "/archive", edition_id=edition["edition_id"])
        self.assertEqual(final["timeline"], saved["timeline"])
        self.assertEqual([7], saved["skipped"])
        self.assertEqual([(a, 4, 4, 5), (b, 5, 6, 7)], [
            (row["permit_id"], row["program_beat"], row["actual_start"], row["actual_end"])
            for row in saved["entries"]
        ])
        self.assertEqual(receipt["start_id"], saved["entries"][1]["start_id"])
        self.assertTrue(all(row["source"] == original for row in saved["entries"]))
        self.assertEqual(edition, self.call("POST", "/close"))

    def test_admission_follows_the_observed_program(self):
        self.enable()
        self.advance(6)
        before = self.performance()
        row = next(row for row in before["timeline"] if row["output_beat"] == 6)
        self.assertIn(row["program_beat"], (5, 6))
        b = self.permit("E", [6, 7])
        if row["program_beat"] == 6:
            self.air(b, 409)
            skipped = [5]
        else:
            self.air(b, 202)
            skipped = [7]
        self.advance(8)
        after = self.performance()
        self.assertEqual(before["timeline"], after["timeline"][:len(before["timeline"])])
        self.assertEqual(skipped, after["skipped"])
        self.assertEqual(8, after["timeline"][-1]["program_beat"])
        status = self.status(b)
        if skipped == [5]:
            self.assertEqual("not_started", status["state"])
        else:
            self.assertEqual(7, status["receipt"]["actual_start"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
