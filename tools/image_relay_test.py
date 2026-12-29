import json, os, re, time, hashlib, urllib.parse, urllib.request
UA = "WikiImageRelay/1.0 (academic teaching mirror; contact: gujy@school.edu.cn)"
OUT = "image_test"
os.makedirs(os.path.join(OUT, "files"), exist_ok=True)
probe = {"endpoints": {}, "pages": {}, "errors": []}

def http_get(url, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")

for name, url in [
    ("commons_api", "https://commons.wikimedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("upload_original", "https://upload.wikimedia.org/wikipedia/commons/4/47/PNG_transparency_demonstration_1.png"),
]:
    try:
        data, ct = http_get(url, 25)
        probe["endpoints"][name] = {"ok": True, "bytes": len(data), "ctype": ct}
    except Exception as e:
        probe["endpoints"][name] = {"ok": False, "error": repr(e)}
print("PROBE", json.dumps(probe["endpoints"]), flush=True)

PAGES = [
    ("en", "DNA repair"), ("en", "Molecular biology"), ("en", "Cas9"),
    ("en", "Cell biology"), ("en", "Apoptosis"), ("zh", "分子生物学"),
    ("zh", "DNA修复"), ("zh", "细胞生物学"),
]
seen = {}
for lang, title in PAGES:
    api = "https://%s.wikipedia.org/w/api.php" % lang
    params = {"action": "query", "prop": "revisions", "rvprop": "content",
              "rvslots": "main", "titles": title, "format": "json", "formatversion": "2"}
    try:
        raw, _ = http_get(api + "?" + urllib.parse.urlencode(params))
        d = json.loads(raw.decode("utf-8"))
        wt = d["query"]["pages"][0]["revisions"][0]["slots"]["main"]["content"]
        refs = re.findall(r"\[\[(?:File|Image):([^\]|\n]+)", wt, re.I)
        probe["pages"][title] = len(refs)
        for r in refs:
            r = r.strip().replace("_", " ")
            if r.lower().endswith((".jpg", ".jpeg", ".png", ".svg", ".gif", ".webp")):
                seen.setdefault(r, (lang, title))
    except Exception as e:
        probe["errors"].append(["page", title, repr(e)])

titles = list(seen.keys())[:int(os.environ.get("MAX_FILES", "15"))]
infos = {}
for i in range(0, len(titles), 20):
    batch = titles[i:i + 20]
    params = {"action": "query", "titles": "|".join("File:" + t for t in batch),
              "prop": "imageinfo", "iiprop": "url|size|mime",
              "format": "json", "formatversion": "2"}
    try:
        raw, _ = http_get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
        for p in json.loads(raw.decode("utf-8")).get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            if ii.get("url"):
                infos[p["title"][5:]] = ii
    except Exception as e:
        probe["errors"].append(["imageinfo", i, repr(e)])
    time.sleep(0.3)

manifest = []
for fn in titles:
    ii = infos.get(fn)
    if not ii:
        probe["errors"].append(["no_info", fn, ""])
        continue
    if ii.get("size", 0) > 40 * 1024 * 1024:
        probe["errors"].append(["too_large", fn, ii.get("size")])
        continue
    ext = os.path.splitext(fn)[1].lower() or ".bin"
    h = hashlib.md5(fn.encode("utf-8")).hexdigest()
    rel = "files/%s%s" % (h, ext)
    dest = os.path.join(OUT, rel)
    try:
        raw, ct = http_get(ii["url"], 120)
        with open(dest, "wb") as f:
            f.write(raw)
        manifest.append({"file": fn, "path": rel, "url": ii["url"],
                         "size": len(raw), "width": ii.get("width"), "height": ii.get("height"),
                         "mime": ii.get("mime"), "sha256": hashlib.sha256(raw).hexdigest(),
                         "source_page": seen[fn][1], "lang": seen[fn][0]})
        print("OK", fn, len(raw), flush=True)
    except Exception as e:
        probe["errors"].append(["download", fn, repr(e)])
    time.sleep(0.2)

with open(os.path.join(OUT, "manifest.jsonl"), "w", encoding="utf-8") as f:
    for m in manifest:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")
probe["downloaded"] = len(manifest)
probe["bytes"] = sum(m["size"] for m in manifest)
with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
    json.dump(probe, f, ensure_ascii=False, indent=1)
print("DONE", len(manifest), probe["bytes"], flush=True)
