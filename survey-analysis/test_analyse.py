#!/usr/bin/env python3
"""Tests for analyse.py against the registered plan. Run: python3 test_analyse.py"""
import csv, math, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import analyse as A, simulate as S

def base(**kw):
    r = {k: "" for k in S.header()}
    r.update(C1="Y", S1="Y", S2="Y", S3="Y", S4="N", C2="Y", submitdate="1980-01-01 00:00:00")
    r.update(kw); return r

def N(r): return {A.norm(k): v for k, v in r.items()}

def write(rows, d):
    p = os.path.join(d, "in.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=S.header()); w.writeheader(); w.writerows(rows)
    return p

def readcsv(p):
    with open(p, encoding="utf-8") as f: return list(csv.DictReader(f))

class T(unittest.TestCase):
    def test_wilson_reference(self):
        # Reference values: Wilson 1927 score interval, z = 1.96 (Newcombe 1998, Table I: 81/263 -> 0.2553 to 0.3662)
        lo, hi = A.wilson(81, 263); self.assertAlmostEqual(lo, 0.2553, 3); self.assertAlmostEqual(hi, 0.3662, 3)
        lo, hi = A.wilson(0, 20); self.assertEqual(lo, 0.0); self.assertAlmostEqual(hi, 0.1611, 3)
        lo, hi = A.wilson(20, 20); self.assertAlmostEqual(lo, 0.8389, 3); self.assertEqual(hi, 1.0)

    def test_outcome_definitions(self):
        oral = base(**{"Q8[SMOKE]": "Y"}); gel = base(**{"Q9[PRACT]": "Y"})
        both = base(**{"Q8[CLOT]": "Y", "Q9[CANTGET]": "Y"})
        none_dk = base(**{"Q8[NONE]": "Y", "Q8[DK]": "Y", "Q9[DK]": "Y"})
        skip9 = base(**{"Q8[CLOT]": "Y"})
        p = A.primary([N(oral | {"Q9[NONE]": "Y"}), N(gel | {"Q8[DK]": "Y"}), N(both), N(none_dk), N(skip9)])
        self.assertEqual((p["k"], p["n_denominator"], p["n_skipped_8_or_9"], p["n_eligible"]), (1, 4, 1, 5))
        # sensitivity: "Practical reasons" alone no longer counts
        r = N(base(**{"Q8[CLOT]": "Y", "Q9[PRACT]": "Y"}))
        self.assertEqual(A.primary([r])["k"], 1)
        self.assertEqual(A.primary([r], A.GEL_REASONS_SENS)["k"], 0)
        self.assertEqual(A.primary([r], A.GEL_REASONS_SENS)["n_denominator"], 1)

    def test_groups(self):
        self.assertEqual(A.group(N(base(**{"Q1[GA]": "Y", "Q1[MENO]": "Y"}))), "Gender-affirming")
        self.assertEqual(A.group(N(base(**{"Q1[FERT]": "Y"}))), "Gynaecological")
        self.assertEqual(A.group(N(base(**{"Q1[OTH]": "Y"}))), "Other or not stated")
        self.assertEqual(A.group(N(base(**{"Q1[PNS]": "Y"}))), "Other or not stated")
        self.assertEqual(A.group(N(base())), "Other or not stated")

    def test_exclusions(self):
        rows = [base(C1="N", submitdate=""), base(S2="N", submitdate=""), base(S4="Y", submitdate=""),
                base(C2="N", submitdate=""), base(submitdate="", **{"Q2": "A1"}), base(HP="x", Q2="A1"),
                base(), base(Q2="A1")]
        keep, ex = A.classify([{A.norm(k): v for k, v in r.items()} for r in rows])
        self.assertEqual(len(keep), 1)
        self.assertEqual(list(ex.values()), [1, 2, 1, 1, 1, 1])

    def test_header_forms(self):
        self.assertEqual(A.norm("Q8[CLOT]"), "Q8_CLOT"); self.assertEqual(A.norm("Q8_CLOT"), "Q8_CLOT")

    def test_no_free_text_and_groups(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "sim.csv"); S.main(src, 400, 7)
            out = os.path.join(d, "out"); A.run(src, out)
            for fn in os.listdir(out):
                self.assertNotIn("SIMULATED FREE TEXT", open(os.path.join(out, fn), encoding="utf-8").read(), fn)
            # Other is never printed; age and region never cross-tabulated (only the three printed groups appear)
            for row in readcsv(os.path.join(out, "frequencies.csv")):
                self.assertIn(row["group"], A.PRINTED)

    def test_complement_rule(self):
        cells = {"All": (93, 100), "Gender-affirming": (48, 50), "Gynaecological": (30, 30), "Other or not stated": (15, 20)}
        r = A.render(cells, False)
        self.assertEqual(r["Gender-affirming"][0], A.W)
        self.assertEqual(r["Gynaecological"][0], "30")  # 100% is allowed for a non-sensitive measure

    def test_everyone_rule_sensitive_only(self):
        cells = {"All": (60, 100), "Gender-affirming": (30, 30), "Gynaecological": (20, 50), "Other or not stated": (10, 20)}
        self.assertEqual(A.render(cells, True)["Gender-affirming"][0], A.W)
        self.assertEqual(A.render(cells, False)["Gender-affirming"][0], "30")

    def test_subtraction_from_all(self):
        # Other has 2: All minus the printed groups must not reveal it
        cells = {"All": (52, 100), "Gender-affirming": (30, 60), "Gynaecological": (20, 30), "Other or not stated": (2, 10)}
        r = A.render(cells, False)
        self.assertTrue(r["Gender-affirming"][0] == A.W or r["Gynaecological"][0] == A.W)
        self.assertEqual(r["All"][0], "52")

    def test_small_denominator_by_subtraction(self):
        cells = {"All": (40, 83), "Gender-affirming": (30, 60), "Gynaecological": (10, 20), "Other or not stated": (0, 3)}
        r = A.render(cells, False)
        self.assertEqual(r["Gynaecological"][1], A.W)  # n_Other = 83 - 60 - 20 would be 3

    def test_closed_column_needs_two(self):
        opts = ["a", "b", "c", "Skipped"]
        K = {"a": {}, "b": {}, "c": {}, "Skipped": {}}
        vals = {"All": (40, 40, 18, 2), "Gender-affirming": (20, 20, 9, 1), "Gynaecological": (10, 10, 5, 0), "Other or not stated": (10, 10, 4, 1)}
        for g, v in vals.items():
            for o, x in zip(opts, v): K[o][g] = x
        N = {g: sum(v) for g, v in vals.items()}
        hk, _ = A.protect_table(opts, K, N, False, True)
        for g in A.PRINTED:
            hidden = [o for o in opts if (o, g) in hk]
            self.assertTrue(len(hidden) == 0 or len(hidden) >= 2, (g, hidden))
            self.assertFalse(A.small(sum(K[o][g] for o in hidden)), (g, hidden))

    def test_small_sample_is_withheld(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [base(**{"Q1[GA]": "Y", "Q8[CLOT]": "Y", "Q9[SKIN]": "Y"}) for _ in range(3)]
            out = os.path.join(d, "out"); A.run(write(rows, d), out)
            p = readcsv(os.path.join(out, "primary.csv"))[0]
            self.assertEqual((p["k"], p["n"], p["pct"], p["wilson95"]), (A.W,) * 4)

    def test_audit_no_recoverable_small_figure(self):
        """Attack the published tables by subtraction, over many simulated samples, small and large."""
        for seed, n in [(s, n) for s in range(12) for n in (60, 150, 400)]:
            with tempfile.TemporaryDirectory() as d:
                src = os.path.join(d, "sim.csv"); S.main(src, n, seed)
                out = os.path.join(d, "out"); A.run(src, out)
                fr = readcsv(os.path.join(out, "frequencies.csv"))
                pub = {(r["question"], r["option"], r["group"]): r for r in fr}
                for (q, o, g), r in pub.items():
                    # 1. shown figures obey the cell rule
                    if r["k"] != A.W and r["n"] != A.W:
                        k, m = int(r["k"]), int(r["n"])
                        self.assertFalse(A.small(k) or A.small(m - k) or A.small(m), r)
                        if q.split()[0] in A.SENSITIVE and m: self.assertNotEqual(k, m, r)
                    # 2. All minus printed groups (= Other plus any withheld groups) is never a small number
                    if g == "All" and r["k"] != A.W:
                        ga, gy = pub[(q, o, "Gender-affirming")], pub[(q, o, "Gynaecological")]
                        if ga["k"] != A.W and gy["k"] != A.W:
                            self.assertFalse(A.small(int(r["k"]) - int(ga["k"]) - int(gy["k"])), (q, o, seed, n))
                # 3. closed questions: a group's total minus its shown cells is never a single or small hidden figure
                qs = {}
                for (q, o, g), r in pub.items(): qs.setdefault((q, g), []).append(r)
                for (q, g), rs in qs.items():
                    if not (q in A.SINGLE or q.startswith("Q7B")) or rs[0]["n"] == A.W: continue
                    hidden = [r for r in rs if r["k"] == A.W]
                    if hidden:
                        rest = int(rs[0]["n"]) - sum(int(r["k"]) for r in rs if r["k"] != A.W)
                        self.assertGreaterEqual(len(hidden), 2, (q, g, seed, n))
                        self.assertFalse(A.small(rest), (q, g, seed, n))
                # 4. key-indicator skipped figures agree with frequencies.csv
                for r in readcsv(os.path.join(out, "key_indicators.csv")):
                    q = {"Oral": "Q8", "Gel ": "Q9", "No i": "Q4", "No s": "Q6", "Cons": "Q10"}[r["indicator"][:4]]
                    self.assertEqual(r["skipped"].split(" of ")[0], pub[(q, "Skipped", r["group"])]["k"], (q, r))

    def test_end_to_end_matches_independent_count(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "sim.csv"); S.main(src, 2000, 11)
            out = os.path.join(d, "out"); keep, ex = A.run(src, out)
            # independent recount straight from the CSV text
            k = n = 0
            for r in readcsv(src):
                if not (r["C1"] == "Y" and r["S1"] == r["S2"] == r["S3"] == "Y" and r["S4"] == "N" and r["C2"] == "Y"
                        and r["submitdate"] and not r["HP"]): continue
                q8 = [c for c, _ in A.MULTI["Q8"] if r[f"Q8[{c}]"] == "Y"]
                q9 = [c for c, _ in A.MULTI["Q9"] if r[f"Q9[{c}]"] == "Y"]
                if q8 and q9:
                    n += 1; k += bool(set(q8) & set(A.ORAL_REASONS)) and bool(set(q9) & set(A.GEL_REASONS))
            p = readcsv(os.path.join(out, "primary.csv"))[0]
            self.assertEqual((int(p["k"]), int(p["n"])), (k, n))
            lo, hi = A.wilson(k, n); self.assertEqual(p["wilson95"], f"{100*lo:.1f}% to {100*hi:.1f}%")

    def test_purge_counts_merge(self):
        with tempfile.TemporaryDirectory() as d:
            c = os.path.join(d, "counts.csv")
            with open(c, "w") as f: f.write("category,n\ndeclined_consent,7\nabandoned_partial,12\n")
            out = os.path.join(d, "out"); _, ex = A.run(write([base(Q2="A1")], d), out, c)
            self.assertEqual((ex["declined_consent"], ex["unsubmitted"]), (7, 12))

if __name__ == "__main__":
    unittest.main(verbosity=2)
