#!/usr/bin/env python3
"""One-off extra-file fetcher for GitHub Actions runner (shares core helpers)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import image_relay_test as core


def main():
    qpath = "lists/queue_extra.json"
    with open(qpath, "r", encoding="utf-8") as f:
        queue = json.load(f)
    print("EXTRA", len(queue), flush=True)
    infos = core.query_infos([e["file"] for e in queue])
    errors = []
    manifest = []
    for e in queue:
        m = core.fetch_one(e, infos, errors)
        if m:
            manifest.append(m)
        else:
            print("FAIL", e["file"], flush=True)
    manifest.sort(key=lambda x: x["file"].lower())
    with open(os.path.join(core.OUT, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(os.path.join(core.OUT, "errors.jsonl"), "w", encoding="utf-8") as f:
        for e in errors:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("DONE", json.dumps({"requested": len(queue), "downloaded": len(manifest),
                              "errors": len(errors)}), flush=True)


if __name__ == "__main__":
    main()
