#!/usr/bin/env python3
"""Batch Commons original-image fetcher for GitHub Actions runner."""
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

UA = "WikiImageRelay/1.0 (academic teaching mirror; contact: gujy@school.edu.cn)"
OUT = "image_test"
QUEUE = "lists/queue_full.json"
API = "https://commons.wikimedia.org/w/api.php"
MAX_BYTES = 60 * 1024 * 1024
WORKERS = 3
os.makedirs(os.path.join(OUT, "files"), exist_ok=True)


def key(s):
    s = unicodedata.normalize("NFC", s).strip().replace("_", " ")
    return re.sub(r"\s+", " ", s).lower()


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def http_get(url, timeout=90, tries=5):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < tries:
                ra = e.headers.get("Retry-After") if e.headers else None
                try:
                    wait = max(2.0, float(ra))
                except (TypeError, ValueError):
                    wait = 2.0 * (2 ** attempt)
                time.sleep(min(wait, 20) + 0.5)
                continue
            raise
        except Exception as e:
            last = e
            if attempt + 1 < tries:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise
    raise last


def query_infos(titles):
    infos = {}
    for i in range(0, len(titles), 20):
        batch = titles[i:i + 20]
        params = {"action": "query", "titles": "|".join("File:" + t for t in batch),
                  "prop": "imageinfo", "iiprop": "url|size|mime",
                  "format": "json", "formatversion": "2"}
        url = API + "?" + urllib.parse.urlencode(params)
        try:
            raw, _ = http_get(url, 45)
            for p in json.loads(raw.decode("utf-8")).get("query", {}).get("pages", []):
                ii = (p.get("imageinfo") or [{}])[0]
                if ii.get("url"):
                    canon = p["title"]
                    if canon.lower().startswith("file:"):
                        canon = canon[5:]
                    infos[key(canon)] = ii
        except Exception as e:
            print("INFO_ERR", i, repr(e), flush=True)
        time.sleep(0.25)
    return infos


def fetch_one(entry, infos, errors):
    fn = entry["file"]
    ii = infos.get(key(fn))
    if not ii:
        ii = infos.get(key(cap(fn)))
    if not ii:
        errors.append(["no_info", fn, ""])
        return None
    if ii.get("size", 0) > MAX_BYTES:
        errors.append(["too_large", fn, ii.get("size")])
        return None
    ext = os.path.splitext(fn)[1].lower() or ".bin"
    h = hashlib.md5(fn.encode("utf-8")).hexdigest()
    rel = "files/%s%s" % (h, ext)
    dest = os.path.join(OUT, rel)
    try:
        raw, _ = http_get(ii["url"], 120)
        with open(dest, "wb") as f:
            f.write(raw)
        return {"file": fn, "path": rel, "url": ii["url"],
                "size": len(raw), "width": ii.get("width"),
                "height": ii.get("height"), "mime": ii.get("mime"),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "source_page": entry.get("source_page", ""),
                "lang": entry.get("lang", "")}
    except Exception as e:
        errors.append(["download", fn, repr(e)])
        return None


def main():
    mode = os.environ.get("MAX_FILES", "").strip()
    if mode == "DISCOVER":
        import anim_discover
        anim_discover.main()
        return
    if mode.startswith("VERIFY:"):
        import anim_verify
        anim_verify.main()
        return
    if mode.startswith("THUMBS:"):
        import anim_thumbs
        anim_thumbs.main()
        return
    if mode.startswith("SURVEY:"):
        import anim_survey
        anim_survey.main()
        return
    if mode.startswith("SURVEY2:"):
        import anim_survey2
        anim_survey2.main()
        return
    if mode.startswith("EXTRA:"):
        import patch_fetch
        patch_fetch.main()
        return
    if mode.startswith("ANIM:"):
        import anim_fetch
        anim_fetch.main()
        return
    spec = os.environ.get("MAX_FILES", "0:600").strip()
    if spec.isdigit():
        start, end = 0, int(spec)
    else:
        parts = spec.split(":")
        start, end = int(parts[0]), int(parts[1])
    with open(QUEUE, "r", encoding="utf-8") as f:
        queue = json.load(f)
    chunk = queue[start:end]
    print("BATCH", start, end, "of", len(queue), "chunk", len(chunk), flush=True)
    infos = query_infos([e["file"] for e in chunk])
    print("INFOS", len(infos), flush=True)
    errors = []
    manifest = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(fetch_one, e, infos, errors) for e in chunk]
        for idx, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            m = fut.result()
            if m:
                manifest.append(m)
            if idx % 100 == 0:
                print("PROGRESS", idx, "ok", len(manifest), "err", len(errors), flush=True)
    manifest.sort(key=lambda x: x["file"].lower())
    with open(os.path.join(OUT, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(os.path.join(OUT, "errors.jsonl"), "w", encoding="utf-8") as f:
        for e in errors:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    summary = {"start": start, "end": end, "queue_total": len(queue),
               "requested": len(chunk), "downloaded": len(manifest),
               "bytes": sum(m["size"] for m in manifest), "errors": len(errors)}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
