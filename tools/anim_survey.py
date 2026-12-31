#!/usr/bin/env python3
"""Survey Commons for teaching-related animations (animated GIF/APNG + video files).

Strategy
  1. Discover relevant Commons categories (direct seeds + root subcats + category search)
     and walk them to depth 2 collecting GIF/APNG/video files.
  2. Run per-discipline CirrusSearch queries (video + gif) for teaching topics.
  3. Fetch metadata (size, resolution, duration, categories) for all candidates.
  4. Tag against already-held queues (queue_anim / queue_full / queue_video / queue_extra)
     so the offline report can tell what is new versus already covered.
Writes image_test/survey.json (published through the standard artifact).
"""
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
GIF_EXT = (".gif", ".apng")
VID_EXT = (".webm", ".ogv", ".ogg", ".ogm", ".mp4", ".m4v", ".mov")
ALL_EXT = GIF_EXT + VID_EXT
os.makedirs(OUT, exist_ok=True)

SUBJ = re.compile(
    r"(?i)(biolog|biochem|molecul|cell|genetic|genom|proteom|protein|enzyme|dna|rna|ribosom|"
    r"translat|transcri|replicat|medic|pharma|drug|micro|immun|virus|viral|bacteri|photosynth|"
    r"plant|neuro|physiol|anatomy|health|disease|cancer|tox|nutri|evolution|ecolog|bioinformatic|"
    r"biotech|chemistry|chemical|biophys|histolog|embryolog|patholog|cardio|brain|muscle|blood|"
    r"hormone|metabol|virolog|parasit|fung|antibiotic|vaccine|docking|ligand|receptor|mitosis|"
    r"meiosis|apoptosis|organelle|membrane|cytosk|signal|science|scientific)")
JUNK = re.compile(
    r"(?i)(wikipedia|wikimedia|user:|user talk|stub|request|files by|uploaded|maintenance|"
    r"deletion|copyright|self-published|own work|screenshots|animations of people|videos of people|"
    r"speedy|non-free|fair use|public domain|cc-by|cc-zero|creative commons|"
    r"media needing|media lacking|files with|files missing|invalid|unreviewed)")
BYJUNK = re.compile(
    r"(?i)\bby (country|year|date|language|format|source|license|author|uploader|century|decade|"
    r"city|state|location|person|people|name|size|length|resolution|population|ethnicity)\b|"
    r"in art|culture|fiction|film|music|lists|wikipedia|wikiproject|public domain|"
    r"cc-|self-published|media needing|media lacking")

DIRECT_SEEDS = [
    "Category:Animations of biology", "Category:Animations of molecular biology",
    "Category:Animations of cell biology", "Category:Animations of biochemistry",
    "Category:Animations of genetics", "Category:Animations of medicine",
    "Category:Animations of pharmacology", "Category:Animations of chemistry",
    "Category:Animations of microbiology", "Category:Animations of immunology",
    "Category:Animations of photosynthesis", "Category:Animations of proteins",
    "Category:Animations of DNA", "Category:Animations of enzymes",
    "Category:Animations of viruses", "Category:Animations of bacteria",
    "Category:Animations of neurons", "Category:Animations of the cell cycle",
    "Category:Animations of mitosis", "Category:Animations of meiosis",
    "Category:Animations of apoptosis", "Category:Animations of signal transduction",
    "Category:Biology animations", "Category:Medical animations", "Category:Chemistry animations",
    "Category:Biology videos", "Category:Medical videos", "Category:Chemistry videos",
    "Category:Molecular biology videos", "Category:Videos of biology", "Category:Videos of medicine",
    "Category:Videos of chemistry", "Category:Videos of molecular biology",
    "Category:Protein dynamics", "Category:Molecular dynamics", "Category:Docking (molecular)",
    "Category:Animations of science", "Category:Science animations", "Category:Science videos",
]
ROOT_CATS = ["Category:Animations", "Category:Videos", "Category:Animations by subject",
             "Category:Videos by subject", "Category:Science videos", "Category:Animation"]
CAT_QUERIES = [
    "animations of biology", "animations of molecular biology", "animations of cell biology",
    "animations of biochemistry", "animations of genetics", "animations of medicine",
    "animations of pharmacology", "animations of chemistry", "animations of microbiology",
    "animations of immunology", "animations of photosynthesis", "animations of protein",
    "animations of DNA", "animations of enzymes", "animations of viruses", "animations of bacteria",
    "biology videos", "molecular biology videos", "medical videos", "chemistry videos",
    "cell biology videos", "pharmacology videos", "biochemistry videos", "genetics videos",
    "science animations", "medical animations", "biology animation", "chemistry animation",
]

