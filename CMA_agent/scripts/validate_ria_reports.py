"""Validate stored local RIA reports against the provisional generic schema."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT=Path(__file__).resolve().parents[1]
schema=json.loads((ROOT/'app/schemas/ria_generic_result.json').read_text(encoding='utf-8'))
validator=Draft202012Validator(schema)
for name,count in (('c1',6),('ria_v3',31),('multidomain_synthetic_v3',4),
                   ('c1_sebi_synthetic_v3',4)):
    report=json.loads((ROOT/'docs/verification'/f'{name}_cma_result.json').read_text(encoding='utf-8'))
    validator.validate(report)
    if len(report['obligations'])!=count or report['approval']['status']!='PENDING':
        raise AssertionError(f'{name} report content differs from expected intake size or approval gate')
    print(name, 'schema valid', len(report['obligations']), 'obligations')
