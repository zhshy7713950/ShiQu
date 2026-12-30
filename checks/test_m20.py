from unittest import TestCase
from checks import m20


class Acceptance(TestCase):
    def test_upgrade(self):
        for ref in ("44de6dc", "9c03cbe"):
            self.assertEqual(m20.upgrade(ref)["restored"], [24, 25])

    def test_faults(self):
        for scenario, calls in (("off", 0), ("timeout", 1), ("quota", 0)):
            self.assertEqual(m20.fault(scenario)["calls"], calls)

    def test_latency(self):
        from checks import m20_load as load

        rows = [{"ms": i, "status": 200} for i in range(1, 201)]
        rows[-1]["status"] = 504
        self.assertEqual(
            load.latency(rows, 500), dict(n=200, p95=190, failures=1, passed=False)
        )

    def test_window(self):
        from checks.m20_load import window

        rows = [
            dict(
                ts=i * 900,
                boot="a",
                release="v",
                oom=0,
                cpu=10,
                memory=100,
                disk=500,
                queue=2,
                errors=0,
                requests=i,
                limit=512 * 1024**2,
                arch="aarch64",
            )
            for i in range(289)
        ]
        self.assertEqual(window(rows)["hours"], 72)
        for field, bad in (("boot", "b"), ("oom", 1), ("release", "other"), ("ts", 0)):
            with self.assertRaises(ValueError):
                window(rows[:2] + [dict(rows[2], **{field: bad})] + rows[3:])
        with self.assertRaises(ValueError):
            window(rows[:4] + rows[5:])

    def test_trial(self):
        from checks.m20_trial import summarize

        days = [
            dict(
                day=f"2026-12-{i:02}",
                build="1.1.0-34",
                version="m13.1",
                account="A",
                human=True,
                sample=str(i),
                created=1796054400 + (i - 1) * 86400,
                votes={
                    str(j): j % 10 < v
                    for j, v in enumerate([7] * 10 + [5] * 10 + [3] * 10)
                },
                groups={
                    k: dict(count=10, worth=v, ids=list(range(start, start + 10)))
                    for k, v, start in zip(
                        ("personal", "generic", "timeline"), (7, 5, 3), (0, 10, 20)
                    )
                },
                saves=1,
                reads=5,
                repeats=2,
                exposures=20,
                novel=4,
                recommended=10,
                sources=7,
                mistakes=1,
                relaxed=2,
                free=3,
                paid=0,
                pending=0,
                authorized=False,
                leaks=0,
            )
            for i in range(1, 15)
        ]
        self.assertEqual(summarize(days)["delta_pp"], 20)
        self.assertFalse(summarize(days)["ready"])
        self.assertTrue(summarize(days, improved=True)["ready"])
        with self.assertRaises(ValueError):
            summarize(days[:-1] + [dict(days[-1], sample="1")])
        for field, value in (
            ("paid", 10000001),
            ("leaks", 1),
            ("pending", 2),
            ("version", "new"),
        ):
            self.assertFalse(
                summarize(days[:-1] + [dict(days[-1], **{field: value})], True)["ready"]
            )
        days[-1]["groups"]["generic"]["count"] = 9
        days[-1]["groups"]["generic"]["ids"].pop()
        del days[-1]["votes"]["19"]
        self.assertEqual(summarize(days, improved=True)["missing"], 1)
        with self.assertRaises(ValueError):
            summarize(days + days)

    def test_release(self):
        from checks.m20_release import gate

        required = "M12 M13 M14 M15 M16 M17 M18 M19 V97 V98 V99 V100 device monthly owner".split()
        self.assertEqual(gate("A", {}), required)

        evidence = {
            key: dict(candidate="A", passed=True, proof="report") for key in required
        }
        self.assertEqual(gate("A", evidence), [])
        from checks.m20_release import verify_proofs

        self.assertEqual(verify_proofs("A", evidence), required)
        evidence["V99"]["candidate"] = "B"
        del evidence["M19"]
        self.assertEqual(gate("A", evidence), ["M19", "V99"])

    def test_empty_trial(self):
        from checks.m20_trial import summarize

        self.assertEqual(summarize([])["missing"], 14)
        self.assertFalse(summarize([], True)["ready"])

    def test_missing_request(self):
        from checks.m20_load import report

        with self.assertRaises(ValueError):
            report(
                [
                    dict(
                        kind="search",
                        index=2,
                        warmup=True,
                        ms=4,
                        status=200,
                        candidate="A",
                        mixed=True,
                    )
                ]
            )

    def test_blind_judgment(self):
        from checks.m20_trial import judge

        blind = dict(
            sample="abc", items=[dict(id=7, title="文章", excerpt="摘要", source="甲")]
        )

        def request(method, path, body):
            if method == "POST":
                return blind
            self.assertEqual(body, {"7": True})
            self.assertTrue(path.endswith("/abc"))
            return dict(created=1796054400, groups={}, version="m13.1")

        prompts = []
        result = judge(request, lambda text: prompts.append(text) or "y")
        self.assertEqual(result["day"], "2026-12-01")
        self.assertEqual(len(prompts), 1)
        self.assertNotIn("personal", prompts[0])
        self.assertNotIn("文章", str(result))