# per-discipline search terms (deduped globally before querying)
DOMAIN_TERMS = {
    "molbio": ["DNA replication", "transcription", "translation", "ribosome", "RNA splicing",
               "CRISPR", "DNA repair", "chromatin", "nucleosome", "polymerase", "helicase",
               "topoisomerase", "telomere", "homologous recombination", "plasmid", "gene expression",
               "mRNA", "tRNA", "rRNA", "reverse transcriptase", "DNA ligase", "restriction enzyme"],
    "biochem": ["glycolysis", "citric acid cycle", "Krebs cycle", "oxidative phosphorylation",
                "ATP synthase", "enzyme catalysis", "protein folding", "urea cycle",
                "beta oxidation", "electron transport chain", "metabolic pathway", "amino acid",
                "nucleotide metabolism", "lipid metabolism", "glycogen", "fatty acid synthesis",
                "enzyme kinetics", "allosteric regulation", "proteasome", "ubiquitin"],
    "genetics": ["mitosis", "meiosis", "crossing over", "chromosome", "Mendelian inheritance",
                 "allele", "mutation", "epigenetics", "DNA methylation", "histone modification",
                 "gene regulation", "pedigree", "karyotype", "chromosome segregation", "sister chromatid"],
    "genomics": ["genome sequencing", "DNA sequencing", "proteomics", "metabolomics",
                 "transcriptomics", "microarray", "RNA-seq", "omics", "genome assembly",
                 "next-generation sequencing", "single-cell sequencing"],
    "bioinfo": ["sequence alignment", "phylogenetic tree", "molecular docking",
                "protein structure prediction", "BLAST", "multiple sequence alignment",
                "bioinformatics", "computational biology", "systems biology", "molecular dynamics",
                "protein structure", "genetic algorithm", "hidden Markov model", "AlphaFold"],
    "cadd": ["molecular docking", "docking", "molecular dynamics", "ligand binding", "drug design",
             "pharmacophore", "QSAR", "ADMET", "protein-ligand", "virtual screening", "GPCR",
             "binding site", "free energy perturbation"],
    "evolution": ["natural selection", "genetic drift", "phylogeny", "evolution", "speciation",
                  "mutation selection", "adaptive radiation", "molecular evolution"],
    "cancer": ["cancer", "tumor", "metastasis", "angiogenesis", "apoptosis", "oncogene",
               "tumor suppressor", "carcinogenesis", "cell cycle", "p53", "Ras", "chemotherapy",
               "cancer cell", "tumor microenvironment"],
    "cellbio": ["cell cycle", "mitosis", "meiosis", "apoptosis", "cytoskeleton", "actin",
                "microtubule", "kinesin", "dynein", "myosin", "vesicle transport", "endocytosis",
                "exocytosis", "membrane transport", "ion channel", "cell membrane", "organelle",
                "mitochondria", "lysosome", "cell migration", "cell adhesion", "stem cell",
                "autophagy", "nuclear pore", "Golgi", "endoplasmic reticulum", "ribosome",
                "cell division", "fertilization", "embryogenesis", "cell signaling", "necrosis"],
    "disease": ["pathology", "genetic disorder", "proteinopathy", "amyloid", "hemoglobin",
                "sickle cell", "coagulation", "metabolic disease", "lysosomal storage", "fibrosis",
                "atherosclerosis", "Alzheimer", "Parkinson", "cystic fibrosis", "muscular dystrophy"],
    "omics": ["transcriptomics", "proteomics", "metabolomics", "microarray", "RNA sequencing",
              "single cell", "multi-omics", "glycomics", "spatial transcriptomics"],
    "micro": ["bacterial growth", "binary fission", "bacteriophage", "viral replication",
              "HIV replication", "influenza", "antibiotic resistance", "quorum sensing",
              "microbiome", "bacterial motility", "flagellum", "endospore", "gram stain",
              "microbiology", "bacterium", "virus", "coronavirus", "SARS-CoV-2", "bacterial conjugation",
              "transformation", "transduction", "biofilm"],
    "immuno": ["antibody", "immunoglobulin", "T cell", "B cell", "phagocytosis", "complement system",
               "MHC", "antigen presentation", "immune synapse", "cytokine", "inflammation",
               "vaccine", "innate immunity", "adaptive immunity", "neutrophil", "macrophage",
               "dendritic cell", "immune response", "lymphocyte", "interleukin", "interferon"],
    "signal": ["signal transduction", "cell signaling", "G protein-coupled receptor",
               "receptor tyrosine kinase", "second messenger", "cAMP", "calcium signaling",
               "MAP kinase", "Wnt signaling", "Notch signaling", "Hedgehog signaling",
               "phosphorylation cascade", "G protein", "adenylyl cyclase", "protein kinase",
               "phosphatase", "nitric oxide", "insulin signaling", "TGF beta"],
    "methods": ["DNA sequencing", "polymerase chain reaction", "PCR", "gel electrophoresis",
                "chromatography", "mass spectrometry", "Western blot", "ELISA", "flow cytometry",
                "centrifugation", "microscopy", "fluorescence microscopy", "confocal microscopy",
                "cryo-electron microscopy", "X-ray crystallography", "NMR spectroscopy",
                "protein purification", "cell culture", "transfection", "CRISPR gene editing",
                "Sanger sequencing", "agarose gel", "SDS-PAGE", "immunoprecipitation",
                "spectrophotometry", "tissue culture", "micropipette", "autoradiography"],
    "plant": ["photosynthesis", "Calvin cycle", "light-dependent reactions", "chloroplast",
              "thylakoid", "photosystem", "stomata", "plant hormone", "auxin", "transpiration",
              "xylem", "phloem", "photorespiration", "C4 photosynthesis", "CAM photosynthesis",
              "chlorophyll", "plant cell", "plasmolysis", "turgor pressure", "germination"],
    "medchem": ["medicinal chemistry", "drug discovery", "drug design", "pharmacophore",
                "structure-activity relationship", "prodrug", "drug delivery", "liposome",
                "nanoparticle drug", "chemical synthesis", "combinatorial chemistry",
                "click chemistry", "molecular docking", "docking", "organic synthesis",
                "total synthesis", "reaction mechanism", "stereochemistry", "chirality",
                "HPLC", "nucleophilic substitution", "SN2 reaction", "esterification"],
    "pharm": ["pharmacokinetics", "pharmacodynamics", "receptor agonist", "receptor antagonist",
              "dose-response", "drug metabolism", "cytochrome P450", "half-life", "therapeutic index",
              "pharmacology", "anesthesia", "drug", "receptor", "ion channel blocker", "enzyme inhibitor",
              "ADME", "bioavailability", "drug clearance", "opioid", "benzodiazepine"],
    "physio": ["action potential", "neuron", "synapse", "neurotransmitter", "cardiac cycle",
               "heart", "kidney", "nephron", "respiration", "blood pressure", "hormone",
               "endocrine", "insulin", "glucagon", "thyroid", "muscle contraction", "homeostasis",
               "osmosis", "diffusion", "sodium-potassium pump", "neuromuscular junction",
               "reflex arc", "digestion", "lung", "blood clotting", "hemostasis", "menstrual cycle"],
    "biotech": ["biotechnology", "bioreactor", "fermentation", "gene therapy", "tissue engineering",
                "biophysics", "spectroscopy", "analytical chemistry", "HPLC", "centrifuge",
                "bioprocess", "stem cell therapy", "monoclonal antibody production", "biomaterials",
                "microfluidics", "lab-on-a-chip", "biosensor"],
    "tox": ["toxicology", "toxin", "poison", "carcinogen", "mutagen", "LD50", "biotransformation",
            "heavy metal toxicity", "venom", "aflatoxin", "endocrine disruptor", "lead poisoning",
            "mercury poisoning", "arsenic", "cyanide", "snake venom", "botulinum", "toxic"],
    "epi": ["epidemiology", "epidemic", "pandemic", "infection spread", "vaccination campaign",
            "SIR model", "disease transmission", "public health", "outbreak", "herd immunity",
            "contact tracing", "incidence", "prevalence"],
    "nutri": ["nutrition", "vitamin", "obesity", "malnutrition", "diet", "micronutrient",
              "calorie", "gut microbiome", "dietary fiber", "amino acid supplement",
              "saturated fat", "cholesterol", "glucose absorption", "mineral nutrition"],
    "hprot": ["protein structure", "alpha helix", "beta sheet", "protein domain", "hemoglobin",
              "insulin structure", "antibody structure", "enzyme structure", "protein folding",
              "ribbon diagram", "Ramachandran plot", "protein secondary structure",
              "quaternary structure", "collagen", "myoglobin"],
}

