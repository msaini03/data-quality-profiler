"""Offline CSV quality profiler. Reports aggregate counts, not record values."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
from datetime import date
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 10 * 1024 * 1024
MAX_SCHEMA_BYTES = 64 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 128
MAX_CELL = 16_384
COLUMN = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")
INTEGER = re.compile(r"[+-]?[0-9]{1,18}\Z")
DECIMAL = re.compile(r"[+-]?[0-9]{1,18}(?:\.[0-9]{1,8})?\Z")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
TYPES = {"string", "integer", "decimal", "date", "boolean", "enum"}

class InputError(ValueError):
    """Errors never include input values or file names."""

def _unique_pairs(pairs):
    d = {}
    for k,v in pairs:
        if k in d:
            raise InputError("schema contains a duplicate key")
        d[k]=v
    return d

def read_schema(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX_SCHEMA_BYTES:
            raise InputError("schema exceeds size limit")
        schema = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise InputError("schema cannot be read as valid JSON") from None
    return validate_schema(schema)

def validate_schema(schema: dict) -> dict:
    if not isinstance(schema,dict) or set(schema) != {"columns","unique_key"}:
        raise InputError("schema must contain columns and unique_key")
    columns=schema["columns"]
    if not isinstance(columns,dict) or not 1 <= len(columns) <= MAX_COLUMNS:
        raise InputError("invalid schema column count")
    for name, rules in columns.items():
        if not isinstance(name,str) or not COLUMN.fullmatch(name) or not isinstance(rules,dict):
            raise InputError("invalid column definition")
        if set(rules)-{"type","required","values"} or not {"type","required"} <= set(rules):
            raise InputError("invalid column rule keys")
        typ=rules["type"]
        if not isinstance(typ,str) or typ not in TYPES or type(rules["required"]) is not bool:
            raise InputError("invalid column rule type or required flag")
        if typ=="enum":
            choices=rules.get("values")
            if not isinstance(choices,list) or not 1<=len(choices)<=100 or any(
                not isinstance(v,str) or not v or len(v)>256 or v!=v.strip() for v in choices
            ) or len(set(choices))!=len(choices):
                raise InputError("invalid enum choices")
        elif "values" in rules:
            raise InputError("only enum rules can contain values")
    unique=schema["unique_key"]
    if not isinstance(unique,list) or len(unique)>len(columns) or any(not isinstance(k,str) or k not in columns for k in unique) or len(set(unique)) != len(unique):
        raise InputError("invalid unique_key definition")
    return schema

def valid_value(value: str, rules: dict) -> bool:
    typ=rules["type"]
    if typ=="string": return True
    if typ=="integer": return INTEGER.fullmatch(value) is not None
    if typ=="decimal": return DECIMAL.fullmatch(value) is not None
    if typ=="boolean": return value.lower() in {"true","false"}
    if typ=="enum": return value in rules["values"]
    if typ=="date":
        if not DATE.fullmatch(value): return False
        try: date.fromisoformat(value); return True
        except ValueError: return False
    return False

def profile(path: Path, schema: dict) -> dict:
    schema=validate_schema(schema)
    columns=schema["columns"]
    stats={k:{"missing":0,"required_missing":0,"invalid":0,"valid_present":0} for k in columns}
    keys=Counter()
    total=bad=key_excluded=0
    try:
        if path.stat().st_size > MAX_BYTES: raise InputError("input exceeds size limit")
        with path.open(encoding="utf-8-sig",newline="") as f:
            reader=csv.DictReader(f,strict=True)
            names=reader.fieldnames
            if names is None or len(names)!=len(columns) or set(names)!=set(columns):
                raise InputError("CSV header must match schema columns exactly once")
            for row in reader:
                if total>=MAX_ROWS: raise InputError("input exceeds row limit")
                total+=1
                if None in row or any(v is None for v in row.values()):
                    raise InputError(f"malformed CSV record {total+1}")
                values={k:v.strip() for k,v in row.items()}
                if any(len(v)>MAX_CELL for v in values.values()):
                    raise InputError(f"field exceeds limit in record {total+1}")
                invalid=set()
                row_bad=False
                for k,rules in columns.items():
                    v=values[k]
                    if not v:
                        stats[k]["missing"]+=1
                        if rules["required"]:
                            stats[k]["required_missing"]+=1
                            row_bad=True
                        invalid.add(k)
                    elif not valid_value(v,rules):
                        stats[k]["invalid"]+=1
                        invalid.add(k)
                        row_bad=True
                    else:
                        stats[k]["valid_present"]+=1
                bad+=row_bad
                if schema["unique_key"]:
                    if any(k in invalid for k in schema["unique_key"]):
                        key_excluded+=1
                    else:
                        keys[tuple(values[k] for k in schema["unique_key"])]+=1
    except (OSError, UnicodeError, csv.Error):
        raise InputError("input cannot be read as valid UTF-8 CSV") from None
    repeated=[n for n in keys.values() if n>1]
    return {
        "rows":total, "rows_with_field_violations":bad,
        "columns":stats, "unique_key_enabled":bool(schema["unique_key"]),
        "key_eligible_rows":sum(keys.values()), "key_excluded_rows":key_excluded,
        "duplicate_key_groups":len(repeated), "duplicate_key_rows":sum(repeated),
        "extra_duplicate_rows":sum(n-1 for n in repeated),
        "raw_record_values_emitted":False,
    }

def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file",type=Path)
    parser.add_argument("--schema",type=Path,required=True)
    parser.add_argument("--strict",action="store_true",help="Exit 1 for field/duplicate/key violations or empty datasets")
    args=parser.parse_args(argv)
    try: result=profile(args.csv_file, read_schema(args.schema))
    except InputError as exc:
        print(f"Input error: {exc}",file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2,sort_keys=True))
    violations = (not result["rows"] or result["rows_with_field_violations"] > 0
                  or result["duplicate_key_groups"] > 0 or result["key_excluded_rows"] > 0)
    return int(args.strict and violations)

if __name__=="__main__":
    raise SystemExit(main())
