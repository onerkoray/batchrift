import json
import unittest
from batchrift import BASE, describe, expected, plans, validate


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = json.loads((BASE / "evidence/report.json").read_text())
        cls.events = json.loads((BASE / "examples/transfers.json").read_text())

    def test_input(self):
        validate(self.events)
        self.assertEqual(self.r["events"], self.events)
        for invalid in [[], self.events * 2, [{}], [dict(self.events[0], seq=True)],
                        [dict(self.events[0], tick=-1)], [dict(self.events[0], seq=2)]]:
            with self.assertRaises(ValueError):
                validate(invalid)

    def test_plans(self):
        for n in range(1, 6):
            self.assertEqual(len(set(plans(n))), 2**(n-1))
            for p in plans(n):
                self.assertEqual(sorted(set(p)), list(p))
                self.assertTrue(all(1 <= i < n for i in p))

    def test_counts(self):
        self.assertEqual(self.r["dbt_runs"], 20)
        self.assertEqual(self.r["schedules"], 8)
        self.assertEqual(self.r["expected"], {"A":55, "B":145})
        for name, count, edges in [("strict",4,4),("inclusive",7,12),("latest",4,8),("sequence",0,0)]:
            m = self.r["modes"][name]
            self.assertEqual(m, describe(m["trials"]))
            self.assertEqual(m["plans_with_any_error"], count)
            self.assertEqual(m["final_differences_vs_unsplit"], count)
            self.assertEqual(len(m["changed_edges"]), edges)

    def test_all_states(self):
        for m in self.r["modes"].values():
            self.assertEqual([tuple(t["cuts"]) for t in m["trials"]], plans(4))
            for trial in m["trials"]:
                self.assertEqual([s["through"] for s in trial["steps"]], trial["cuts"]+[4])
                for s in trial["steps"]:
                    self.assertEqual(sum(s["stock"].values()), 200)
                    self.assertEqual(s["matches"], s["stock"] == expected(self.events[:s["through"]]))

    def test_one_boundary(self):
        edges = self.r["modes"]["strict"]["changed_edges"]
        self.assertEqual({e["after_event"] for e in edges}, {2})
        for m in self.r["modes"].values():
            for e in m["changed_edges"]:
                self.assertEqual(set(e["without"]) ^ set(e["with"]), {e["after_event"]})

    def test_two_extremes_miss_failure(self):
        t = self.r["modes"]["latest"]["trials"]
        self.assertTrue(t[0]["steps"][-1]["matches"])
        self.assertTrue(t[-1]["steps"][-1]["matches"])
        self.assertEqual(t[1]["steps"][-1]["stock"], {"A":80,"B":120})


if __name__ == "__main__":
    unittest.main()