GENERAL_QUERIES = [
    "filetype:video intitle:animation",
    "filemime:image/gif intitle:animation",
    "filemime:image/gif intitle:animated",
    "filetype:video intitle:animated",
    "filetype:video animation biology",
    "filemime:image/gif animation biology",
]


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


def batches(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def title_of(t):
    return t[5:] if t.lower().startswith("file:") else t


def cat_members(cat, cmtype, max_pages=2):
    out = []
    cont = {}
    for _ in range(max_pages):
        p = {"list": "categorymembers", "cmtitle": cat, "cmtype": cmtype, "cmlimit": "500"}
        p.update(cont)
        try:
            d = api(p)
        except Exception as e:
            print("CATERR", cat, cmtype, repr(e), flush=True)
            break
        out.extend((d.get("query") or {}).get("categorymembers") or [])
        if "continue" not in d:
            break
        cont = {"cmcontinue": d["continue"]["cmcontinue"]}
        time.sleep(0.1)
    return out


def search_files(q, limit=50, srwhat=None):
    try:
        p = {"list": "search", "srsearch": q, "srnamespace": "6", "srlimit": str(limit)}
        d = api(p)
    except Exception as e:
        print("SRCH_ERR", q, repr(e), flush=True)
        return []
    out = []
    for m in (d.get("query") or {}).get("search") or []:
        t = m.get("title", "")
        if t.lower().startswith("file:"):
            out.append(title_of(t))
    return out


def discover_categories(t0, deadline):
    seeds = []
    for b in batches(DIRECT_SEEDS, 40):
        try:
            d = api({"titles": "|".join(b), "prop": "categoryinfo"})
        except Exception as e:
            print("SEED_ERR", repr(e), flush=True)
            continue
        for p in (d.get("query") or {}).get("pages") or []:
            if not p.get("missing") and p.get("ns") == 14:
                seeds.append(p["title"])
        time.sleep(0.12)
    for root in ROOT_CATS:
        for m in cat_members(root, "subcat", max_pages=2):
            t = m["title"]
            if not JUNK.search(t) and SUBJ.search(t):
                seeds.append(t)
    for q in CAT_QUERIES:
        if time.time() > deadline:
            break
        try:
            d = api({"list": "search", "srsearch": q, "srnamespace": "14", "srlimit": "20"})
            for m in (d.get("query") or {}).get("search") or []:
                t = m["title"]
                if t.startswith("Category:") and not JUNK.search(t) and SUBJ.search(t):
                    seeds.append(t)
        except Exception as e:
            print("CATSEARCH_ERR", q, repr(e), flush=True)
        time.sleep(0.15)
    seen = set()
    out = []
    for s in seeds:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def walk_categories(seeds, t0, deadline, max_cats=450, max_files=45000):
    files = {}      # lower -> original name
    prov_cats = {}  # lower -> [category titles]
    seen = set()
    q = collections.deque((s, 0) for s in seeds)
    scanned = []
    while q and time.time() < deadline and len(seen) < max_cats:
        cat, depth = q.popleft()
        if cat in seen:
            continue
        seen.add(cat)
        scanned.append(cat)
        for m in cat_members(cat, "file", max_pages=2):
            t = m.get("title", "")
            if not t.lower().startswith("file:"):
                continue
            fn = title_of(t)
            if not fn.lower().endswith(ALL_EXT):
                continue
            k = fn.lower()
            if k not in files:
                if len(files) >= max_files:
                    continue
                files[k] = fn
                prov_cats[k] = [cat]
            elif len(prov_cats[k]) < 3 and cat not in prov_cats[k]:
                prov_cats[k].append(cat)
        if depth < 2:
            for m in cat_members(cat, "subcat", max_pages=1):
                sub = m.get("title", "")
                if not sub.startswith("Category:") or sub in seen or JUNK.search(sub):
                    continue
                if BYJUNK.search(sub):
                    continue
                if SUBJ.search(sub) or SUBJ.search(cat):
                    if len(seen) + len(q) < max_cats:
                        q.append((sub, depth + 1))
        if len(scanned) % 25 == 0:
            print("CATWALK", len(scanned), "cats", len(files), "files", round(time.time() - t0), flush=True)
        time.sleep(0.08)
    return files, prov_cats, scanned


def make_entry(fn, ii, pg, kind):
    derivs = ii.get("derivatives") or []
    try:
        maxdw = max([int(x.get("width") or 0) for x in derivs] + [int(ii.get("width") or 0)])
    except Exception:
        maxdw = int(ii.get("width") or 0)
    cats = []
    for c in pg.get("categories") or []:
        ct = c.get("title", "")
        if ct.lower().startswith("category:"):
            ct = ct[9:]
        if SUBJ.search(ct) and len(cats) < 12:
            cats.append(ct)
    url = (ii.get("url") or "").split("?")[0]
    try:
        dur = float(ii.get("duration") or 0)
    except Exception:
        dur = 0.0
    return {"file": fn, "kind": kind, "bytes": int(ii.get("size") or 0),
            "width": int(ii.get("width") or 0), "height": int(ii.get("height") or 0),
            "max_w": maxdw, "mime": ii.get("mime", ""), "duration": round(dur, 2),
            "cats": cats, "url": url}


def query_infos(titles, t0, deadline):
    infos = {}
    missing = 0
    gifs = [t for t in titles if t.lower().endswith(GIF_EXT)]
    vids = [t for t in titles if t.lower().endswith(VID_EXT)]
    print("INFO_TITLES gif", len(gifs), "video", len(vids), flush=True)
    for b in batches(gifs, 50):
        if time.time() > deadline:
            break
        p = {"titles": "|".join("File:" + t for t in b), "prop": "imageinfo|categories",
             "iiprop": "url|size|mime|dimensions", "cllimit": "40", "clshow": "!hidden"}
        try:
            d = api(p)
        except Exception as e:
            print("GINFO_ERR", repr(e), flush=True)
            missing += len(b)
            continue
        for pg in (d.get("query") or {}).get("pages") or []:
            ii = (pg.get("imageinfo") or [{}])[0]
            if not ii.get("url"):
                missing += 1
                continue
            fn = title_of(pg.get("title", ""))
            infos[fn.lower()] = make_entry(fn, ii, pg, "gif")
        time.sleep(0.12)
    for b in batches(vids, 20):
        if time.time() > deadline:
            break
        p = {"titles": "|".join("File:" + t for t in b), "prop": "videoinfo|categories",
             "viprop": "url|size|mime|dimensions|derivatives", "cllimit": "40", "clshow": "!hidden"}
        try:
            d = api(p)
        except Exception as e:
            print("VINFO_ERR", repr(e), flush=True)
            missing += len(b)
            continue
        for pg in (d.get("query") or {}).get("pages") or []:
            ii = (pg.get("videoinfo") or [{}])[0]
            if not ii.get("url"):
                missing += 1
                continue
            fn = title_of(pg.get("title", ""))
            infos[fn.lower()] = make_entry(fn, ii, pg, "video")
        time.sleep(0.12)
    return infos, missing


def load_set(path, file_key="file"):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return set(str(x[file_key]).lower() for x in data if isinstance(x, dict) and x.get(file_key))
    except Exception as e:
        print("LOAD_ERR", path, repr(e), flush=True)
        return set()


def main():
    t0 = time.time()
    have_anim = load_set("lists/queue_anim.json")
    have_full = load_set("lists/queue_full.json")
    have_vid = load_set("lists/queue_video.json")
    have_extra = load_set("lists/queue_extra.json")
    print("HAVE anim", len(have_anim), "full", len(have_full), "video", len(have_vid), flush=True)

    # 1. category discovery + walk
    seeds = discover_categories(t0, t0 + 180)
    print("SEEDS", len(seeds), seeds[:40], round(time.time() - t0), flush=True)
    files, prov_cats, scanned = walk_categories(seeds, t0, t0 + 420)
    print("WALK files", len(files), "cats", len(scanned), round(time.time() - t0), flush=True)

    # provenance from categories: if a file is only found via categories, its category names
    # often carry the discipline (e.g. "Category:Animations of cell biology").
    for k, fn in files.items():
        files[k] = fn

    # 2. keyword searches (dedupe terms globally)
    seen_terms = set()
    term_domains = {}
    for code, terms in DOMAIN_TERMS.items():
        for term in terms:
            tl = term.lower()
            term_domains.setdefault(tl, set()).add(code)
    src_terms = {}   # lower file -> set of terms that found it
    errs = collections.Counter()
    for tl in term_domains:
        if time.time() > t0 + 760:
            print("SEARCH_DEADLINE", round(time.time() - t0), flush=True)
            break
        for q in ("filetype:video %s" % tl, "filemime:image/gif %s" % tl):
            res = search_files(q, 50)
            if not res:
                errs[q] += 1
            for t in res:
                if t.lower().endswith(ALL_EXT):
                    k = t.lower()
                    if k not in files:
                        files[k] = t
                    src_terms.setdefault(k, set()).add(tl)
            time.sleep(0.1)
    for q in GENERAL_QUERIES:
        if time.time() > t0 + 800:
            break
        for t in search_files(q, 50):
            if t.lower().endswith(ALL_EXT):
                k = t.lower()
                if k not in files:
                    files[k] = t
                src_terms.setdefault(k, set()).add("_general")
        time.sleep(0.1)
    print("AFTER_SEARCH files", len(files), round(time.time() - t0),
          "empty_q", errs.most_common(5), flush=True)

    # 3. metadata
    all_titles = sorted(files.values(), key=lambda x: x.lower())
    cap = 24000
    truncated = 0
    if len(all_titles) > cap:
        # prefer candidates not already held
        def prio(t):
            k = t.lower()
            held = k in have_anim or k in have_full or k in have_vid or k in have_extra
            return (1 if held else 0, k)
        all_titles.sort(key=prio)
        truncated = len(all_titles) - cap
        all_titles = all_titles[:cap]
    infos, missing = query_infos(all_titles, t0, t0 + 1380)
    print("INFOS", len(infos), "missing", missing, round(time.time() - t0), flush=True)

    # 4. classify + status
    domain_rx = {code: re.compile("|".join(re.escape(x.lower()) for x in terms), re.I)
                 for code, terms in DOMAIN_TERMS.items()}
    out_files = []
    stat = collections.Counter()
    for k, fn in files.items():
        inf = infos.get(k)
        if not inf:
            stat["no_info"] += 1
            continue
        hay = fn + " || " + " || ".join(inf.get("cats") or []) + " || " + \
              " || ".join(prov_cats.get(k) or [])
        doms = sorted(code for code, rx in domain_rx.items() if rx.search(hay))
        src = sorted(src_terms.get(k) or [])
        if not doms and src:
            doms = sorted(set(d for s in src if s != "_general" for d in term_domains.get(s, ())))
        if k in have_anim:
            status = "anim_queue"
        elif k in have_full:
            status = "image_queue"
        elif k in have_vid:
            status = "video_ref"
        elif k in have_extra:
            status = "extra"
        else:
            status = "new"
        stat[status] += 1
        inf["domains"] = doms
        inf["status"] = status
        inf["src"] = src[:4]
        inf["prov"] = [c.replace("Category:", "") for c in (prov_cats.get(k) or [])][:3]
        out_files.append(inf)

    out_files.sort(key=lambda x: x["file"].lower())
    res = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seconds": round(time.time() - t0, 1),
        "seeds": seeds,
        "scanned_categories": scanned,
        "queries": sorted("%s %s" % (m, t) for t in term_domains
                          for m in ("filetype:video", "filemime:image/gif")) + GENERAL_QUERIES,
        "truncated": truncated,
        "missing": missing,
        "stats": dict(stat),
        "counts": {"files": len(out_files),
                   "gif": sum(1 for x in out_files if x["kind"] == "gif"),
                   "video": sum(1 for x in out_files if x["kind"] == "video"),
                   "new": sum(1 for x in out_files if x["status"] == "new"),
                   "held": sum(1 for x in out_files if x["status"] != "new")},
        "files": out_files,
    }
    outp = os.path.join(OUT, "survey.json")
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    probe = {"mode": "SURVEY", "seconds": round(time.time() - t0, 1),
             "counts": res["counts"], "stats": res["stats"],
             "bytes": os.path.getsize(outp), "truncated": truncated, "missing": missing}
    with open(os.path.join(OUT, "probe.json"), "w", encoding="utf-8") as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps(probe), flush=True)


if __name__ == "__main__":
    main()
