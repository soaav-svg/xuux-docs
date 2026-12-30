#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مصنِّف سطح العقد — يُنتج جدول الاعتماديات الوثائقية حتمياً عند SHA محدد.

المنهجية الكاملة (ملخّص تنفيذي؛ الشرح في METHODOLOGY.md):
1) المصدر: شجرة Git عند الـSHA، لا نظام الملفات المحلي.
2) الاستخراج: كل رمز ينتهي بـ .md داخل scripts/ tests/ src/ عبر git grep.
3) تصفية الشظايا: رموز لا تصلح مسارات (بادئة '-', أو '///', أو بلا مجلد وليست
   اسم ملف صالح) تُصنَّف FRAGMENT وتُستبعد من عدّ المسارات.
4) التركيب: تُحلّ تعبيرات path.join/join من أجزائها، وتُستبدل المعرّفات
   بقيمها من ثوابت الملف (const NAME = '…md'), وتُطبَّع البادئات
   (ROOT, REPO, __dirname, process.cwd())، وتُحلّ المسارات النسبية
   (../..) نسبةً إلى مجلد الملف الحامل.
5) الاستدلال غير المباشر (مستوى واحد): ثابت .md يُمرَّر إلى دالة قراءة/نسخ/مسح
   في الملف نفسه (مثل readOrEmpty(DOC)) يُحتسب دليل قراءة.
6) التصنيف يُجمَّع بالمسار المحلول لا بالرمز، حتى لا تنفصل قراءة عن ذكر لنفس الهدف.
7) الوجود: ثلاثة أحكام — في الشجرة عند الـSHA، أو في التاريخ فقط (git log --all)،
   أو غير موجود. تُحسب لكل صف بلا استثناء.
8) عيّنة الاختبار: سطر ينشئ مجلداً مؤقتاً (mkdtemp/os.tmpdir) أو يكتب داخل dir،
   أو ملف تحت tests/fixtures/. لا تُعدّ اعتماداً على مسار في المستودع.
9) فحوص تناقض آلية قبل الإخراج (--selftest): تمنع صفاً يقول «ذكر فقط» و«غير موجود»
   معاً، وتتحقق من حالات مرجعية معروفة. فشلها يُوقف الإنتاج.
