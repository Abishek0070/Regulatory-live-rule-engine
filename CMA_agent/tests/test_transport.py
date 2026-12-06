import copy
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519,x25519
from app.transport import receive,seal


def test_secure_round_trip():
    sign=ed25519.Ed25519PrivateKey.generate()
    hub=x25519.X25519PrivateKey.generate()
    cma=x25519.X25519PrivateKey.generate()
    used=set()
    def reserve(sender,identity):
        if identity in used:
            return False
        used.add(identity)
        return True
    args=("CMA","BANK-001",sign.public_key(),cma,hub.public_key(),reserve)
    payload={"tenant_id":"BANK-001","workflow_id":"WF"}
    message=seal(payload,"ORCHESTRATOR","CMA","BANK-001",sign,hub,cma.public_key())
    changed=copy.deepcopy(message)
    changed["header"]["tenant"]="BANK-002"
    with pytest.raises(InvalidSignature):
        receive(changed,*args)
    assert receive(message,*args)==payload
    with pytest.raises(ValueError,match="Replay"):
        receive(message,*args)
