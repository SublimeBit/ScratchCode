import sys, re, json, shutil, hashlib, zipfile
from pathlib import Path

ALPHA = "!#%()*+,-./:;=?@[]^_`{|}~ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

class IdGen:
    def __init__(self): self.n = 0
    def next(self):
        self.n += 1
        x, out, b = self.n, [], len(ALPHA)
        while x:
            x, r = divmod(x - 1, b)
            out.append(ALPHA[r])
        return "".join(reversed(out)) # id_ +

def md5_bytes(b): return hashlib.md5(b).hexdigest()
def safe_name(s): return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s).strip() or "unnamed"
def jdumps(obj, readable=False):
    return json.dumps(obj, ensure_ascii=False, indent=2) if readable else json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

TOKEN_RE = re.compile(
    r'(?P<WS>\s+)|'
    r'(?P<COMMENT>//[^\n]*|/\*[\s\S]*?\*/)|' 
    r'(?P<TEXT>\*\*\*\r?\n?([\s\S]*?)\r?\n?\*\*\*)|'
    r'(?P<HASH>#\()|'
    r'(?P<STR>"(?:\\.|[^"\\])*")|'
    r'(?P<NUM>-?\d+(?:\.\d+)?|-?\.\d+)|'
    r'(?P<ID>[A-Za-z_][A-Za-z0-9_.]*)|'
    r'(?P<SYM>[(){}\[\],=])|'
    r'(?P<ERR>.)'
)

