#!/usr/bin/env python3
"""Verification pass for Commons animation candidates.

1. Run a small set of targeted searches for knowledge-point phrases that were not
   covered by the first survey.
2. Fetch per-file details (description, categories, license, thumbnail URL) for
   the full candidate pool plus any new search hits.

Writes image_test/verify.json (published through the standard artifact).
"""
import html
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
GIF_EXT = (".gif", ".apng")
VID_EXT = (".webm", ".ogv", ".ogg", ".ogm", ".mp4", ".m4v", ".mov")
os.makedirs(OUT, exist_ok=True)


def api(params, tries=6):
    params = dict(params)
    params.update({"action": "query", "format": "json", "formatversion": "2", "maxlag": "5"})
    url = API + "?" + urllib.parse.urlencode(params)
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and "error" in d:
                code = d["error"].get("code", "")
                if code in ("maxlag", "ratelimited", "readonly", "timeout") and i + 1 < tries:
                    time.sleep(min(2.0 * (2 ** i), 20))
                    continue
            return d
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


def title_of(t):
    return t[5:] if t.lower().startswith("file:") else t


def kind_of(t):
    tl = t.lower()
    if tl.endswith(GIF_EXT):
        return "gif"
    if tl.endswith(VID_EXT):
        return "video"
    return ""


def clean_text(s, limit=600):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def meta_val(em, key):
    v = (em or {}).get(key)
    if isinstance(v, dict):
        v = v.get("value")
    return v or ""


def search_files(q, limit=50):
    try:
        p = {"list": "search", "srsearch": q, "srnamespace": "6", "srlimit": str(limit)}
        d = api(p)
    except Exception as e:
        print("SRCH_ERR", q, repr(e)[:160], flush=True)
        return []
    out = []
    for m in (d.get("query") or {}).get("search") or []:
        t = m.get("title", "")
        if t.lower().startswith("file:"):
            out.append(title_of(t))
    return out


def fill_from_page(pg, info, kind):
    ii = (pg.get("imageinfo") or [{}])[0]
    if not ii.get("url"):
        return None
    fn = title_of(pg.get("title", ""))
    em = ii.get("extmetadata") or {}
    cats = []
    for c in pg.get("categories") or []:
        ct = c.get("title", "")
        if ct.lower().startswith("category:"):
            ct = ct[9:]
        cats.append(ct)
    dur = 0.0
    vi = (pg.get("videoinfo") or [{}])[0]
    try:
        dur = float(ii.get("duration") or vi.get("duration") or 0)
    except Exception:
        dur = 0.0
    info[fn.lower()] = {
        "file": fn, "kind": kind,
        "width": int(ii.get("width") or 0), "height": int(ii.get("height") or 0),
        "bytes": int(ii.get("size") or 0), "mime": ii.get("mime", ""),
        "duration": round(dur, 2),
        "url": (ii.get("url") or "").split("?")[0],
        "thumburl": ii.get("thumburl") or "",
        "desc": clean_text(meta_val(em, "ImageDescription")),
        "objname": clean_text(meta_val(em, "ObjectName"), 200),
        "cats": cats[:60],
        "license": clean_text(meta_val(em, "LicenseShortName"), 80),
    }


