"""Prepare or open the local operator console without printing its access key."""
import argparse
import secrets
import webbrowser
from pathlib import Path

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    key=Path("local_keys/console.access")
    key.parent.mkdir(exist_ok=True)
    if not key.exists():
        with key.open("x",encoding="ascii") as f:
            f.write(secrets.token_urlsafe(48))
    if args.open:
        webbrowser.open("http://127.0.0.1:5173/#access="+key.read_text().strip())