def tokenize(text):
    toks, esc_map = [], {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
    for m in TOKEN_RE.finditer(text):
        k = m.lastgroup
        if k in ("WS", "COMMENT"): continue
        ln = text.count("\n", 0, m.start()) + 1
        v = m.group(0)
        if k == "ERR": raise SyntaxError(f"Unexpected char {v!r} at line {ln}")
        if k == "TEXT": v = m.group(4)
        elif k == "STR": v = re.sub(r'\\(.)', lambda x: esc_map.get(x.group(1), x.group(1)), v[1:-1])
        elif k == "NUM": v = float(v) if "." in v else int(v)
        toks.append((k, v, ln))
    toks.append(("EOF", None, text.count("\n") + 1))
    return toks



# ==========================================
# PARSER (.scrcode -> dict AST)
# ==========================================
class Parser:
    def __init__(self, toks, def_name="Stage", def_stage=True):
        self.t, self.p, self.def_name, self.def_stage, self.ay = toks, 0, def_name, def_stage, 50

    def cur(self): return self.t[self.p]
    def eat(self, k=None):
        tk = self.t[self.p]
        if k and tk[0] != k:
            raise SyntaxError(f"Expected {k}, got {tk[0]} ({tk[1]!r}) at line {tk[2]}")
        self.p += 1
        return tk[1]

    def target(self, proj, name, is_stage):
        if name not in proj["targets"]:
            proj["targets"][name] = {"name": name, "is_stage": is_stage, "vars": {}, "lists": {}, "brds": [], "media": [], "others": {}, "scripts": [], "comments": []}
        return proj["targets"][name]

    def parse(self, proj):
        tgt, sec, chain = None, "code", None
        while self.cur()[0] != "EOF":
            if self.cur()[0] == "HASH":
                self.eat("HASH")
                hdr = []
                while self.cur()[0] not in ("SYM", "EOF") or self.cur()[1] != ")":
                    hdr.append(self.t[self.p]); self.p += 1
                self.eat("SYM")
                k0, v0, ln0 = hdr[0]
                if k0 == "ID" and v0 == "Stage":
                    tgt, sec, chain = self.target(proj, "Stage", True), "code", None; continue
                if k0 == "ID" and v0 == "Sprite":
                    tgt, sec, chain = self.target(proj, hdr[1][1], False), "code", None; continue
                if not tgt: tgt = self.target(proj, self.def_name, self.def_stage)
                if k0 == "ID" and v0 in ("data", "media", "others", "extensions", "meta", "comments", "monitors"):
                    sec, chain = v0, None; continue
                if k0 == "ID" and v0 in ("auto", "code"):
                    sec, chain = "code", {"x": 50, "y": self.ay, "blocks": []}; self.ay += 280
                    tgt["scripts"].append(chain); continue
                if k0 == "NUM":
                    y = int(hdr[2][1]) if len(hdr) >= 3 and hdr[1][1] == "," else (int(hdr[1][1]) if len(hdr) >= 2 else 0)
                    sec, chain = "code", {"x": int(v0), "y": y, "blocks": []}
                    tgt["scripts"].append(chain); continue
                raise SyntaxError(f"Bad directive #({v0}) at line {ln0}")

            if not tgt: tgt = self.target(proj, self.def_name, self.def_stage)

            if sec == "data":
                kind, name = self.eat("ID"), self.eat("STR")
                if kind == "var":
                    val = self.lit() if self.cur()[1] == "=" and self.eat() else 0
                    tgt["vars"][name] = val
                elif kind == "list":
                    val = self.lit() if self.cur()[1] == "=" and self.eat() else []
                    tgt["lists"][name] = val
                elif kind == "brd" and name not in tgt["brds"]:
                    tgt["brds"].append(name)
            elif sec == "media":
                kind, name = self.eat("ID"), self.eat("STR")
                opts = {}
                while self.cur()[0] == "ID" and self.cur()[1] != "as":
                    opt_k = self.eat("ID")
                    self.eat("SYM")  # (
                    vals = []
                    while self.cur()[1] != ")":
                        vals.append(self.lit())
                        if self.cur()[1] == ",": self.eat()
                    self.eat("SYM")  # )
                    opts[opt_k] = None if not vals else (vals[0] if len(vals) == 1 else tuple(vals))
                if self.cur()[:2] == ("ID", "as"): self.eat()
                fn = self.eat("STR")
                if self.cur()[1] == ",": self.eat()
                tgt["media"].append((kind, name, fn, opts))
            elif sec == "others":
                k = self.eat("ID"); self.eat("SYM"); tgt["others"][k] = self.lit()
            elif sec == "extensions":
                eid = self.eat("ID")
                url = self.eat("STR") if (self.cur()[:2] == ("ID", "as") and self.eat()) else None
                proj["extensions"][eid] = url
            elif sec == "meta":
                k = self.eat("ID"); self.eat("SYM"); v = self.lit()
                if "." in k:
                    a, b = k.split(".", 1)
                    proj["meta"].setdefault(a, {})[b] = v
                else:
                    proj["meta"][k] = v
            elif sec == "comments":
                self.eat("SYM"); props = {}
                while self.cur()[1] != ")":
                    pk = self.eat("ID"); props[pk] = self.lit()
                    if self.cur()[1] == ",": self.eat()
                self.eat("SYM")
                txt = self.eat("TEXT") if self.cur()[0] == "TEXT" else ("" if self.cur()[:2] == ("ID", "None") and self.eat() else (self.eat("STR") if self.cur()[0] == "STR" else ""))
                tgt["comments"].append((str(props.get("commentId", f"c{len(tgt['comments'])+1}")), props, txt))
            elif sec == "code":
                if not chain:
                    chain = {"x": 50, "y": self.ay, "blocks": []}; self.ay += 280
                    tgt["scripts"].append(chain)
                chain["blocks"].append(self.block())

            elif sec == "monitors":
                op_name = self.eat("ID")
                self.eat("SYM")  # (
                mon = {"opcode": op_name.replace(".", "_")}
                while self.cur()[1] != ")":
                    mk = self.eat("ID")
                    if self.cur()[1] == "=": self.eat()
                    if self.cur()[1] == "{":
                        self.eat("SYM"); pdict = {}
                        while self.cur()[1] != "}":
                            pk = self.eat("ID")
                            if self.cur()[1] == "=": self.eat()
                            pdict[pk] = self.lit()
                            if self.cur()[1] == ",": self.eat()
                        self.eat("SYM"); mon[mk] = pdict
                    else:
                        mon[mk] = self.lit()
                    if self.cur()[1] == ",": self.eat()
                self.eat("SYM")  # )
                if self.cur()[1] == ",": self.eat()
                proj["monitors"].append(mon)

    def lit(self):
        k, v, ln = self.cur()
        if k in ("STR", "NUM"): return self.eat()
        if k == "ID":
            self.eat()
            return {"true": True, "false": False, "null": None, "None": None}.get(v, v)
        if v == "[":
            self.eat(); arr = []
            while self.cur()[1] != "]":
                arr.append(self.lit())
                if self.cur()[1] == ",": self.eat()
            self.eat(); return arr
        raise SyntaxError(f"Bad literal {v!r} at line {ln}")

    def block(self):
        op = self.eat("ID"); self.eat("SYM")
        args = []
        while self.cur()[1] != ")":
            k, v, ln = self.cur()
            if v == "{": args.append((None, self.brace()))
            elif k in ("STR", "NUM"): args.append((None, self.eat()))
            elif k == "ID":
                aname = self.eat()
                ak, av, _ = self.cur()
                if av == "{": aval = self.brace()
                elif ak == "ID" and av in ("var", "list", "brd", "costume"): aval = ("REF", self.eat(), self.eat("STR"))
                else: aval = self.lit()
                args.append((aname, aval))
            if self.cur()[1] == ",": self.eat()
        self.eat("SYM")
        cref = None
        if self.cur()[0] == "HASH" and self.t[self.p + 1][:2] == ("ID", "comment"):
            self.eat(); self.eat(); cref = str(self.lit()); self.eat("SYM")
        return {"op": op, "args": args, "cref": cref}

    def brace(self):
        self.eat("SYM"); blks = []
        while self.cur()[1] != "}":
            blks.append(self.block())
            if self.cur()[1] == ",": self.eat()
        self.eat("SYM"); return blks

# ==========================================
# COMPILER (dict AST -> Scratch project.json)
# ==========================================
SHADOWS = {"procedures.prototype", "sensing.keyoptions", "sensing.touchingobjectmenu", "control.create.clone.of.menu", "looks.costume", "argument.reporter.string.number", "argument.reporter.boolean"}

def compile_project(proj, media_dir=None):
    ids, used_media = IdGen(), {}
    if "Stage" not in proj["targets"]:
        proj["targets"]["Stage"] = {"name": "Stage", "is_stage": True, "vars": {}, "lists": {}, "brds": [], "media": [], "others": {}, "scripts": [], "comments": []}
    ordered = [proj["targets"]["Stage"]] + [t for t in proj["targets"].values() if not t["is_stage"]]

    stage_vars = {k: ids.next() for k in proj["targets"]["Stage"]["vars"]}
    stage_lists = {k: ids.next() for k in proj["targets"]["Stage"]["lists"]}
    brds = {}

    def scan_brds(blks):
        for b in blks:
            for _, v in b["args"]:
                if isinstance(v, tuple) and v[0] == "REF" and v[1] == "brd": brds.setdefault(v[2], ids.next())
                elif isinstance(v, list): scan_brds(v)

    for t in ordered:
        for b in t["brds"]: brds.setdefault(b, ids.next())
        for s in t["scripts"]: scan_brds(s["blocks"])

    def res_var(n, lvars):
        if n in lvars: return lvars[n]
        if n not in stage_vars:
            stage_vars[n] = ids.next()
            proj["targets"]["Stage"]["vars"][n] = 0
        return stage_vars[n]

    def res_list(n, llists):
        if n in llists: return llists[n]
        if n not in stage_lists:
            stage_lists[n] = ids.next()
            proj["targets"]["Stage"]["lists"][n] = []
        return stage_lists[n]

    def enc_in(val, pid, bdict, lvars, llists, c2b, is_sub=False):
        if isinstance(val, list):
            if not val: return [1, None]
            cid = emit_chain(val, pid, bdict, lvars, llists, c2b)
            if is_sub: return [2, cid]
            op0 = val[0]["op"]
            return [1, cid] if (op0 in SHADOWS or ".menu." in op0) else [3, cid, [10, ""]]
        if isinstance(val, tuple) and val[0] == "REF":
            rt, rn = val[1], val[2]
            if rt == "var": return [3, [12, rn, res_var(rn, lvars)], [10, ""]]
            if rt == "list": return [3, [13, rn, res_list(rn, llists)], [10, ""]]
            if rt == "brd": return [1, [11, rn, brds.setdefault(rn, ids.next())]]
        s = str(val)
        return [1, [4, s]] if re.fullmatch(r"-?\d+(?:\.\d+)?|-?\.\d+", s) else [1, [10, s]]

    def emit_chain(blks, pid, bdict, lvars, llists, c2b, pos=None):
        first, prev = None, pid
        for i, b in enumerate(blks):
            bid = ids.next()
            if not first: first = bid
            if prev in bdict and i > 0: bdict[prev]["next"] = bid
            if b["cref"]: c2b[b["cref"]] = bid
            top = (i == 0 and pid is None and pos is not None)
            op = b["op"]
            bj = {
                "opcode": op.replace(".", "_"),
                "next": None,
                "parent": prev,
                "inputs": {},
                "fields": {},
                "shadow": (op in SHADOWS or ".menu." in op),
                "topLevel": top
            }
            if top: bj["x"], bj["y"] = pos
            bdict[bid] = bj

            if op == "procedures.prototype":
                pc, aids, anames, adefs = "", [], [], []
                for ak, av in b["args"]:
                    if ak == "proccode": pc = str(av)
                    elif isinstance(av, list) and av:
                        sid = emit_chain([av[0]], bid, bdict, lvars, llists, c2b)
                        aid = ids.next(); aids.append(aid)
                        anames.append(str(av[0]["args"][0][1]) if av[0]["args"] else "")
                        adefs.append("false" if "boolean" in av[0]["op"] else "")
                        bj["inputs"][aid] = [1, sid]
                bj["mutation"] = {
                    "tagName": "mutation", "children": [], "proccode": pc,
                    "argumentids": json.dumps(aids),
                    "argumentnames": json.dumps(anames, ensure_ascii=False),
                    "argumentdefaults": json.dumps(adefs), "warp": "false"
                }
            elif op == "procedures.call":
                pc, cvals = "", []
                for ak, av in b["args"]:
                    if ak == "proccode": pc = str(av)
                    else: cvals.append(av)
                aids = [ids.next() for _ in cvals]
                for aid, cv in zip(aids, cvals):
                    bj["inputs"][aid] = enc_in(cv, bid, bdict, lvars, llists, c2b)
                bj["mutation"] = {
                    "tagName": "mutation", "children": [], "proccode": pc,
                    "argumentids": json.dumps(aids), "warp": "false"
                }
            else:
                for ak, av in b["args"]:
                    if not ak: continue
                    if ak.isupper():
                        if isinstance(av, tuple) and av[0] == "REF":
                            rt, rn = av[1], av[2]
                            rid = res_var(rn, lvars) if rt == "var" else (
                                res_list(rn, llists) if rt == "list" else (
                                    brds.setdefault(rn, ids.next()) if rt == "brd" else None
                                )
                            )
                            bj["fields"][ak] = [rn, rid]
                        else:
                            bj["fields"][ak] = [str(av), None]
                    else:
                        bj["inputs"][ak.upper()] = enc_in(av, bid, bdict, lvars, llists, c2b, ak.startswith("substack"))
            prev = bid
        return first
    
    sp_vars, sp_lists = {}, {}
    targets_out = []
    for t in ordered:
        lvars = dict(stage_vars) if t["is_stage"] else {k: ids.next() for k in t["vars"]}
        llists = dict(stage_lists) if t["is_stage"] else {k: ids.next() for k in t["lists"]}
        if not t["is_stage"]:
            sp_vars[t["name"]] = lvars
            sp_lists[t["name"]] = llists

        bdict, c2b = {}, {}
        for s in t["scripts"]:
            emit_chain(s["blocks"], None, bdict, lvars, llists, c2b, (s["x"], s["y"]))

        costumes, sounds = [], []
        for kind, name, fn, opts in t["media"]:
            ext = Path(fn).suffix.lstrip(".").lower() or ("wav" if kind == "sound" else "svg")
            cand = (media_dir / fn) if media_dir else None
            if cand and cand.is_file():
                h = md5_bytes(cand.read_bytes()); md5ext = f"{h}.{ext}"; used_media[md5ext] = cand
            elif re.fullmatch(r"[0-9a-fA-F]{32}", Path(fn).stem):
                h = Path(fn).stem.lower(); md5ext = f"{h}.{ext}"
            else:
                print(f'WARN: Media file "{fn}" not found in media/ (for "{name}")')
                h = md5_bytes(fn.encode()); md5ext = f"{h}.{ext}"

            if kind == "sound":
                sounds.append({
                    "name": name, "assetId": h, "dataFormat": ext,
                    "format": opts.get("format") if opts.get("format") is not None else "",
                    "rate": opts.get("rate") if opts.get("rate") is not None else 44100,
                    "sampleCount": opts.get("sampleCount") if opts.get("sampleCount") is not None else 1024,
                    "md5ext": md5ext
                })
            else:
                rc = opts.get("rotationCenter")
                rx, ry = rc if isinstance(rc, tuple) and len(rc) >= 2 else (0, 0)
                cobj = {
                    "name": name, "assetId": h, "dataFormat": ext, "md5ext": md5ext,
                    "rotationCenterX": rx, "rotationCenterY": ry
                }
                if opts.get("bitmapResolution") is not None:
                    cobj["bitmapResolution"] = opts["bitmapResolution"]
                elif ext in ("png", "jpg", "jpeg"):
                    cobj["bitmapResolution"] = 1
                costumes.append(cobj)
        if not costumes:
            if t["is_stage"]:
                box_svg = (
                    b'<svg version="1.1" xmlns="http://www.w3.org/2000/svg" '
                    b'width="480" height="360" viewBox="0,0,480,360"></svg>'
                )
                rc_x, rc_y = 240, 180
            else:
                box_svg = (
                    b'<svg version="1.1" xmlns="http://www.w3.org/2000/svg" '
                    b'width="40" height="40" viewBox="0,0,40,40">'
                    b'<g><rect x="0" y="0" width="40" height="40" rx="8" fill="#4c97ff"/></g></svg>'
                )
                rc_x, rc_y = 20, 20
            h = md5_bytes(box_svg)
            md5ext = f"{h}.svg"
            used_media[md5ext] = box_svg
            costumes.append({
                "name": "costume1", "assetId": h, "dataFormat": "svg",
                "md5ext": md5ext, "rotationCenterX": rc_x, "rotationCenterY": rc_y
            })
        comms = {
            ids.next(): {
                "blockId": c2b.get(cid), "x": p.get("x", 0), "y": p.get("y", 0),
                "width": p.get("width", 200), "height": p.get("height", 200),
                "minimized": bool(p.get("minimized", False)), "text": txt
            }
            for cid, p, txt in t["comments"]
        }
        o = t["others"]
        tobj = {
            "isStage": t["is_stage"], "name": t["name"],
            "variables": {lvars[k]: [k, v] for k, v in t["vars"].items()},
            "lists": {llists[k]: [k, v] for k, v in t["lists"].items()},
            "broadcasts": {v: k for k, v in brds.items()} if t["is_stage"] else {},
            "blocks": bdict, "comments": comms,
            "currentCostume": o.get("currentCostume", 0),
            "costumes": costumes, "sounds": sounds,
            "volume": o.get("volume", 100),
            "layerOrder": o.get("layerOrder", 0 if t["is_stage"] else 1)
        }
        if t["is_stage"]:
            tobj.update({
                "tempo": o.get("tempo", 60),
                "videoTransparency": o.get("videoTransparency", 50),
                "videoState": o.get("videoState", "on"),
                "textToSpeechLanguage": o.get("textToSpeechLanguage")
            })
        else:
            tobj.update({
                "visible": o.get("visible", True), "x": o.get("x", 0), "y": o.get("y", 0),
                "size": o.get("size", 100), "direction": o.get("direction", 90),
                "draggable": o.get("draggable", False),
                "rotationStyle": o.get("rotationStyle", "all around")
            })
            tobj.update(o)
        targets_out.append(tobj)
        
    monitors_out = []
    for m in proj["monitors"]:
        op = m.get("opcode", "")
        sp = m.get("spriteName")
        params = m.get("params", {})
        is_list = (op == "data_listcontents")

        # Авто-подбор id по правилам Scratch 3.0
        if "id" in m:
            mid = m["id"]
        elif op == "data_variable" and "VARIABLE" in params:
            vn = params["VARIABLE"]
            mid = (sp_vars.get(sp, {}).get(vn) if sp else None) or stage_vars.get(vn) or ids.next()
        elif is_list and "LIST" in params:
            ln = params["LIST"]
            mid = (sp_lists.get(sp, {}).get(ln) if sp else None) or stage_lists.get(ln) or ids.next()
        elif op == "sensing_answer":
            mid = "answer"
        elif sp:
            mid = f"{sp}_{op}"
        else:
            mid = op or ids.next()

        mobj = {
            "id": mid,
            "mode": "list" if is_list else "default",
            "opcode": op,
            "params": params,
            "spriteName": sp,
            "value": [] if is_list else 0,
            "width": 100 if is_list else 0,
            "height": 106 if is_list else 0,
            "x": 5,
            "y": 5,
            "visible": True,
        }
        if not is_list:
            mobj.update({"sliderMin": 0, "sliderMax": 100, "isDiscrete": True})
        mobj.update(m)
        monitors_out.append(mobj)

    eurls = {k: v for k, v in proj["extensions"].items() if v}
    if eurls: proj["meta"]["extensionURLs"] = eurls
    return {
        "targets": targets_out, "monitors": monitors_out,
        "extensions": list(proj["extensions"].keys()), "meta": proj["meta"]
    }, used_media



# ==========================================
# DECOMPILER (project.json -> .scrcode)
# ==========================================
def esc(s):
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

def fmt(v):
    if v is None: return "null"
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, (int, float)): return str(v)
    if isinstance(v, list):
        items = [fmt(x) for x in v]
        inline = "[" + ", ".join(items) + "]"
        if len(items) <= 6 and len(inline) <= 60:
            return inline
        rows = [", ".join(items[i:i + 6]) for i in range(0, len(items), 6)]
        return "[\n\t" + ",\n\t".join(rows) + "\n]"
    return f'"{esc(v)}"'


