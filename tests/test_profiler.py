import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from profile_csv import InputError,profile,read_schema,validate_schema,valid_value
ROOT=Path(__file__).resolve().parents[1]

class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.schema=read_schema(ROOT/"examples/schema.json")

    def test_demo(self):
        r=profile(ROOT/"examples/items.csv",self.schema)
        self.assertEqual(r["rows"],5)
        self.assertEqual(r["rows_with_field_violations"],2)
        self.assertEqual(r["duplicate_key_groups"],1)
        self.assertEqual(r["duplicate_key_rows"],2)
        self.assertEqual(r["extra_duplicate_rows"],1)
        self.assertEqual(r["key_eligible_rows"],4)
        self.assertEqual(r["key_excluded_rows"],1)
        self.assertEqual(r["columns"]["quantity"]["required_missing"],1)
        self.assertEqual(r["columns"]["active"]["missing"],2)
        self.assertEqual(r["columns"]["active"]["required_missing"],0)
        self.assertEqual(r["columns"]["record_date"]["invalid"],1)
        self.assertEqual(r["columns"]["category"]["invalid"],1)
        self.assertNotIn("SYN-001",json.dumps(r))

    def test_value_boundaries(self):
        cases=[("integer","-42",True),("integer","1.0",False),("decimal","1.12345678",True),
               ("decimal","1.123456789",False),("decimal","1e2",False),("decimal","NaN",False),
               ("date","2024-02-29",True),("date","2026-02-29",False),("date","20260301",False),
               ("boolean","TRUE",True),("boolean","yes",False),("integer","١",False)]
        for typ,v,expected in cases:
            with self.subTest(typ=typ,v=v): self.assertEqual(valid_value(v,{"type":typ}),expected)

    def test_schema_fail_closed(self):
        samples=[None,{},{"columns":{},"unique_key":[]},
                 {"columns":{"x":{"type":"string","required":1}},"unique_key":[]},
                 {"columns":{"x":{"type":"regex","required":True}},"unique_key":[]},
                 {"columns":{"x":{"type":"enum","required":True,"values":["A","A"]}},"unique_key":[]},
                 {"columns":{"x":{"type":"string","required":True}},"unique_key":["missing"]},
                 {"columns":{"x":{"type":[],"required":True}},"unique_key":[]},
                 {"columns":{"x":{"type":"string","required":True}},"unique_key":[{}]},
                 {"columns":{"x":{"type":"string","required":True}},"unique_key":["x","x"]}]
        for s in samples:
            with self.subTest(schema=s),self.assertRaises(InputError): validate_schema(s)

    def test_duplicate_schema_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"schema.json"
            p.write_text('{"columns":{"a":{"type":"string","type":"integer","required":false}},"unique_key":[]}')
            with self.assertRaises(InputError): read_schema(p)

    def test_csv_shape(self):
        s={"columns":{"a":{"type":"string","required":True},"b":{"type":"integer","required":True}},"unique_key":["a"]}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.csv"
            for t in ("", "a,a\nx,x\n","a,b\nx\n","a,b\nx,1,2\n",'a,b\n"x,1\n'):
                with self.subTest(data=t):
                    p.write_text(t)
                    with self.assertRaises(InputError): profile(p,s)

    def test_composite_keys_and_invalid_exclusion(self):
        s={"columns":{"a":{"type":"string","required":True},"b":{"type":"integer","required":False}},"unique_key":["a","b"]}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.csv"
            p.write_text("b,a\n1,x\n1,x\n2,x\ninvalid,x\n,x\n",encoding="utf-8-sig")
            r=profile(p,s)
            self.assertEqual(r["duplicate_key_groups"],1)
            self.assertEqual(r["key_eligible_rows"],3)
            self.assertEqual(r["key_excluded_rows"],2)

    def test_empty_dataset(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.csv"
            p.write_text(",".join(self.schema["columns"])+"\n")
            self.assertEqual(profile(p,self.schema)["rows"],0)

class CLITests(unittest.TestCase):
    def run_cli(self,path,*args,schema=None):
        return subprocess.run([sys.executable,str(ROOT/"profile_csv.py"),str(path),"--schema",str(schema or ROOT/"examples/schema.json"),*args],capture_output=True,text=True)

    def test_demo_exit_and_privacy(self):
        r=self.run_cli(ROOT/"examples/items.csv")
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertNotIn("SYN-001",r.stdout)
        self.assertEqual(json.loads(r.stdout)["duplicate_key_groups"],1)

    def test_strict_rejects_violations(self):
        self.assertEqual(self.run_cli(ROOT/"examples/items.csv","--strict").returncode,1)

    def test_strict_clean_passes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.csv"
            p.write_text("item_id,quantity,unit_price,record_date,active,category\nx,1,2.50,2026-01-01,,A\n")
            self.assertEqual(self.run_cli(p,"--strict").returncode,0)

    def test_strict_empty_holds(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.csv"
            p.write_text("item_id,quantity,unit_price,record_date,active,category\n")
            self.assertEqual(self.run_cli(p,"--strict").returncode,1)

    def test_errors_no_values(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"PRIVATE_PATH.csv"
            p.write_text("PRIVATE_HEADER\nPRIVATE_VALUE\n")
            r=self.run_cli(p)
            self.assertEqual(r.returncode,2)
            self.assertEqual(r.stdout,"")
            self.assertNotIn("PRIVATE",r.stderr)

if __name__=="__main__":
    unittest.main()
