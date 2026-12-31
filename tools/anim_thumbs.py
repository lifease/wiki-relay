#!/usr/bin/env python3
"""Download small thumbnails for visual verification of shortlisted animations."""
import concurrent.futures
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = "WikiImageRelay/1.0 (academic teaching mirror; contact: gujy@school.edu.cn)"
OUT = "image_test"
os.makedirs(os.path.join(OUT, "thumbs"), exist_ok=True)


def http_get(url, timeout=60, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and i + 1 < tries:
                time.sleep(min(3 * (i + 1), 15))
                continue
            raise
        except Exception as e:
            last = e
            if i + 1 < tries:
                time.sleep(2 * (i + 1))
                continue
            raise
    raise last


def api(params):
    params = dict(params)
    params.update({"action": "query", "format": "json", "formatversion": "2"})
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    t0 = time.time()
    items = json.load(open("tools/thumb_list.json", "r", encoding="utf-8"))
    print("THUMB_ITEMS", len(items), flush=True)
    # fill missing thumburls in small batches
    need = [x["file"] for x in items if not x.get("thumburl")]
    if need:
        got = {}
        for i in range(0, len(need), 20):
            b = need[i:i + 20]
            try:
                d = api({"titles": "|".join("File:" + t for t in b), "prop": "imageinfo",
                         "iiprop": "url", "iiurlwidth": "240"})
                for pg in (d.get("query") or {}).get("pages") or []:
                    ii = (pg.get("imageinfo") or [{}])[0]
                    fn = pg.get("title", "")
                    fn = fn[5:] if fn.lower().startswith("file:") else fn
                    got[fn.lower()] = ii.get("thumburl") or ""
            except Exception as e:
                print("INFO_ERR", repr(e)[:120], flush=True)
            time.sleep(0.15)
        for x in items:
            if not x.get("thumburl"):
                x["thumburl"] = got.get(x["file"].lower(), "")

    def work(idx, x):
        url = x.get("thumburl") or ""
        if not url:
            return {"file": x["file"], "path": "", "ok": False, "error": "no_thumburl"}
        ext = os.path.splitext(url.split("?")[0])[1].lower() or ".jpg"
        if ext in (".jpeg", ".jpe"):
            ext = ".jpg"
        rel = "thumbs/%04d%s" % (idx, ext)
        dest = os.path.join(OUT, rel)
        try:
            raw, _ = http_get(url, 60)
            with open(dest, "wb") as f:
                f.write(raw)
            return {"file": x["file"], "path": rel, "ok": True, "bytes": len(raw)}
        except Exception as e:
            return {"file": x["file"], "path": "", "ok": False, "error": repr(e)[:160]}

    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(work, i, x) for i, x in enumerate(items)]
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            out.append(fut.result())
            if i % 50 == 0:
                print("PROGRESS", i, sum(1 for r in out if r["ok"]), round(time.time() - t0), flush=True)
            time.sleep(0.05)
    by_file = {r["file"]: r for r in out}
    ordered = [by_file[x["file"]] for x in items]
    with open(os.path.join(OUT, "thumbs.json"), "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False)
    stats = {"requested": len(items), "ok": sum(1 for r in ordered if r["ok"]),
             "bytes": sum(r.get("bytes", 0) for r in ordered if r["ok"])}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(stats), round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