def decompile_project(data):
    out = []
    for t in data.get("targets", []):
        is_st = bool(t.get("isStage"))
        name = "Stage" if is_st else str(t.get("name", "Sprite"))
        L = ["#(Stage)" if is_st else f'#(Sprite "{esc(name)}")', ""]

        if t.get("variables") or t.get("lists") or t.get("broadcasts"):
            L.append("#(data)")
            for k, v in t.get("variables", {}).values(): L.append(f'var "{esc(k)}" = {fmt(v)}')
            for k, v in t.get("lists", {}).values(): L.append(f'list "{esc(k)}" = {fmt(v)}')
            for b in t.get("broadcasts", {}).values(): L.append(f'brd "{esc(b)}"')
            L.append("")

        cs, ss = t.get("costumes", []), t.get("sounds", [])
        if cs or ss:
            L.append("#(media)")
            for c in cs:
                p = [f'costume "{esc(c["name"])}"']
                if "rotationCenterX" in c or "rotationCenterY" in c:
                    p.append(f'rotationCenter({c.get("rotationCenterX", 0)}, {c.get("rotationCenterY", 0)})')
                if "bitmapResolution" in c:
                    p.append(f'bitmapResolution({c["bitmapResolution"]})')
                p.append(f'as "{esc(c["md5ext"])}"')
                L.append(" ".join(p))
            for s in ss:
                p = [f'sound "{esc(s["name"])}"']
                if "format" in s: p.append(f'format({fmt(s["format"])})')
                if "rate" in s: p.append(f'rate({s["rate"]})')
                if "sampleCount" in s: p.append(f'sampleCount({s["sampleCount"]})')
                p.append(f'as "{esc(s["md5ext"])}"')
                L.append(" ".join(p))
            L.append("")


        SKIP_KEYS = {"isStage", "name", "variables", "lists", "broadcasts", "blocks", "comments", "costumes", "sounds"}
        others = [(k, v) for k, v in t.items() if k not in SKIP_KEYS]
        if others:
            L.append("#(others)")
            for k, v in others: L.append(f"{k} = {fmt(v)}")
            L.append("")
            

        if is_st:
            exts, eurls = data.get("extensions", []), data.get("meta", {}).get("extensionURLs", {})
            if exts:
                L.append("#(extensions)")
                for e in exts: L.append(f'{e} as "{esc(eurls[e])}"' if e in eurls else e)
                L.append("")
            if data.get("monitors"):
                L.append("#(monitors)\n")
                for m in data["monitors"]:
                    op = m.get("opcode", "unknown").replace("_", ".")
                    mp = []
                    for mk, mv in m.items():
                        if mk in ("id", "opcode"):
                            continue
                        if isinstance(mv, dict):
                            mp.append(f"{mk} {{{', '.join(f'{pk} {fmt(pv)}' for pk, pv in mv.items())}}}")
                        else:
                            mp.append(f"{mk} {fmt(mv)}")
                    L.append(f"{op}(\n\t" + ",\n\t".join(mp) + "\n)\n")
                    
            if data.get("meta"):
                L.append("#(meta)")
                for mk, mv in data["meta"].items():
                    if mk == "extensionURLs": continue
                    if isinstance(mv, dict):
                        for sk, sv in mv.items(): L.append(f"{mk}.{sk} = {fmt(sv)}")
                    else: L.append(f"{mk} = {fmt(mv)}")
                L.append("")

        blks, comms = t.get("blocks", {}), t.get("comments", {})
        b2c = {c["blockId"]: f"c{i+1}" for i, c in enumerate(comms.values()) if c.get("blockId")}

        def dec_in(iv, ind, is_sub=False):
            if not isinstance(iv, list) or len(iv) < 2:
                return '""'
            p = iv[1]
            if isinstance(p, str) and p in blks:
                sub = []
                dec_chain(p, sub, ind + 1)
                return "{" + sub[0].strip() + "}" if (len(sub) == 1 and not is_sub) else "{\n" + "\n".join(sub) + "\n" + ("\t" * ind) + "}"
            if isinstance(p, list) and len(p) >= 2:
                return {
                    11: f'brd "{esc(p[1])}"',
                    12: f'var "{esc(p[1])}"',
                    13: f'list "{esc(p[1])}"'
                }.get(p[0], f'"{esc(p[1])}"')
            return "{}" if p is None else f'"{esc(p)}"'

        def dec_chain(sid, lines, ind):
            pad = "\t" * ind
            while sid and sid in blks and isinstance(blks[sid], dict):
                b = blks[sid]
                op = b.get("opcode", "").replace("_", ".")
                parts = []
                if op in ("procedures.prototype", "procedures.call"):
                    mut = b.get("mutation", {})
                    parts.append(f'proccode "{esc(mut.get("proccode", ""))}"')
                    for aid in json.loads(mut.get("argumentids", "[]")):
                        if aid in b.get("inputs", {}):
                            parts.append(dec_in(b["inputs"][aid], ind))
                else:
                    ftypes = {"VARIABLE": "var", "LIST": "list", "BROADCAST_OPTION": "brd", "COSTUME": "costume"}
                    for fk, fv in b.get("fields", {}).items():
                        rv = fv[0] if isinstance(fv, list) else fv
                        parts.append(f'{fk} {ftypes[fk]} "{esc(rv)}"' if fk in ftypes else f'{fk} "{esc(rv)}"')
                    for ik, iv in b.get("inputs", {}).items():
                        ln = ik.lower()
                        parts.append(f"{ln} {dec_in(iv, ind, ln.startswith('substack'))}")
                parts = [x for x in parts if x]
                suf = f"  #(comment {b2c[sid]})" if sid in b2c else ""
                inline = f"{op}({', '.join(parts)})"
                if len(parts) > 2 or len(inline) > 90:
                    inner = (",\n" + pad + "\t").join(parts)
                    lines.append(f"{pad}{op}(\n{pad}\t{inner}\n{pad}){suf}")
                else:
                    lines.append(f"{pad}{inline}{suf}")

                sid = b.get("next")

        for bid, b in blks.items():
            if isinstance(b, dict) and b.get("topLevel"):
                L.append(f"#({int(b.get('x', 0))}, {int(b.get('y', 0))})")
                dec_chain(bid, L, 0)
                L.append("")

        if comms:
            L.append("#(comments)")
            for i, c in enumerate(comms.values()):
                idp = f", commentId c{i+1}" if c.get("blockId") else ""
                L.append(f"(x {c.get('x', 0)}, y {c.get('y', 0)}, width {c.get('width', 200)}, height {c.get('height', 200)}, minimized {c.get('minimized', False)}{idp})")
                L.extend(["***", c["text"], "***", ""] if c.get("text") else ["None", ""])

        out.append((name, is_st, "\n".join(L).rstrip() + "\n"))
    return out


