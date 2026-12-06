"""Local demo trust configuration; each process loads only its own private keys."""
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import ed25519,x25519
from app.transport import receive,seal

ROOT=Path("local_keys")


def generate():
    for actor in ("CMA","ORCHESTRATOR"):
        path=ROOT/actor
        path.mkdir(parents=True,exist_ok=True)
        for name,cls in (("sign",ed25519.Ed25519PrivateKey),("exchange",x25519.X25519PrivateKey)):
            private=path/(name+".private")
            if not private.exists():
                with private.open("xb") as f:
                    f.write(cls.generate().private_bytes_raw())
            key=cls.from_private_bytes(private.read_bytes())
            (path/(name+".public")).write_bytes(key.public_key().public_bytes_raw())


def envelope(actor,tenant,payload,*,opening=False,reserve=None):
    peer="CMA" if actor=="ORCHESTRATOR" else "ORCHESTRATOR"
    private=x25519.X25519PrivateKey.from_private_bytes((ROOT/actor/"exchange.private").read_bytes())
    public=x25519.X25519PublicKey.from_public_bytes((ROOT/peer/"exchange.public").read_bytes())
    if opening:
        verify=ed25519.Ed25519PublicKey.from_public_bytes((ROOT/peer/"sign.public").read_bytes())
        return receive(payload,actor,tenant,verify,private,public,reserve)
    signing=ed25519.Ed25519PrivateKey.from_private_bytes((ROOT/actor/"sign.private").read_bytes())
    return seal(payload,actor,peer,tenant,signing,private,public)


if __name__=="__main__":
    generate()
