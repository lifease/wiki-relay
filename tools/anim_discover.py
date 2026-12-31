#!/usr/bin/env python3
"""Discovery job: video refs + high-resolution animation candidates on Commons."""
import collections
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = "WikiImageRelay/1.0 (academic teaching mirror; contact: gujy@school.edu.cn)"
OUT = "image_test"
os.makedirs(OUT, exist_ok=True)


def api(params, tries=5):
    params = dict(params)
    params.update({"action": "query", "format": "json", "formatversion": "2", "maxlag": "5"})
    url = API + "?" + urllib.parse.urlencode(params)
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and i + 1 < tries:
                ra = e.headers.get("Retry-After") if e.headers else None
                try:
                    w = max(2.0, float(ra))
                except (TypeError, ValueError):
                    w = 2.0 * (2 ** i)
                time.sleep(min(w, 20) + 0.5)
                continue
            raise
        except Exception as e:
            last = e
            if i + 1 < tries:
                time.sleep(1.5 * (2 ** i))
                continue
            raise
    raise last


def batches(seq, n=50):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def title_of(p):
    t = p.get("title", "")
    return t[5:] if t.lower().startswith("file:") else t


def query_video(titles):
    out = {}
    for b in batches(titles, 25):
        d = api({"titles": "|".join("File:" + t for t in b),
                 "prop": "videoinfo",
                 "viprop": "url|size|mime|dimensions|derivatives|metadata"})
        for p in d.get("query", {}).get("pages", []):
            vi = (p.get("videoinfo") or [{}])[0]
            if vi.get("url"):
                out[title_of(p).lower()] = {
                    "file": title_of(p),
                    "url": vi["url"],
                    "size": vi.get("size", 0),
                    "width": vi.get("width", 0),
                    "height": vi.get("height", 0),
                    "mime": vi.get("mime", ""),
                    "duration": vi.get("duration", 0),
                    "derivatives": [{"src": x.get("src"), "type": x.get("type"),
                                     "width": x.get("width"), "height": x.get("height"),
                                     "key": x.get("transcodekey")}
                                    for x in (vi.get("derivatives") or [])],
                }
        time.sleep(0.2)
    return out


def query_image(titles):
    out = {}
    for b in batches(titles, 50):
        d = api({"titles": "|".join("File:" + t for t in b),
                 "prop": "imageinfo",
                 "iiprop": "url|size|mime|metadata"})
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            if ii.get("url"):
                out[title_of(p).lower()] = {
                    "file": title_of(p), "url": ii["url"],
                    "size": ii.get("size", 0),
                    "width": ii.get("width", 0), "height": ii.get("height", 0),
                    "mime": ii.get("mime", ""),
                }
        time.sleep(0.2)
    return out


def query_categories(titles):
    cats = {}
    for b in batches(titles, 50):
        d = api({"titles": "|".join("File:" + t for t in b),
                 "prop": "categories", "cllimit": "50", "clnamespace": "14"})
        for p in d.get("query", {}).get("pages", []):
            cats[title_of(p).lower()] = [c["title"] for c in (p.get("categories") or [])]
        time.sleep(0.2)
    return cats


def search_titles(query, limit=50):
    out = []
    cont = {}
    for _ in range(2):
        p = {"generator": "search", "gsrsearch": query, "gsrnamespace": "6",
             "gsrlimit": str(limit), "prop": "info"}
        p.update(cont)
        d = api(p)
        for pg in (d.get("query", {}).get("pages") or []):
            out.append(title_of(pg))
        if "continue" not in d:
            break
        cont = d["continue"]
        time.sleep(0.2)
    return out