# ==========================================
# CLI (comp / decomp / file)
# ==========================================
def main():
    if len(sys.argv) < 2:
        print("Usage: scrcode <comp|decomp|file-md5> [src] [dst] [--project] [--onefile] [--withoutMedia] [-r]")
        return

    cmd, rest = sys.argv[1].lower(), sys.argv[2:]
    flags = {a for a in rest if a.startswith("-")}
    pos = [a for a in rest if not a.startswith("-")]
    readable = "-r" in flags

    if cmd == "file-md5":
        src = Path(pos[0]).resolve()
        dst = src.parent / f"{md5_bytes(src.read_bytes())}{src.suffix.lower()}"
        shutil.copy2(src, dst)
        print(dst.name)

    elif cmd == "comp":
        src = Path(pos[0]).resolve() if pos else next(
            (p for p in [Path.cwd()] + [d for d in Path.cwd().iterdir() if d.is_dir()]
             if (p / "Stage.scrcode").exists() or (p / "main.scrcode").exists()), None
        )
        if not src:
            sys.exit("ERROR: Project dir not found")
        out = Path(pos[1]).resolve() if len(pos) > 1 else src.parent / f"{src.name}.sb3"
        proj = {"targets": {}, "extensions": {}, "monitors": [], "meta": {"semver": "3.0.0", "vm": "0.2.0", "agent": ""}}

        for f in sorted(src.glob("*.scrcode"), key=lambda x: (0 if x.stem.lower() in ("stage", "main") else 1, x.name)):
            try:
                Parser(
                    tokenize(f.read_text("utf-8")),
                    "Stage" if f.stem.lower() == "stage" else f.stem,
                    f.stem.lower() == "stage"
                ).parse(proj)
            except SyntaxError as e:
                sys.exit(f"SyntaxError in {f.name}: {e}")


        pjson, umedia = compile_project(proj, src / "media" if (src / "media").exists() else None)
        if "--project" in flags:
            (src / "project.json").write_text(jdumps(pjson, readable), "utf-8")
            print("OK: project.json")
            return

        is_sp3 = out.suffix.lower() == ".sprite3"
        data_str = jdumps([t for t in pjson["targets"] if not t["isStage"]][0] if is_sp3 else pjson, readable)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr("sprite.json" if is_sp3 else "project.json", data_str.encode("utf-8"))
            for mname, rpath in umedia.items():
                zf.writestr(mname, rpath) if isinstance(rpath, bytes) else zf.write(rpath, mname)

        print(f"OK: {out}")

    elif cmd == "decomp":
        arc = Path(pos[0]).resolve() if pos else next(
            (p for ext in ("*.sb3", "*.sprite3") for p in Path.cwd().glob(ext)), None
        )
        if not arc:
            sys.exit("ERROR: Archive not found")
        out = (
            Path(pos[1]).resolve().parent / Path(pos[1]).stem
            if Path(pos[1]).suffix in (".sb3", ".sprite3")
            else Path(pos[1]).resolve()
        ) if len(pos) > 1 else arc.parent / arc.stem
        out.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(arc, "r") as zf:
            raw = (
                json.loads(zf.read("project.json").decode("utf-8"))
                if "project.json" in zf.namelist()
                else {"targets": [json.loads(zf.read("sprite.json").decode("utf-8"))]}
            )
            if "--project" in flags or readable:
                (out / "project.json").write_text(jdumps(raw, readable), "utf-8")
            if "--withoutMedia" not in flags:
                (out / "media").mkdir(exist_ok=True)
                for n in zf.namelist():
                    if n not in ("project.json", "sprite.json") and not n.endswith("/"):
                        (out / "media" / Path(n).name).write_bytes(zf.read(n))

        res = decompile_project(raw)
        if "--onefile" in flags:
            (out / "main.scrcode").write_text("\n\n".join(c for _, _, c in res), "utf-8")
            print(f"OK: {out / 'main.scrcode'}")
            return

        used = set()
        for name, is_st, code in res:
            base = safe_name(name)
            fn = "Stage.scrcode" if is_st else ("stage.scrcode" if base.lower() == "stage" else f"{base}.scrcode")
            if not is_st and base.lower() == "stage":
                print(f'WARN: Sprite "{name}" renamed to stage.scrcode')
            if fn in used:
                i = 2
                while f"{base}_{i}.scrcode" in used:
                    i += 1
                print(f'WARN: Duplicate "{fn}" -> "{base}_{i}.scrcode"')
                fn = f"{base}_{i}.scrcode"
            used.add(fn)
            (out / fn).write_text(code, "utf-8")
        print(f"OK: {out}")


if __name__ == "__main__":
    main()