#!/usr/bin/env python3
"""Second-pass targeted survey: educational explainer series and teaching-video categories."""
import collections
import json
import os
import re
import time

import anim_survey as base

OUT = "image_test"

DIRECT = [
    "Category:VideoWiki", "Category:VideoWiki videos", "Category:Wikipedia VideoWiki",
    "Category:Animated educational films", "Category:Educational animations",
    "Category:Educational videos", "Category:Science education videos",
    "Category:Instructional videos", "Category:How-to videos", "Category:TED-Ed",
    "Category:Kenhub", "Category:HHMI BioInteractive", "Category:Explainer videos",
    "Category:Whiteboard animations", "Category:Animated science films",
    "Category:Animated films about science", "Category:Medical animations",
    "Category:Patient education videos", "Category:Health education videos",
    "Category:Animated educational videos", "Category:Science animations",
    "Category:Biology education videos", "Category:Chemistry education videos",
    "Category:Medical education videos", "Category:Animated videos",
    "Category:Animation in education", "Category:Animated explainer videos",
    "Category:Educational animation", "Category:Science explainers",
]
CAT_Q = [
    "VideoWiki", "educational videos", "educational animations", "explainer videos",
    "whiteboard animation", "science explainer", "animated science", "Kenhub",
    "BioInteractive", "Sprouts", "TED-Ed", "Khan Academy", "Osmosis",
    "medical animations", "patient education videos", "health education videos",
    "biology education videos", "science education videos", "instructional videos",
    "anatomy videos", "animated educational", "science animation",
]
KEEP = re.compile(r"(?i)(videowiki|educat|explainer|whiteboard|instruct|kenhub|biointeractive|"
                  r"sprouts|ted-ed|khan academy|osmosis|patient education|health education|"
                  r"medical animation|science animation|animated|anatomy|biology video|"
                  r"chemistry video|science video|teaching|lecture)")
BKEEP = re.compile(r"(?i)(education (by|in)|educators|educational (institutions|organizations|"
                   r"establishments|administration|leadership|research|psychology|technology)|"
                   r"schools|universit|college|students|teachers|lesson plans|exams?|"
                   r"educational video games|educational games|video games)")
FILE_Q = [
    "intitle:VideoWiki", "intitle:Kenhub", "intitle:BioInteractive", "intitle:Sprouts",
    "intitle:Natomy", "intitle:explainer", "intitle:explained", "intitle:whiteboard animation",
    "intitle:\"TED-Ed\"", "intitle:TED-Ed", "intitle:Osmosis", "intitle:animation biology",
    "intitle:animation chemistry", "intitle:animation medicine", "intitle:animation cell",
    "intitle:animation molecular", "intitle:animation protein", "intitle:animation DNA",
    "intitle:educational animation", "intitle:science animation", "intitle:medical animation",
]


def main():
    t0 = time.time()
    have = base.load_set("lists/queue_anim.json") | base.load_set("lists/queue_full.json") | \
        base.load_set("lists/queue_video.json") | base.load_set("lists/queue_extra.json")

    seeds = []
    for b in base.batches(DIRECT, 40):
        try:
            d = base.api({"titles": "|".join(b), "prop": "categoryinfo"})
        except Exception as e:
            print("SEED_ERR", repr(e), flush=True)
            continue
        for p in (d.get("query") or {}).get("pages") or []:
            if not p.get("missing") and p.get("ns") == 14:
                seeds.append(p["title"])
        time.sleep(0.1)
    print("DIRECT_OK", len(seeds), seeds, flush=True)
    for q in CAT_Q:
        try:
            d = base.api({"list": "search", "srsearch": q, "srnamespace": "14", "srlimit": "20"})
            for m in (d.get("query") or {}).get("search") or []:
                t = m["title"]
                if t.startswith("Category:") and KEEP.search(t) and not BKEEP.search(t) and not base.JUNK.search(t):
                    seeds.append(t)
        except Exception as e:
            print("CATQ_ERR", q, repr(e), flush=True)
        time.sleep(0.12)
    seen = []
    for s in seeds:
        if s not in seen:
            seen.append(s)
    seeds = seen
    print("SEEDS", len(seeds), flush=True)

    files = {}
    prov = {}
    scanned = []
    q = collections.deque((s, 0) for s in seeds)
    cats = set()
    while q and len(cats) < 220 and time.time() - t0 < 420:
        cat, depth = q.popleft()
        if cat in cats:
            continue
        cats.add(cat)
        scanned.append(cat)
        for m in base.cat_members(cat, "file", max_pages=2):
            t = m.get("title", "")
            if not t.lower().startswith("file:"):
                continue
            fn = base.title_of(t)
            if fn.lower().endswith(base.ALL_EXT):
                k = fn.lower()
                if k not in files:
                    files[k] = fn
                    prov[k] = [cat]
                elif len(prov[k]) < 3 and cat not in prov[k]:
                    prov[k].append(cat)
        if depth < 1:
            for m in base.cat_members(cat, "subcat", max_pages=1):
                sub = m.get("title", "")
                if sub.startswith("Category:") and sub not in cats and not base.JUNK.search(sub):
                    if KEEP.search(sub) and not BKEEP.search(sub):
                        q.append((sub, depth + 1))
        time.sleep(0.08)
    print("WALK files", len(files), "cats", len(scanned), round(time.time() - t0), flush=True)

    src = {}
    for qq in FILE_Q:
        if time.time() - t0 > 600:
            break
        for t in base.search_files(qq, 50):
            if t.lower().endswith(base.ALL_EXT):
                k = t.lower()
                if k not in files:
                    files[k] = t
                src.setdefault(k, set()).add(qq.replace("intitle:", ""))
        time.sleep(0.12)
    print("AFTER_SEARCH files", len(files), round(time.time() - t0), flush=True)

    titles = sorted(files.values(), key=lambda x: x.lower())[:12000]
    infos, missing = base.query_infos(titles, t0, t0 + 900)
    print("INFOS", len(infos), "missing", missing, round(time.time() - t0), flush=True)

    pos = {v.lower(): k for k, v in files.items()}
    out = []
    for k, inf in infos.items():
        s = src.get(k) or set()
        if k in have:
            status = "held"
        else:
            status = "new"
        inf["status"] = status
        inf["src"] = sorted(s)[:4]
        inf["prov"] = [c.replace("Category:", "") for c in (prov.get(k) or [])][:3]
        out.append(inf)
    out.sort(key=lambda x: x["file"].lower())
    res = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "seconds": round(time.time() - t0, 1), "seeds": seeds, "scanned_categories": scanned,
           "queries": FILE_Q, "missing": missing,
           "counts": {"files": len(out), "gif": sum(1 for x in out if x["kind"] == "gif"),
                      "video": sum(1 for x in out if x["kind"] == "video"),
                      "new": sum(1 for x in out if x["status"] == "new")},
           "files": out}
    with open(os.path.join(OUT, "survey2.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    probe = {"mode": "SURVEY2", "seconds": res["seconds"], "counts": res["counts"],
             "seeds": len(seeds), "missing": missing}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(probe), flush=True)


if __name__ == "__main__":
    main()