10) الحتمية: ترتيب ثابت، UTF-8، نهايات أسطر LF، بلا طوابع زمنية — فالناتج مطابق بايتاً ببايت.
"""
import subprocess, re, sys, csv, os, argparse, collections

PREFIXES = ("process.cwd()", "__dirname", "ROOT", "REPO", "HERE")
READ_FUNCS = r"readFileSync|readFile|readOrEmpty|existsSync|statSync|JSON\.parse|openSync|readText|readYaml|readJson"
SCAN_FUNCS = r"readdirSync|readdir|globSync|glob"
COPY_FUNCS = r"cpSync|copyFileSync"

REPO = "."

def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True).stdout

def exists(sha, p):
    if not p: return False
    return subprocess.run(["git", "-C", REPO, "cat-file", "-e", f"{sha}:{p}"], capture_output=True).returncode == 0

def in_history(p):
    if not p: return False
    return bool(git("log", "--all", "--oneline", "--", p).strip())

def paren_arg(line, start):
    """يعيد محتوى الأقواس بدءاً من أول '(' بعد start."""
    i = line.find("(", start)
    if i < 0: return None
    depth, buf = 0, []
    for ch in line[i:]:
        if ch == "(": depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0: return "".join(buf)
        if depth >= 1 and not (depth == 1 and ch == "("): buf.append(ch)
    return None

def split_args(s):
    out, depth, cur = [], 0, []
    for ch in s:
        if ch in "'\"`": pass
        if ch in "([{": depth += 1
        elif ch in ")]}": depth -= 1
        if ch == "," and depth == 0: out.append("".join(cur)); cur = []
        else: cur.append(ch)
    out.append("".join(cur))
    return [a.strip() for a in out if a.strip()]

def tmp_vars(lines):
    """أسماء متغيرات تشير إلى مجلدات مؤقتة (mkdtemp/tmpdir/registerTmpRoot) في الملف."""
    names = set()
    for ln in lines:
        m = re.search(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[^;\n]*(?:mkdtemp|tmpdirSync|os\.tmpdir|registerTmpRoot)", ln)
        if m: names.add(m.group(1))
    return names

def const_map(lines):
    m = {}
    for ln in lines:
        c = re.search(r"(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*'([^']*\.md)'", ln) or \
            re.search(r'(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*"([^"]*\.md)"', ln)
        if c: m[c.group(1)] = c.group(2)
    return m

def norm(p):
    for _ in range(4):
        for pre in PREFIXES:
            if p.startswith(pre + "/"): p = p[len(pre) + 1:]
    p = p.lstrip("/")
    while p.startswith("./"): p = p[2:]
    return p

def resolve_rel(token, host_file):
    """يحل مساراً نسبياً (../) نسبةً إلى مجلد الملف الحامل."""
    if not token.startswith("."): return None
    base = os.path.dirname(host_file)
    return os.path.normpath(os.path.join(base, token)).replace("\\", "/").lstrip("./")

def composed_path(line, token, cmap, host_file):
    """يركّب المسار من path.join/join مع استبدال الثوابت، أو يحل النسبي."""
    for fm in re.finditer(r"(?:path\.)?join\s*\(", line):
        args = paren_arg(line, fm.start())
        if not args: continue
        parts = []
        for a in split_args(args):
            a = a.strip()
            lit = re.fullmatch(r"'([^']*)'|\"([^\"]*)\"", a)
            if lit: parts.append(lit.group(1) if lit.group(1) is not None else lit.group(2))
            elif a in cmap: parts.append(cmap[a])
            elif a in PREFIXES: parts.append("")
            else: parts.append("")
        cand = "/".join(x.strip("/") for x in parts if x not in (None, ""))
        if cand.startswith(".."): 
            r = resolve_rel(cand, host_file)
            if r: return r
        cand = norm(cand)
        if token in cand: return cand
    return resolve_rel(token, host_file)

exists_any_cache = {}

def looks_like_path(t):
    if t.startswith("-") or "///" in t or t.endswith("/"): return False
    if t.startswith("/"): return False
    if "/" not in t:
        return bool(re.fullmatch(r"[A-Za-z0-9_.\-]+\.md", t))
    segs = [s for s in t.split("/") if s]
    return all(re.fullmatch(r"[A-Za-z0-9_.\-]+", s) or s == ".." for s in segs)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sha", default="5242bd70b1192fddf1db449b03417b29fd00dd6b")
    ap.add_argument("--out", default="-")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--repo", default=".")
    a = ap.parse_args()
    global REPO
    REPO = a.repo
    sha = a.sha

    raw = git("grep", "-n", "-o", "-E", r"[A-Za-z0-9_./-]+\.md", sha, "--", "scripts", "tests", "src")
    hits = [l.split(":", 3) for l in raw.strip().split("\n") if l]
    files = sorted({h[1] for h in hits})
    text = {f: git("show", f"{sha}:{f}").split("\n") for f in files}

    # خريطة الثوابت لكل ملف + إشارات استخدام الثابت كوسيط قراءة (استدلال مستوى واحد)
    indirect = collections.defaultdict(list)   # path -> [(file,lineno)]
    for f, lines in text.items():
        cmap = const_map(lines)
        if not cmap: continue
        for i, ln in enumerate(lines, 1):
            if re.search(rf"{READ_FUNCS}|{COPY_FUNCS}|{SCAN_FUNCS}", ln):
                for name, val in cmap.items():
                    if re.search(rf"[(,]\s*{re.escape(name)}\s*[,)]", ln):
                        indirect[val].append((f, i))

    rows = collections.defaultdict(lambda: {"read": 0, "scan": 0, "copy": 0, "mention": 0,
                                            "fixture": 0, "tokens": set(), "ev": [], "cls": None})
    fragments = collections.defaultdict(lambda: {"count": 0, "ev": []})
    TMPRE = re.compile(r"mkdtemp|os\.tmpdir|readdirSync\(dir|writeFileSync\(path\.join\(dir|registerTmpRoot")

    for _, f, n, token in hits:
        n = int(n)
        line = text[f][n - 1] if n <= len(text[f]) else ""
        if not looks_like_path(token):
            fragments[token]["count"] += 1
            fragments[token]["ev"].append(f"{f}:{n}")
            continue
        cmap = const_map(text[f])
        path = composed_path(line, token, cmap, f) or norm(token)
        tv = tmp_vars(text[f])
        uses_tmp = any(re.search(rf"[(,]\s*{re.escape(t)}\s*[,)]", line) for t in tv)
        is_fx = (f.startswith("tests/fixtures") or bool(TMPRE.search(line))
                 or "writeFileSync(path.join(dir" in line or uses_tmp)
        r = rows[path]
        r["tokens"].add(token)
        if is_fx:
            r["fixture"] += 1
            r["ev"].append(f"{f}:{n}:fixture")
            continue
        if re.search(COPY_FUNCS, line): k = "copy"
        elif re.search(SCAN_FUNCS, line): k = "scan"
        elif re.search(READ_FUNCS, line): k = "read"
        else: k = "mention"
        r[k] += 1
        r["ev"].append(f"{f}:{n}")

    for path, evs in indirect.items():
        p = norm(path)
        r = rows[p]
        for f, n in evs:
            r["read"] += 1
            r["ev"].append(f"{f}:{n}:const")

    out = []
    for path, r in rows.items():
        ex_tree = exists(sha, path)
        ex_hist = in_history(path) if not ex_tree else True
        acc = r["read"] + r["scan"] + r["copy"]
        if acc and ex_tree: cls = "ACCESS_EXISTS"
        elif acc: cls = "ACCESS_MISSING"
        elif r["fixture"] and (r["mention"] == 0): cls = "FIXTURE_ONLY"
        elif r["fixture"] and acc == 0 and ex_tree and r["mention"] > 0: cls = "MENTION_ONLY"
        elif ex_tree: cls = "MENTION_ONLY"
        else: cls = "MENTION_ABSENT"
        if r["fixture"] and acc == 0 and not ex_tree and r["mention"] > 0: cls = "FIXTURE_ONLY"
        out.append({
            "path": path, "cls": cls, "tree": "نعم" if ex_tree else "لا",
            "hist": "نعم" if ex_hist else "لا", "fx": "نعم" if r["fixture"] else "لا",
            "read": r["read"], "scan": r["scan"], "copy": r["copy"], "mention": r["mention"],
            "n": r["read"] + r["scan"] + r["copy"] + r["mention"] + r["fixture"],
            "tok": ";".join(sorted(r["tokens"])), "ev": ";".join(r["ev"]),
        })
    out.sort(key=lambda x: (x["path"], x["cls"]))

    # ── فحوص التناقض الآلية ──
    errs = []
    for x in out:
        if x["cls"] == "MENTION_ONLY" and x["tree"] != "نعم": errs.append(f"تناقض: {x['path']} ذكر-فقط بلا وجود")
        if x["cls"] == "ACCESS_EXISTS" and x["tree"] != "نعم": errs.append(f"تناقض: {x['path']} اعتماد بلا وجود")
        if x["cls"] == "ACCESS_MISSING" and x["tree"] == "نعم": errs.append(f"تناقض: {x['path']} مفقود مع وجود")
        if x["cls"] in ("MENTION_ONLY", "MENTION_ABSENT") and (x["read"] + x["scan"] + x["copy"]) > 0:
            errs.append(f"تناقض: {x['path']} ذكر-فقط مع دليل قراءة")
        if not x["ev"]: errs.append(f"صف بلا دليل مصدري: {x['path']}")
    if a.selftest:
        byp = {x["path"]: x for x in out}
        for p, want in [("docs/TRANSPORT.md", "ACCESS_EXISTS"), ("docs/READINESS.md", "ACCESS_EXISTS"),
                        ("docs/external-review/plan.md", "FIXTURE_ONLY"), ("docs/PROJECT_STATUS.md", "ACCESS_MISSING"),
                        ("PROJECT_STATUS.md", "ACCESS_EXISTS")]:
            got = byp.get(p, {}).get("cls", "غائب")
            if got != want: errs.append(f"حالة مرجعية: {p} متوقع {want} وجاء {got}")
    if errs:
        print("فحوص التناقض فشلت:", file=sys.stderr)
        for e in errs: print("  -", e, file=sys.stderr)
        sys.exit(1)

    rows_csv = [[x["path"], x["cls"], x["tree"], x["hist"], x["fx"], x["read"], x["scan"], x["copy"],
                 x["mention"], x["n"], x["tok"], x["ev"]] for x in out]
    header = ["المسار_المحلول", "التصنيف", "في_الشجرة", "في_التاريخ", "دليل_عيّنة", "قراءة", "مسح", "نسخ",
              "ذكر", "الإشارات", "الرموز_المذكورة", "الدليل_المصدري"]
    frag_csv = [[t, v["count"], ";".join(v["ev"])] for t, v in sorted(fragments.items())]

    if a.out == "-":
        w = csv.writer(sys.stdout, lineterminator="\n"); w.writerow(header); w.writerows(rows_csv)
    else:
        with open(a.out, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n"); w.writerow(header); w.writerows(rows_csv)
        with open(a.out.replace(".csv", "_FRAGMENTS.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n"); w.writerow(["الشظية", "الإشارات", "الدليل"]); w.writerows(frag_csv)
    stats = collections.Counter(x["cls"] for x in out)
    print(f"# SHA {sha}", file=sys.stderr)
    print(f"# مسارات محلولة: {len(out)} | شظايا مستبعدة: {len(fragments)} | إشارات خام: {len(hits)}", file=sys.stderr)
    print("# " + " | ".join(f"{k}={v}" for k, v in sorted(stats.items())), file=sys.stderr)

if __name__ == "__main__":
    main()
