#!/usr/bin/env python3
"""Fetch high-resolution animations and video files for the offline wiki."""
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
QUEUE = "lists/queue_anim.json"
API = "https://commons.wikimedia.org/w/api.php"
MAX_BYTES = 120 * 1024 * 1024
TRANSCODE_MAX = 60 * 1024 * 1024
WORKERS = 2
VIDEO_EXT = (".webm", ".ogv", ".ogg", ".mp4", ".m4v", ".mov")
os.makedirs(os.path.join(OUT, "files"), exist_ok=True)


def key(s):
    s = unicodedata.normalize("NFC", s).strip().replace("_", " ")
    return re.sub(r"\s+", " ", s).lower()


def http_get(url, timeout=300, tries=6):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and i + 1 < tries:
                ra = e.headers.get("Retry-After") if e.headers else None
                try:
                    w = max(2.0, float(ra))
                except (TypeError, ValueError):
                    w = 3.0 * (2 ** i)
                time.sleep(min(w, 25) + 0.5)
                continue
            raise
        except Exception as e:
            last = e
            if i + 1 < tries:
                time.sleep(2.0 * (1 + i))
                continue
            raise
    raise last


def query_infos(titles):
    infos = {}
    for i in range(0, len(titles), 20):
        batch = titles[i:i + 20]
        vid = [t for t in batch if t.lower().endswith(VIDEO_EXT)]
        img = [t for t in batch if not t.lower().endswith(VIDEO_EXT)]
        for grp, prop, pval in ((vid, "videoinfo", "url|size|mime|dimensions|derivatives"),
                                (img, "imageinfo", "url|size|mime|dimensions")):
            if not grp:
                continue
            params = {"action": "query", "titles": "|".join("File:" + t for t in grp),
                      "prop": prop, "format": "json", "formatversion": "2", "maxlag": "5"}
            if prop == "videoinfo":
                params["viprop"] = pval
            else:
                params["iiprop"] = pval
            try:
                raw, _ = http_get(API + "?" + urllib.parse.urlencode(params), 60)
                for p in json.loads(raw.decode("utf-8")).get("query", {}).get("pages", []):
                    ii = (p.get("videoinfo") or p.get("imageinfo") or [{}])[0]
                    if ii.get("url"):
                        canon = p["title"]
                        if canon.lower().startswith("file:"):
                            canon = canon[5:]
                        infos[key(canon)] = ii
            except Exception as e:
                print("INFO_ERR", i, repr(e), flush=True)
            time.sleep(0.3)
        time.sleep(0.2)
    return infos


def pick_url(entry, ii):
    explicit = entry.get("url")
    if explicit:
        return explicit, False, ii.get("size", 0), "explicit"
    if ii.get("size", 0) <= MAX_BYTES:
        return ii["url"], False, ii.get("size", 0), "original"
    # too-large video: pick highest-resolution WebM transcode under limit
    der = [d for d in (ii.get("derivatives") or [])
           if "webm" in (d.get("type") or "") and (d.get("width") or 0) > 0]
    der.sort(key=lambda d: -(d.get("width") or 0))
    for d in der:
        est = None
        # estimate size from bandwidth * duration if available
        bw = d.get("bandwidth")
        dur = ii.get("duration")
        if bw and dur:
            est = float(bw) * float(dur) / 8.0
        if est is None or est <= TRANSCODE_MAX:
            return d["src"], True, est or 0, "transcode:" + (d.get("transcodekey") or "")
    return ii["url"], False, ii.get("size", 0), "original"


def fetch_one(entry, infos, errors):
    fn = entry["file"]
    ii = infos.get(key(fn))
    if not ii:
        errors.append(["no_info", fn, ""])
        return None
    url, is_tc, est, how = pick_url(entry, ii)
    if est and est > MAX_BYTES and how == "original":
        errors.append(["too_large", fn, est])
        return None
    ext = entry.get("ext") or (os.path.splitext(fn)[1].lower() or ".bin")
    if is_tc:
        ext = ".webm"
    h = hashlib.md5(fn.encode("utf-8")).hexdigest()
    rel = "files/%s%s" % (h, ext)
    dest = os.path.join(OUT, rel)
    try:
        raw, _ = http_get(url, 300)
        with open(dest, "wb") as f:
            f.write(raw)
        m = {"file": fn, "path": rel, "url": url,
             "size": len(raw), "width": ii.get("width"),
             "height": ii.get("height"), "mime": "video/webm" if is_tc else ii.get("mime"),
             "sha256": hashlib.sha256(raw).hexdigest(),
             "source_page": entry.get("source_page", ""),
             "lang": entry.get("lang", ""),
             "duration": ii.get("duration"),
             "source": how}
        if entry.get("hd_for"):
            m["hd_for"] = entry["hd_for"]
        return m
    except Exception as e:
        errors.append(["download", fn, repr(e)])
        return None


def main():
    spec = os.environ.get("MAX_FILES", "ANIM:0:50")
    body = spec.split(":", 1)[1]
    parts = body.split(":")
    start, end = int(parts[0]), int(parts[1])
    with open(QUEUE, "r", encoding="utf-8") as f:
        queue = json.load(f)
    chunk = queue[start:end]
    print("ANIM_BATCH", start, end, "of", len(queue), "chunk", len(chunk), flush=True)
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
            if idx % 10 == 0:
                print("PROGRESS", idx, "ok", len(manifest), "err", len(errors), flush=True)
    manifest.sort(key=lambda x: x["file"].lower())
    with open(os.path.join(OUT, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(os.path.join(OUT, "errors.jsonl"), "w", encoding="utf-8") as f:
        for e in errors:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    summary = {"mode": "ANIM", "start": start, "end": end, "queue_total": len(queue),
               "requested": len(chunk), "downloaded": len(manifest),
               "bytes": sum(m["size"] for m in manifest), "errors": len(errors)}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