def main():
    t0 = time.time()
    qv = json.load(open("lists/queue_video.json", encoding="utf-8"))
    qf = json.load(open("lists/queue_full.json", encoding="utf-8"))
    existing = set(x["file"].lower() for x in qf)
    gifs = sorted(set(x["file"] for x in qf if x["file"].lower().endswith((".gif", ".apng"))))
    videos = sorted(set(x["file"] for x in qv))
    print("DISCOVER videos", len(videos), "gifs", len(gifs), flush=True)

    vinfo = query_video(videos)
    print("VIDEO_INFO", len(vinfo), round(time.time() - t0), flush=True)
    ginfo = query_image(gifs)
    print("GIF_INFO", len(ginfo), round(time.time() - t0), flush=True)
    gcats = query_categories(gifs)
    print("GIF_CATS", len(gcats), round(time.time() - t0), flush=True)

    # aggregate animation categories from our own GIFs
    cc = collections.Counter()
    for cl in gcats.values():
        for c in set(cl):
            cc[c] += 1
    skip = re.compile(r"(?i)(animated gif files|gif files|files by|uploaded by|wikipedia|wikimedia|"
                      r"media needing|files with|cc-|licensed|public domain|own work|self\||"
                      r"images from|photographs|from wikimedia|insource|stub|pages with|"
                      r"files uploaded|original upload|unknown source|no license|possibly copyrighted|"
                      r"non-free|fair use|missing|articles|redirects)")
    topcats = [(c, n) for c, n in cc.most_common(120)
               if n >= 2 and not skip.search(c)][:45]
    print("TOP_CATS", len(topcats), topcats[:15], flush=True)

    # curated biological animation searches (high-res GIF / video)
    queries = [
        "filetype:video protein synthesis animation",
        "filetype:video ribosome translation animation",
        "filetype:video DNA replication animation",
        "filetype:video transcription animation",
        "filetype:video mitosis meiosis animation",
        "filetype:video photosynthesis animation",
        "filetype:video protein folding animation",
        "filetype:video enzyme catalysis animation",
        "filetype:video signal transduction animation",
        "filetype:video apoptosis animation",
        "filetype:video cell membrane transport animation",
        "filetype:video molecular biology animation",
        "filetype:bitmap intitle:animation (translation OR ribosome OR transcription OR replication)",
        "filetype:bitmap intitle:animation (protein OR enzyme OR DNA OR RNA)",
        "deepcategory:\"Animations of biology\"",
    ]
    found = set()
    for q in queries:
        try:
            for t in search_titles(q, 50):
                found.add(t)
        except Exception as e:
            print("SEARCH_ERR", q, repr(e), flush=True)
        time.sleep(0.3)
    print("SEARCH_FOUND", len(found), round(time.time() - t0), flush=True)

    # category members
    cat_members = {}
    for c, n in topcats:
        try:
            d = api({"list": "categorymembers", "cmtitle": c, "cmtype": "file", "cmlimit": "500"})
            mem = [m["title"][5:] for m in (d.get("query", {}).get("categorymembers") or [])
                   if m["title"].lower().startswith("file:")]
            cat_members[c] = mem
            for t in mem:
                found.add(t)
        except Exception as e:
            print("CAT_ERR", c, repr(e), flush=True)
        time.sleep(0.15)
    print("CAT_MEMBERS", len(cat_members), "union", len(found), round(time.time() - t0), flush=True)

    anim_ext = (".gif", ".apng", ".webm", ".ogv", ".ogg", ".mp4")
    new_cand = sorted(set(t for t in found
                          if t.lower().endswith(anim_ext) and t.lower() not in existing
                          and t.lower() not in ginfo and t.lower() not in vinfo))
    print("NEW_CAND", len(new_cand), flush=True)
    # cap to keep job bounded
    new_cand = new_cand[:2000]
    cand_img = [t for t in new_cand if t.lower().endswith((".gif", ".apng"))]
    cand_vid = [t for t in new_cand if not t.lower().endswith((".gif", ".apng"))]
    cinfo = query_image(cand_img)
    cinfo.update(query_video(cand_vid))
    print("CAND_INFO", len(cinfo), round(time.time() - t0), flush=True)

    res = {
        "video_refs": qv,
        "video_info": vinfo,
        "gif_info": ginfo,
        "gif_categories": gcats,
        "top_cats": topcats,
        "cat_members": cat_members,
        "cand_info": cinfo,
        "queries": queries,
    }
    with open(os.path.join(OUT, "discovery.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    probe = {"mode": "DISCOVER", "seconds": round(time.time() - t0, 1),
             "video_refs": len(qv), "video_info": len(vinfo), "gif_info": len(ginfo),
             "top_cats": len(topcats), "cand_info": len(cinfo),
             "bytes": os.path.getsize(os.path.join(OUT, "discovery.json"))}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    # carry discovery.json through the normal manifest ingestion pipeline
    import hashlib
    disc_path = os.path.join(OUT, "discovery.json")
    rel = "files/%s.json" % hashlib.md5(b"discovery.json").hexdigest()
    dest = os.path.join(OUT, rel)
    with open(disc_path, "rb") as fi, open(dest, "wb") as fo:
        blob = fi.read()
        fo.write(blob)
    with open(os.path.join(OUT, "manifest.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"file": "discovery.json", "path": rel, "url": "",
                            "size": len(blob), "width": 0, "height": 0,
                            "mime": "application/json",
                            "sha256": hashlib.sha256(blob).hexdigest(),
                            "source_page": "", "lang": ""}, ensure_ascii=False) + "\n")
    with open(os.path.join(OUT, "errors.jsonl"), "w", encoding="utf-8") as f:
        pass
    print("DONE", json.dumps(probe), flush=True)


if __name__ == "__main__":
    main()
