"""The short test that decides whether the vision model is good enough to build on."""

import json
import time
from pathlib import Path

import httpx2

from . import extract, synth
from .invoice import differences

MIN_ITEMS_RIGHT = 7
MAX_SECONDS = 60
MIN_CONTEXT = 12_000  # about 4k for the image, 4k for the answer, and room to spare


def score(reading, truth) -> dict:
    wrong = differences(reading.invoice, truth) if reading.invoice else None
    return {
        "schema": reading.invoice is not None,
        "items": wrong is not None and not any(path.startswith("items.") for path in wrong),
        "wrong": wrong,
    }


def passes(rows: list[dict]) -> bool:
    return (
        all(r["schema"] for r in rows)
        and sum(r["items"] for r in rows) >= MIN_ITEMS_RIGHT
        and all(r["seconds"] <= MAX_SECONDS for r in rows)
    )


def loaded_model(client, model) -> dict:
    """What Ollama has in memory: exact weights, context size and GPU use. Empty elsewhere."""
    try:
        found = client.get(client.base_url.join("/api/ps")).json()["models"]
        return next(m for m in found if m["name"] == model)
    except (httpx2.HTTPError, ValueError, LookupError, TypeError, StopIteration):
        return {}


def load(client, model: str) -> dict:
    """Load the model before timing anything, and refuse a context that would cut answers off."""
    print("Loading the model...", flush=True)
    client.post("chat/completions", json={
        "model": model, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1,
    }).raise_for_status()
    loaded = loaded_model(client, model)
    if loaded.get("context_length", MIN_CONTEXT) < MIN_CONTEXT:
        raise SystemExit(f"Context is {loaded['context_length']} tokens and would cut answers off."
                         " Restart Ollama with OLLAMA_CONTEXT_LENGTH=16384.")
    return loaded


def run(client, model: str, folder: Path, name: str = "probe") -> bool:
    folder.mkdir(parents=True, exist_ok=True)
    rows, loaded = [], load(client, model)
    for i, invoice in enumerate(synth.probe_set(name)):
        pdf = synth.danfe(invoice.xml)
        (folder / f"{i:02}.pdf").write_bytes(pdf)
        reading = extract.read(client, model, pdf)
        row = {"invoice": i, "seconds": round(reading.seconds, 1), **score(reading, invoice.truth),
               "problem": reading.problem, "input_tokens": reading.input_tokens,
               "output_tokens": reading.output_tokens, "raw": reading.raw}
        rows.append(row)
        detail = row["problem"] or ", ".join(row["wrong"]) or "all fields right"
        print(f"{i:02}  {row['seconds']:5.1f} s  items {'right' if row['items'] else 'WRONG'}  {detail}",
              flush=True)
        # Saved after each invoice, so an interruption loses nothing.
        result = {"set": name, "model": model, "loaded": loaded, "max_side": extract.MAX_SIDE,
                  "finished_at": time.strftime("%Y-%m-%d %H:%M"), "passed": passes(rows), "rows": rows}
        (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    print(f"\nFollow the schema: {sum(r['schema'] for r in rows)} of {len(rows)} (needs all)")
    print(f"Items table right: {sum(r['items'] for r in rows)} of {len(rows)} (needs {MIN_ITEMS_RIGHT})")
    print(f"Slowest: {max(r['seconds'] for r in rows)} s (limit {MAX_SECONDS})")
    if loaded:
        on_gpu = loaded.get("size_vram", 0) / loaded["size"] if loaded.get("size") else 0
        print(f"Context: {loaded.get('context_length')} tokens; {on_gpu:.0%} of the model on the GPU")
    print("PASSED" if passes(rows) else "DID NOT PASS", f"- details in {folder / 'result.json'}")
    return passes(rows)
