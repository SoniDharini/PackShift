"""Temporary diagnostic. Prints timings, token use and rate-limit headers. Never prints the key."""
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), override=False)
from groq import Groq

model = sys.argv[1]
effort = sys.argv[2]
tokens = int(sys.argv[3])
client = Groq(api_key=os.environ["GROQ_API_KEY"], timeout=60, max_retries=0)
payload = {
    "name": "Paperback book", "category": "Books",
    "dimensions_mm": {"length": 196, "width": 136, "height": 26}, "weight_g": 250,
    "fragility": "low", "quantity": 1000, "current_material": "Virgin plastic mailer", "market": "India",
}
prompt = (
    "You are PackShift's packaging optimization assistant. Use live browser search. "
    "Research up to three suitable packaging options and current Indian prices for the product. "
    "End with one JSON object with the key material_candidates; each item has material_name, price_inr, price_unit, pack_quantity, source_url, evidence, suitability."
)
started = time.time()
try:
    raw = client.chat.completions.with_raw_response.create(
        model=model,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": json.dumps(payload)}],
        tools=[{"type": "browser_search"}], tool_choice="required",
        reasoning_effort=effort, max_completion_tokens=tokens, stream=False,
    )
except Exception as exc:
    headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
    print("error", type(exc).__name__, "status", getattr(exc, "status_code", None), "seconds", round(time.time() - started, 1))
    print("retry-after", headers.get("retry-after"))
    for name in headers:
        if name.lower().startswith("x-ratelimit"):
            print(name, headers[name])
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        print("message", str((body.get("error") or {}).get("message"))[:300])
    sys.exit(0)
print("ok model", model, "effort", effort, "seconds", round(time.time() - started, 1))
for name in raw.headers:
    if name.lower().startswith("x-ratelimit") or name.lower() == "retry-after":
        print(name, raw.headers[name])
response = raw.parse()
usage = response.usage
print("usage prompt", usage.prompt_tokens, "completion", usage.completion_tokens, "total", usage.total_tokens)
message = response.choices[0].message
print("finish", response.choices[0].finish_reason, "content chars", len(message.content or ""), "has_json", "material_candidates" in (message.content or ""))
tools = message.executed_tools or []
print("executed tools", len(tools))
for tool in tools:
    results = (tool.search_results.results if tool.search_results and tool.search_results.results else [])
    browser = tool.browser_results or []
    print(" tool", tool.type, "args", (tool.arguments or "")[:90].replace("\n", " "), "output chars", len(tool.output or ""), "search results", len(results), "browser results", len(browser))
    for item in results[:4]:
        print("   result", (item.url or "")[:90], "content chars", len(item.content or ""))
    for item in browser[:4]:
        print("   page", (item.url or "")[:90], "content chars", len(item.content or ""))
    if tool.output:
        print("   output sample", tool.output[:400].replace("\n", " | "))
print("content tail", (message.content or "")[-700:].replace("\n", " | "))
