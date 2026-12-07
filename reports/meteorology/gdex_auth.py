"""Load the GDEX credential for authenticated Phase 2C acquisition."""
import os
from pathlib import Path



def load_gdex_token():
    key = "GDEX_API_TOKEN"
    token = os.environ.get(key)
    if not token:
        from dotenv import dotenv_values

        env_file = Path(__file__).resolve().parents[2] / ".env"
        token = dotenv_values(env_file, encoding="utf-8-sig", interpolate=False).get(key)
    if not token or not token.strip():
        raise RuntimeError("Set GDEX_API_TOKEN in the project .env before acquisition.")
    os.environ[key] = token.strip()
    return os.environ[key]