def fetch_details(titles, t0):
    details = {}
    gifs = [t for t in titles if kind_of(t) == "gif"]
    vids = [t for t in titles if kind_of(t) == "video"]
    print("DETAIL_TITLES gif", len(gifs), "video", len(vids), flush=True)
    deadline = t0 + 1500

    for b in batch(gifs, 50):
        if time.time() > deadline:
            print("DEADLINE_GIF", flush=True)
            break
        p = {"titles": "|".join("File:" + t for t in b), "prop": "imageinfo|categories",
             "iiprop": "url|size|mime|dimensions|extmetadata",
             "iiextmetadatafilter": "ImageDescription|ObjectName|LicenseShortName",
             "cllimit": "100", "clshow": "!hidden", "iiurlwidth": "240"}
        try:
            d = api(p)
        except Exception as e:
            print("GINFO_ERR", repr(e)[:160], flush=True)
            continue
        for pg in (d.get("query") or {}).get("pages") or []:
            fill_from_page(pg, details, "gif")
        time.sleep(0.12)

    for b in batch(vids, 20):
        if time.time() > deadline:
            print("DEADLINE_VID", flush=True)
            break
        p = {"titles": "|".join("File:" + t for t in b), "prop": "imageinfo|categories",
             "iiprop": "url|size|mime|dimensions|extmetadata",
             "iiextmetadatafilter": "ImageDescription|ObjectName|LicenseShortName",
             "cllimit": "100", "clshow": "!hidden", "iiurlwidth": "240"}
        try:
            d = api(p)
        except Exception as e:
            print("VINFO_ERR", repr(e)[:160], flush=True)
            continue
        for pg in (d.get("query") or {}).get("pages") or []:
            fill_from_page(pg, details, "video")
        time.sleep(0.12)
    return details


def batch(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def main():
    t0 = time.time()
    cfg = json.load(open("tools/verify_config.json", "r", encoding="utf-8"))
    detail_titles = list(dict.fromkeys(cfg.get("detail_titles") or []))
    have = set(t.lower() for t in detail_titles)
    search_terms = cfg.get("search") or []
    print("CONFIG detail_titles", len(detail_titles), "search_terms", len(search_terms), flush=True)

    hits = {}
    qlog = []
    for term in search_terms:
        for mq, kind in (("filemime:image/gif", "gif"), ("filetype:video", "video")):
            if time.time() > t0 + 420:
                print("SEARCH_DEADLINE", flush=True)
                break
            q = mq + " " + term
            titles = search_files(q, 50)
            n_new = 0
            for t in titles:
                k = kind_of(t)
                if not k:
                    continue
                kl = t.lower()
                e = hits.setdefault(kl, {"file": t, "kind": k, "src": []})
                if term not in e["src"]:
                    e["src"].append(term)
                if kl not in have:
                    have.add(kl)
                    detail_titles.append(t)
                    n_new += 1
            qlog.append({"term": term, "kind": kind, "hits": len(titles), "new": n_new})
            time.sleep(0.15)
    print("SEARCH_DONE", len(hits), "new_titles_added", len(have) - len(cfg.get("detail_titles") or []),
          round(time.time() - t0), flush=True)

    details = fetch_details(detail_titles, t0)

    # duration fallback for search-only video hits lacking duration
    miss_dur = [h["file"] for h in details.values() if h["kind"] == "video" and not h["duration"]]
    if miss_dur:
        print("DUR_FETCH", len(miss_dur), flush=True)
        for b in batch(miss_dur, 50):
            if time.time() > t0 + 1680:
                break
            p = {"titles": "|".join("File:" + t for t in b), "prop": "videoinfo",
                 "viprop": "duration|size|mime|dimensions"}
            try:
                d = api(p)
            except Exception as e:
                print("DUR_ERR", repr(e)[:120], flush=True)
                continue
            for pg in (d.get("query") or {}).get("pages") or []:
                vi = (pg.get("videoinfo") or [{}])[0]
                fn = title_of(pg.get("title", ""))
                if fn.lower() in details:
                    try:
                        details[fn.lower()]["duration"] = round(float(vi.get("duration") or 0), 2)
                    except Exception:
                        pass
            time.sleep(0.12)

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - t0, 1),
        "search_queries": qlog,
        "search_hits": list(hits.values()),
        "details": list(details.values()),
        "stats": {
            "detail_titles": len(detail_titles),
            "details": len(details),
            "search_hits": len(hits),
            "missing": len(detail_titles) - len(details),
        },
    }
    with open(os.path.join(OUT, "verify.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(out["stats"], f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(out["stats"]), round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
