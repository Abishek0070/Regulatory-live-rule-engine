from app.kb import checksum
from app.provenance import assess_provenance, demo_assertion


def test_only_verified_orchestrator_envelope_can_carry_ria_assertion():
    from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
    from cryptography.exceptions import InvalidSignature
    from app.transport import seal, receive
    from copy import deepcopy
    ria={'job_id':'job','obligations':[{'obligation_id':'one'}]}
    claim={'mode':'RIA_VERIFIED','source_agent':'RIA','verification_status':'VERIFIED',
           'ria_artifact_sha256':checksum(ria),'ria_job_id':'job'}
    signing=ed25519.Ed25519PrivateKey.generate()
    hub=x25519.X25519PrivateKey.generate()
    cma=x25519.X25519PrivateKey.generate()
    wire=seal({'tenant_id':'BANK-001','ria':ria,'upstream_provenance':claim},
              'ORCHESTRATOR','CMA','BANK-001',signing,hub,cma.public_key())
    tampered=deepcopy(wire)
    tampered['header']['tenant']='BANK-002'
    with __import__('pytest').raises(InvalidSignature):
        receive(tampered,'CMA','BANK-001',signing.public_key(),cma,hub.public_key(),
                lambda *_: True)
    body=receive(wire,'CMA','BANK-001',signing.public_key(),cma,hub.public_key(),
                 lambda *_: True)
    assert assess_provenance(body['upstream_provenance'],body['ria'])==('RIA_VERIFIED',[])


def test_demo_marker_is_server_scoped_and_never_ria_verification(monkeypatch):
    ria={'job_id':'job','obligations':[]}
    marker=demo_assertion(ria)
    assert marker['verification_status']=='NOT_ASSERTED'
    monkeypatch.setenv('CMA_MODE','local-secure')
    monkeypatch.setenv('CMA_CONSOLE_MODE','loopback-demo')
    assert assess_provenance(marker,ria)==('LOCAL_DEMO',[])
    monkeypatch.delenv('CMA_CONSOLE_MODE')
    assert assess_provenance(marker,ria)[1]==['LOCAL_DEMO_PROVENANCE_DENIED']


def test_ria_assertion_is_bound_to_exact_artifact():
    ria={'job_id':'job','obligations':[]}
    claim={'mode':'RIA_VERIFIED','source_agent':'RIA','verification_status':'VERIFIED',
           'ria_artifact_sha256':checksum(ria),'ria_job_id':'job'}
    assert assess_provenance(claim,ria)==('RIA_VERIFIED',[])
    assert assess_provenance(claim,{**ria,'obligations':[{'obligation_id':'changed'}]})[1]==[
        'UPSTREAM_RIA_PROVENANCE_MISMATCH']
    assert assess_provenance(None,ria)[1]==['UPSTREAM_RIA_PROVENANCE_MISSING']
