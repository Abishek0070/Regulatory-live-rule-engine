"""Start the LiteLLM gateway locally with only its own settings from .env.

The project .env also holds the agents' DATABASE_URL, which LiteLLM would try
to use as its own database, so the gateway gets a filtered environment.

Run from the repository root with the gateway's own virtual environment:
    gateway/.venv/Scripts/python gateway/start_local.py [--port 4000]
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
GATEWAY_SETTINGS = ("LITELLM_MASTER_KEY", "OPENROUTER_RIA_KEY", "OPENROUTER_CMA_KEY", "OPENROUTER_REA_KEY")
# Names LiteLLM would read as its own configuration.
EXCLUDED = ("DATABASE_URL", "DIRECT_URL", "REDIS_URL", "REDIS_HOST")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="4000")
    parser.add_argument("--env-file", default=str(ROOT / ".env"))
    args = parser.parse_args()
    values = dotenv_values(args.env_file)
    environment = {k: v for k, v in os.environ.items() if k not in EXCLUDED}
    environment.update({k: values[k] for k in GATEWAY_SETTINGS if values.get(k)})
    if not environment.get("LITELLM_MASTER_KEY"):
        sys.exit("LITELLM_MASTER_KEY is required: the gateway would otherwise accept unauthenticated calls")
    environment["LITELLM_MODE"] = "PRODUCTION"  # do not load .env files on its own
    environment.setdefault("PYTHONIOENCODING", "utf-8")
    litellm = Path(sys.executable).with_name("litellm.exe" if os.name == "nt" else "litellm")
    command = [str(litellm), "--config", str(ROOT / "gateway" / "litellm_config.yaml"),
               "--host", "127.0.0.1", "--port", args.port]
    sys.exit(subprocess.call(command, env=environment))


if __name__ == "__main__":
    main()
