"""Local signed RIA -> mock Orchestrator -> CMA -> Orchestrator contract proof.

This uses local demo keys and a synthetic RIA fixture. It is not a live team hub.
"""
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.local_keys import envelope
from app.provenance import demo_assertion
from app.ria_input import adapt

BASE = 'http://127.0.0.1:8002'
TENANT = 'BANK-001'
ROOT = Path(__file__).resolve().parents[1]


def post(path, body):
    request = Request(BASE + path, data=json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json'}, method='POST')
    with urlopen(request, timeout=600) as response:
        return json.load(response)


def read(path):
    with urlopen(BASE + path, timeout=30) as response:
        return json.load(response)


def opened(wire):
    return envelope('ORCHESTRATOR', TENANT, wire, opening=True,
                    reserve=lambda *_: True)


def main():
    ria = json.loads((ROOT / 'data/ria_inputs/multidomain_synthetic_v3.json').read_text(encoding='utf-8'))
    task = adapt(ria, tenant=TENANT, workflow=str(uuid4()), task_id=str(uuid4()))
    body = {'tenant_id': TENANT, 'workflow_id': task['workflow_id'],
            'correlation_id': 'SIM-' + task['task_id'], 'task': task,
            'upstream_provenance': demo_assertion(task['ria_input'])}
    wire = envelope('ORCHESTRATOR', TENANT, body)
    first = opened(post('/api/v1/a2a/tasks', wire))
    if first.get('task_id') != task['task_id']:
        raise AssertionError('Task identity changed in signed response')
    audit_first = read('/api/console/integrity')
    try:
        post('/api/v1/a2a/tasks', wire)
    except HTTPError as error:
        if error.code != 403:
            raise
    else:
        raise AssertionError('Replayed envelope was accepted')
    repeated = opened(post('/api/v1/a2a/tasks', envelope('ORCHESTRATOR', TENANT, body)))
    if repeated != first:
        raise AssertionError('Fresh-envelope idempotent retry changed the result')
    audit_repeat = read('/api/console/integrity')
    if not audit_first.get('valid') or not audit_repeat.get('valid') or audit_repeat['count'] != audit_first['count']:
        raise AssertionError('Audit chain failed or duplicate execution added events')
    query = envelope('ORCHESTRATOR', TENANT,
                     {'tenant_id': TENANT, 'task_id': task['task_id'], 'workflow_id': task['workflow_id']})
    lookup = opened(post('/api/v1/a2a/lookup', query))
    if lookup['status'] != first['status'] or lookup['result'] != first:
        raise AssertionError('Authenticated task lookup disagrees with result')
    schema = json.loads((ROOT / 'app/schemas/ria_generic_result.json').read_text(encoding='utf-8'))
    Draft202012Validator(schema).validate(first)
    if [item['obligation_id'] for item in first['obligations']] != [
            item['obligation_id'] for item in ria['obligations']]:
        raise AssertionError('RIA obligation identities changed')
    if first['approval']['status'] != 'PENDING' or first['target_agent'] != 'ORCHESTRATOR':
        raise AssertionError('Approval or handoff boundary changed')
    output = ROOT / 'docs/verification/orchestrator_simulation_result.json'
    output.write_text(json.dumps(first, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'task_id': task['task_id'], 'obligations': len(first['obligations']),
                      'classifications': [item['classification'] for item in first['obligations']],
                      'replay_status': 403, 'idempotent_retry': True, 'lookup': lookup['status'],
                      'audit_valid': audit_repeat['valid'], 'approval': first['approval']['status'],
                      'output': str(output)}))


if __name__ == '__main__':
    main()
