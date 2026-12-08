"""One-shot check that the Foundry endpoint + key + deployment work.

Run:  python3 smoke_llm.py

Uses only the stdlib, so it works before we install langchain/openai.
Reads the 3 values from .env next to this file.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def load_env(path: Path) -> None:
    """Tiny .env loader (no python-dotenv dependency)."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env(Path(__file__).with_name(".env"))

base = os.environ.get("AZURE_OPENAI_BASE_URL", "").rstrip("/")
key = os.environ.get("AZURE_OPENAI_API_KEY", "")
model = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "")

missing = [
    name
    for name, value in [
        ("AZURE_OPENAI_BASE_URL", base),
        ("AZURE_OPENAI_API_KEY", key),
        ("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", model),
    ]
    if not value
]
if missing:
    print("Missing in .env:", ", ".join(missing))
    sys.exit(1)

print("endpoint :", base)
print("model    :", model)
print("key      :", key[:4] + "..." + key[-4:] if len(key) > 8 else "(set)")

url = base + "/chat/completions"
body = json.dumps(
    {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
    }
).encode("utf-8")


def call(headers):
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


# v1 surface: the OpenAI SDK sends the key as a Bearer token.
status, text = call(
    {"Content-Type": "application/json", "Authorization": "Bearer " + key}
)

# Some Azure resources also accept the classic api-key header; try it on 401.
if status == 401:
    print("Bearer auth got 401, retrying with api-key header...")
    status, text = call({"Content-Type": "application/json", "api-key": key})

print("HTTP", status)
try:
    payload = json.loads(text)
except json.JSONDecodeError:
    print(text[:800])
    sys.exit(1)

if status >= 400:
    err = payload.get("error", {})
    print("ERROR:", err.get("code"), "-", err.get("message"))
    if "DeploymentNotFound" in text or "deployment" in text.lower():
        print("\nHint: AZURE_OPENAI_CHAT_DEPLOYMENT_NAME must be the DEPLOYMENT name,")
        print("      not necessarily the model name. Check the Foundry Deployments page.")
    sys.exit(1)

try:
    answer = payload["choices"][0]["message"]["content"]
except (KeyError, IndexError):
    print(json.dumps(payload, indent=2)[:800])
    sys.exit(1)

print("\nANSWER:", repr(answer.strip()))
print("\nOK - endpoint, key and deployment all work.")
