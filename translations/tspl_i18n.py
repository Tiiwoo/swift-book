#!/usr/bin/env python3
"""
中英双语版《The Swift Programming Language》维护工具。

TSPL.docc 始终与 Apple/swiftlang 上游保持一致；中文翻译以 gettext PO 文件
的形式保存在 translations/zh-Hans/ 下，每个英文 Markdown 段落（块）对应一个条目。

子命令：
  import-legacy  从 SwiftGG 中文版仓库导入已有译文（按块对齐），再合并到当前英文版
  update         上游同步后重新提取英文段落，并把已有译文合并进去（改动的段落标记 fuzzy）
  build          生成逐段对照的双语 DocC 目录（默认 TSPL-zh-Hans.docc）
  stats          显示各章节翻译进度

只依赖 Python 3 标准库。
"""

import argparse
import difflib
import hashlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "TSPL.docc")
PO_DIR = os.path.join(ROOT, "translations", "zh-Hans")
DEFAULT_OUT = os.path.join(ROOT, "site", "build", "TSPL-zh-Hans.docc")
# 构建时生成、未纳入版本控制的文件
SKIP_FILES = {"ReferenceManual/SummaryOfTheGrammar.md"}
FUZZY_THRESHOLD = 0.75
SEPARATOR = "<!-- zh-Hans -->"


# ---------------------------------------------------------------------------
# Markdown 分块
# ---------------------------------------------------------------------------

def split_blocks(text):
    """把 Markdown 按空行切成块；围栏代码块和 HTML 注释整体作为一块。

    返回 [(起始行号, 块文本)]。"""
    blocks, cur, start = [], [], 0
    fence = comment = False

    def flush():
        if cur:
            blocks.append((start, "\n".join(cur)))
            cur.clear()

    for i, line in enumerate(text.split("\n"), 1):
        s = line.strip()
        if fence or comment:
            cur.append(line)
            if fence and s.startswith("```"):
                fence = False
                flush()
            elif comment and "-->" in line:
                comment = False
                flush()
            continue
        if s.startswith("```") or s.startswith("<!--"):
            flush()
            start = i
            cur.append(line)
            if s.startswith("```"):
                fence = True
            elif "-->" not in line:
                comment = True
            else:
                flush()
            continue
        if not s:
            flush()
            continue
        if not cur:
            start = i
        cur.append(line)
    flush()
    return blocks


def block_kind(b):
    s = b.lstrip()
    if s.startswith("```"):
        return "C"
    if s.startswith("<!--") or re.fullmatch(r"(<(?!doc:)[^>]*>\s*)+", s):
        return "X"
    if s.startswith("#"):
        return "H%d" % (len(s) - len(s.lstrip("#")))
    if s.startswith(">"):
        return "G" if "→" in s else "Q"
    if re.match(r"([-*+]|\d+\.)\s", s):
        return "L"
    if s.startswith("|"):
        return "T"
    if s.startswith("@") or s.startswith("}") or s.startswith("!["):
        return "D"
    if all(re.match(r"\[[^\]]+\]:\s*\S+", l.strip()) for l in s.split("\n")):
        return "D"  # 链接引用定义
    return "P"


def translatable(b):
    """是否需要翻译：排除代码、注释、语法、指令以及只有链接/代码的块。"""
    if block_kind(b) in ("C", "X", "G", "D"):
        return False
    t = re.sub(r"`[^`]*`|<doc:[^>]*>|<[^>]+>|\[[^\]]*\]\([^)]*\)", "", b)
    return re.search(r"[A-Za-z]{2}", t) is not None


def norm(s):
    return " ".join(s.split())


def code_signature(b):
    """代码块签名：去掉注释和字符串，便于在中英文之间对齐。"""
    lines = []
    for l in b.split("\n")[1:-1]:
        l = re.sub(r"//.*", "", l)
        l = re.sub(r'"[^"]*"', '""', l)
        if l.strip():
            lines.append(norm(l))
    return hashlib.md5("\n".join(lines).encode()).hexdigest()[:10]


def align_signature(b):
    k = block_kind(b)
    if k == "C":
        return "C" + code_signature(b)
    if k == "X":
        return "X" + hashlib.md5(norm(b).encode()).hexdigest()[:10]
    if k == "G":
        rules = [l for l in b.split("\n") if "→" in l]
        return "G" + hashlib.md5(norm("\n".join(rules)).encode()).hexdigest()[:10]
    return k


# ---------------------------------------------------------------------------
# PO 文件读写（最小实现，兼容 gettext / Poedit / Weblate）
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    msgid: str
    msgstr: str = ""
    refs: list = field(default_factory=list)
    fuzzy: bool = False
    previous: str = ""
    obsolete: bool = False


def po_escape(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")


def po_unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(n, n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def po_string(keyword, s, prefix=""):
    if "\n" not in s:
        return f'{prefix}{keyword} "{po_escape(s)}"\n'
    lines = s.split("\n")
    out = f'{prefix}{keyword} ""\n'
    for i, l in enumerate(lines):
        nl = "\\n" if i < len(lines) - 1 else ""
        out += f'{prefix}"{po_escape(l)}{nl}"\n'
    return out


PO_HEADER = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Project-Id-Version: The Swift Programming Language\\n"\n'
    '"Language: zh_Hans\\n"\n'
    '"Language-Team: zh-Hans\\n"\n'
    '"Last-Translator: \\n"\n'
    '"PO-Revision-Date: \\n"\n'
    '"MIME-Version: 1.0\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Content-Transfer-Encoding: 8bit\\n"\n'
)


def write_po(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(PO_HEADER)
        for e in entries:
            f.write("\n")
            p = "#~ " if e.obsolete else ""
            if e.refs and not e.obsolete:
                f.write("#: " + " ".join(e.refs) + "\n")
            if e.fuzzy:
                f.write("#, fuzzy\n")
            if e.previous and e.fuzzy:
                f.write(po_string("msgid", e.previous, "#| "))
            f.write(po_string("msgid", e.msgid, p))
            f.write(po_string("msgstr", e.msgstr, p))


def read_po(path):
    entries = []
    if not os.path.exists(path):
        return entries
    cur, field_, target = None, None, None

    def new():
        return {"refs": [], "fuzzy": False, "obsolete": False,
                "msgid": None, "msgstr": "", "previous": ""}

    def finish():
        if cur and cur["msgid"] is not None and cur["msgid"] != "":
            entries.append(Entry(cur["msgid"], cur["msgstr"], cur["refs"],
                                 cur["fuzzy"], cur["previous"], cur["obsolete"]))

    cur = new()
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            obsolete = line.startswith("#~")
            if obsolete:
                line = line[2:].lstrip()
            prev = line.startswith("#|")
            if prev:
                line = line[2:].lstrip()
            if line.startswith("#:"):
                if cur["msgid"] is not None:
                    finish(); cur = new()
                cur["refs"] += line[2:].split()
                continue
            if line.startswith("#,"):
                if cur["msgid"] is not None:
                    finish(); cur = new()
                cur["fuzzy"] = "fuzzy" in line
                continue
            if line.startswith("#"):
                continue
            m = re.match(r'(msgid|msgstr|msgctxt)\s+"(.*)"$', line)
            if m:
                kw, val = m.group(1), po_unescape(m.group(2))
                if prev:
                    if cur["msgid"] is not None:
                        finish(); cur = new()
                    cur["previous"] = val
                    target = "previous"
                    continue
                if kw == "msgid":
                    if cur["msgid"] is not None:
                        finish(); cur = new()
                    cur["msgid"] = val
                    cur["obsolete"] = obsolete
                    target = "msgid"
                elif kw == "msgstr":
                    cur["msgstr"] = val
                    target = "msgstr"
                else:
                    target = None
                continue
            m = re.match(r'"(.*)"$', line)
            if m and target:
                cur[target] += po_unescape(m.group(1))
    finish()
    return entries


# ---------------------------------------------------------------------------
# 提取与合并
# ---------------------------------------------------------------------------

def md_files(base):
    out = []
    for d, _, fs in os.walk(base):
        for f in fs:
            if f.endswith(".md"):
                rel = os.path.relpath(os.path.join(d, f), base)
                if rel not in SKIP_FILES:
                    out.append(rel)
    return sorted(out)


def po_path(rel):
    return os.path.join(PO_DIR, rel[:-3] + ".po")


def extract(rel, text):
    """提取一个英文文件中的可翻译块，相同文本合并为一个条目。"""
    entries, index = [], {}
    for line, b in split_blocks(text):
        if not translatable(b):
            continue
        ref = f"{rel}:{line}"
        if b in index:
            index[b].refs.append(ref)
        else:
            e = Entry(b, refs=[ref])
            index[b] = e
            entries.append(e)
    return entries


class Memory:
    """翻译记忆：已有的 英文→中文 对，用于合并时精确/模糊匹配。"""

    def __init__(self):
        self.exact = {}      # 规范化英文 -> (msgstr, fuzzy, previous)
        self.by_file = {}    # 文件 -> [(英文原文, msgstr)]

    def add(self, rel, msgid, msgstr, fuzzy, previous=""):
        if not msgstr:
            return
        k = norm(msgid)
        if k not in self.exact or (self.exact[k][1] and not fuzzy):
            self.exact[k] = (msgstr, fuzzy, previous if fuzzy else "")
        self.by_file.setdefault(rel, []).append((msgid, msgstr))

    def lookup(self, rel, msgid):
        k = norm(msgid)
        if k in self.exact:
            return self.exact[k]
        best, score = None, FUZZY_THRESHOLD
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(k)
        for old, s in self.by_file.get(rel, []):
            sm.set_seq1(norm(old))
            if sm.real_quick_ratio() < score or sm.quick_ratio() < score:
                continue
            r = sm.ratio()
            if r > score:
                best, score = (old, s), r
        if best:
            return best[1], True, best[0]
        return "", False, ""


def merge(rel, text, memory, old_entries=()):
    entries = extract(rel, text)
    for e in entries:
        e.msgstr, e.fuzzy, e.previous = memory.lookup(rel, e.msgid)
    # 保留不再使用的旧译文（#~），避免段落被删除或移动后译文丢失
    live = {norm(e.msgid) for e in entries}
    obsolete = []
    for o in old_entries:
        if o.msgstr and norm(o.msgid) not in live:
            o.obsolete, o.fuzzy, o.previous, o.refs = True, False, "", []
            obsolete.append(o)
    return entries + obsolete


def load_memory():
    memory, olds = Memory(), {}
    for d, _, fs in os.walk(PO_DIR):
        for f in fs:
            if f.endswith(".po"):
                p = os.path.join(d, f)
                rel = os.path.relpath(p, PO_DIR)[:-3] + ".md"
                olds[rel] = read_po(p)
                for e in olds[rel]:
                    memory.add(rel, e.msgid, e.msgstr, e.fuzzy, e.previous)
    return memory, olds


def cmd_update(args):
    memory, olds = load_memory()
    for rel in md_files(SRC):
        with open(os.path.join(SRC, rel), encoding="utf-8") as f:
            text = f.read()
        write_po(po_path(rel), merge(rel, text, memory, olds.get(rel, ())))
    cmd_stats(args)


# ---------------------------------------------------------------------------
# 导入 SwiftGG 中文版
# ---------------------------------------------------------------------------

def git_show(ref, path):
    r = subprocess.run(["git", "-C", ROOT, "show", f"{ref}:{path}"],
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def align(en_text, zh_text):
    """按块对齐英文与中文，返回 [(英文块, 中文块, 是否需复核)]。"""
    en = [b for _, b in split_blocks(en_text)]
    zh = [b for _, b in split_blocks(zh_text)]
    se = [align_signature(b) for b in en]
    sz = [align_signature(b) for b in zh]
    pairs = []

    def pair(i, j, fuzzy):
        if translatable(en[i]) and block_kind(en[i]) == block_kind(zh[j]):
            # 英文里的行内代码在译文中一个都找不到时，多半是错位，标记需复核
            a = set(re.findall(r"`([^`]+)`", en[i]))
            b = set(re.findall(r"`([^`]+)`", zh[j]))
            if len(a) >= 2 and not a & b:
                fuzzy = True
            pairs.append((en[i], zh[j], fuzzy))

    sm = difflib.SequenceMatcher(None, se, sz, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                pair(i1 + k, j1 + k, False)
        elif op == "replace":
            # 块数相同时逐一配对；否则只在类型序列一致的部分配对，并标记需复核
            if i2 - i1 == j2 - j1:
                for k in range(i2 - i1):
                    pair(i1 + k, j1 + k, False)
                continue
            ke = [block_kind(b) for b in en[i1:i2]]
            kz = [block_kind(b) for b in zh[j1:j2]]
            sub = difflib.SequenceMatcher(None, ke, kz, autojunk=False)
            for op2, a1, a2, b1, b2 in sub.get_opcodes():
                if op2 == "equal" or (op2 == "replace" and a2 - a1 == b2 - b1):
                    for k in range(a2 - a1):
                        pair(i1 + a1 + k, j1 + b1 + k, True)
    return pairs


def cmd_import_legacy(args):
    zh_root = os.path.join(os.path.abspath(args.zh_repo), "TSPL.docc")
    # 已有的 PO 译文优先，SwiftGG 译文只用来补充空缺
    memory, olds = load_memory()
    total = fuzzy = 0
    for rel in md_files(SRC):
        zp = os.path.join(zh_root, rel)
        en_old = git_show(args.en_ref, "TSPL.docc/" + rel)
        if not os.path.exists(zp) or en_old is None:
            continue
        with open(zp, encoding="utf-8") as f:
            zh_text = f.read()
        for en_b, zh_b, fz in align(en_old, zh_text):
            memory.add(rel, en_b, zh_b, fz)
            total += 1
            fuzzy += fz
    print(f"从 {args.zh_repo} 对齐了 {total} 段译文（其中 {fuzzy} 段对齐不确定，已标记 fuzzy）")
    for rel in md_files(SRC):
        with open(os.path.join(SRC, rel), encoding="utf-8") as f:
            text = f.read()
        write_po(po_path(rel), merge(rel, text, memory, olds.get(rel, ())))
    cmd_stats(args)


# ---------------------------------------------------------------------------
# 生成双语 DocC
# ---------------------------------------------------------------------------

def anchor_key(s):
    return re.sub(r"[\W_]+", "", s.lstrip("#").strip()).lower()


def heading_text(b):
    return b.strip().lstrip("#").strip()


def render(rel, text, table, include_fuzzy, anchors):
    out, seen_h1, abstract_pending, in_topics = [], False, False, False
    for _, b in split_blocks(text):
        zh = ""
        if translatable(b):
            e = table.get(b)
            if e and e.msgstr and (include_fuzzy or not e.fuzzy):
                zh = fix_links(e.msgstr, b, anchors)
        kind = block_kind(b)
        if kind == "H1" and not seen_h1:
            seen_h1 = True
            abstract_pending = True
            # 页面标题保持英文，浏览器标签页标题与 docs.swift.org 一致
            out.append(b)
            continue
        if abstract_pending and kind == "P":
            # 第一段是 DocC 的摘要，只能有一个段落
            abstract_pending = False
            out.append(b + ("\n" + zh if zh else ""))
            continue
        if kind not in ("X", "D"):
            abstract_pending = False
        if kind == "H2":
            in_topics = heading_text(b) in ("Topics", "See Also")
            if in_topics:
                out.append(b)  # DocC 的特殊标题，不能重复
                continue
        if in_topics and kind.startswith("H"):
            # Topics 中的分组标题合并成一行，避免出现空分组
            out.append(b + (f" {heading_text(zh)}" if zh else ""))
            continue
        out.append(b)
        if zh and kind.startswith("H") and heading_text(zh) == heading_text(b):
            continue  # 标题保留英文原样时不再重复
        if zh:
            out.append(SEPARATOR)
            out.append(zh)
    return "\n\n".join(out) + "\n"


LINK_RE = r"<doc:([A-Za-z0-9_-]+)#([^>]+)>"


def fix_links(s, en_block, anchors):
    """修正中文译文里的章节链接。

    双语版中英文标题始终存在，所以链接统一指向英文锚点：先按中文标题查找；
    找不到时（旧译文里的标题已改动），按顺序借用英文原文中指向同一文档的链接。"""
    en_links = {}
    for doc, frag in re.findall(LINK_RE, en_block):
        en_links.setdefault(doc, []).append(frag)
    used = {}

    def repl(m):
        doc, frag = m.group(1), m.group(2)
        cands = en_links.get(doc, [])
        i = used.get(doc, 0)
        used[doc] = i + 1
        if frag in cands:
            return m.group(0)
        en = anchors.get(doc, {}).get(anchor_key(frag))
        if not en and cands:
            en = cands[min(i, len(cands) - 1)]
        return f"<doc:{doc}#{en}>" if en else m.group(0)
    return re.sub(LINK_RE, repl, s)


def docc_anchor(heading):
    t = re.sub(r"[`*]", "", heading)
    return re.sub(r"\s+", "-", t.strip())


def load_tables():
    """读取所有 PO，返回 ({文件: {msgid: Entry}}, {文档名: {中文锚点键: 英文锚点}})。"""
    tables, anchors = {}, {}
    for rel in md_files(SRC):
        table = {e.msgid: e for e in read_po(po_path(rel)) if not e.obsolete}
        tables[rel] = table
        doc = os.path.basename(rel)[:-3]
        a = anchors.setdefault(doc, {})
        for e in table.values():
            if block_kind(e.msgid).startswith("H") and e.msgstr:
                a[anchor_key(e.msgstr)] = docc_anchor(heading_text(e.msgid))
    return tables, anchors


def cmd_build(args):
    out = os.path.abspath(args.output)
    if os.path.exists(out):
        shutil.rmtree(out)
    shutil.copytree(SRC, out, ignore=shutil.ignore_patterns("*.md"))
    for rel in SKIP_FILES:  # 由 bin/generate-grammar 生成的文件原样复制
        if os.path.exists(os.path.join(SRC, rel)):
            shutil.copy(os.path.join(SRC, rel), os.path.join(out, rel))
    tables, anchors = load_tables()
    for rel in md_files(SRC):
        with open(os.path.join(SRC, rel), encoding="utf-8") as f:
            text = f.read()
        dst = os.path.join(out, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(render(rel, text, tables[rel], args.include_fuzzy, anchors))
    print(f"已生成 {os.path.relpath(out, os.getcwd())}")
    print(f"预览：xcrun docc preview {os.path.relpath(out, os.getcwd())}")


def cmd_stats(args):
    rows, T = [], [0, 0, 0]
    for rel in md_files(SRC):
        es = [e for e in read_po(po_path(rel)) if not e.obsolete]
        done = sum(1 for e in es if e.msgstr and not e.fuzzy)
        fz = sum(1 for e in es if e.msgstr and e.fuzzy)
        rows.append((rel, len(es), done, fz))
        T[0] += len(es); T[1] += done; T[2] += fz
    w = max(len(r[0]) for r in rows)
    print(f"{'文件':<{w}}  段落  已译  待复核  未译")
    for rel, n, d, fz in rows:
        print(f"{rel:<{w}}  {n:4}  {d:4}  {fz:6}  {n - d - fz:4}")
    pct = 100 * T[1] / T[0] if T[0] else 0
    print(f"{'合计':<{w}}  {T[0]:4}  {T[1]:4}  {T[2]:6}  {T[0] - T[1] - T[2]:4}  （完成 {pct:.1f}%）")


# ---------------------------------------------------------------------------
# 批量翻译（适合交给人或 agent）：todo 导出 → 填写 → apply 写回 → check 检查
# ---------------------------------------------------------------------------

def cmd_todo(args):
    """把未翻译 / 待复核（以及 check 报告有问题）的条目导出为 JSON。"""
    import json
    items = []
    tables, anchors = load_tables()
    docs = doc_anchors()
    for rel in md_files(SRC):
        if args.file and not any(f in rel for f in args.file):
            continue
        for e in read_po(po_path(rel)):
            if e.obsolete:
                continue
            probs = check_entry(rel, e, anchors, docs) if e.msgstr else []
            if e.msgstr and not e.fuzzy and not (args.with_problems and probs):
                continue
            status = "untranslated" if not e.msgstr else "fuzzy" if e.fuzzy else "problem"
            item = {"file": rel, "status": status, "msgid": e.msgid}
            if probs:
                item["problems"] = probs
            if e.msgstr:
                item["old_translation"] = e.msgstr
            if e.previous:
                item["previous_msgid"] = e.previous
            item["translation"] = ""
            items.append(item)
    if args.limit:
        items = items[:args.limit]
    data = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
    if args.output in ("-", None):
        sys.stdout.write(data)
    else:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(data)
        print(f"导出 {len(items)} 条到 {args.output}", file=sys.stderr)


def cmd_apply(args):
    """把 JSON 里填写好的 translation 写回 PO 文件（清除 fuzzy 标记）。"""
    import json
    by_file = {}
    for path in args.json:
        with open(path, encoding="utf-8") as f:
            for it in json.load(f):
                if it.get("translation", "").strip():
                    by_file.setdefault(it["file"], {})[it["msgid"]] = it["translation"].strip()
    n = missing = 0
    for rel, tr in by_file.items():
        entries = read_po(po_path(rel))
        for e in entries:
            if not e.obsolete and e.msgid in tr:
                e.msgstr, e.fuzzy, e.previous = tr.pop(e.msgid), False, ""
                n += 1
        missing += len(tr)
        for m in tr:
            print(f"找不到条目（英文可能已变化）：{rel}: {m[:60]!r}", file=sys.stderr)
        write_po(po_path(rel), entries)
    print(f"写入 {n} 条译文" + (f"，{missing} 条未匹配" if missing else ""))


ASIDE_RE = re.compile(r"^>\s*([A-Za-z]+):")
# DocC 把 “> 词: ” 渲染为以该词为标题的提示框（必须是半角冒号）
ASIDE_LABELS = {"Note": "注意", "Important": "重要", "Warning": "警告", "Tip": "提示",
                "Experiment": "实验", "Deprecated": "已弃用", "Remark": "备注"}


def normalize_aside(en, zh):
    """把译文开头的提示框标签统一成 “> 注意: ” 这样的形式。"""

    m = ASIDE_RE.match(en)
    if not m or m.group(1) not in ASIDE_LABELS:
        return zh
    label = ASIDE_LABELS[m.group(1)]
    names = "|".join(map(re.escape, [m.group(1), label, "注", "注释", "提醒", "试验", "练习", "重点", "弃用", "警示"]))
    body = re.sub(rf"^>\s*(\*\*)?(?:{names})(\*\*)?\s*[:：]\s*", "", zh)
    if body == zh:
        body = re.sub(r"^>\s*", "", zh)
    sep = "\n" if body.startswith(">") else " "
    return f"> {label}:{sep}{body}" if body.strip() else f"> {label}:"


def list_items(b):
    return len(re.findall(r"^([-*+]|\d+\.)\s", b, re.M))


def code_spans(s):
    """按 CommonMark 规则提取行内代码：等长反引号串成对；代码外的 \\` 是转义字符。"""
    spans, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c != "`":
            i += 1
            continue
        j = i
        while j < n and s[j] == "`":
            j += 1
        ticks = s[i:j]
        k = j
        while True:
            k = s.find(ticks, k)
            if k < 0 or (k + len(ticks) >= n or s[k + len(ticks)] != "`") and s[k - 1] != "`":
                break
            while k < n and s[k] == "`":
                k += 1
        if k < 0:
            i = j
            continue
        spans.append(s[j:k].strip())
        i = k + len(ticks)
    return spans


def check_entry(rel, e, anchors, docs):
    """返回这条译文的问题列表。"""
    en, zh, probs = e.msgid, e.msgstr, []
    ke, kz = block_kind(en), block_kind(zh)
    if ke != kz:
        probs.append(f"块类型不一致：英文 {ke}，译文 {kz}")

    if ke in ("C", "X", "G", "D"):
        return []
    en_n, zh_n = norm(en), norm(zh)
    # 英文原文整段残留在译文开头
    head = en_n[:40]
    # 标题允许“英文标题 + 中文”的写法（如书名、术语），只检查正文
    if not ke.startswith("H") and len(head) >= 25 and zh_n.startswith(head) \
            and re.search(r"[一-鿿]", zh_n[len(head):]):
        probs.append("英文原文残留在译文开头")
    # 译文结尾残留英文
    tail = re.search(r"(?:[A-Za-z][\w'’-]*\s+){3,}[A-Za-z][\w'’-]*[.:]?$", zh_n)
    if tail and re.search(r"[一-鿿]", zh_n):
        probs.append("译文结尾残留英文")
    # <doc:> 链接必须带尖括号
    if re.search(r"(?<!<)doc:[A-Za-z]", zh):
        probs.append("链接应写作 <doc:章节>")
    # 术语统一（glossary.md）
    for bad, good in (("存储型属性", "存储属性"), ("计算型属性", "计算属性"),
                      ("反初始化器", "析构器"), ("初始化器", "构造器"), ("合规性", "遵循")):
        if bad in zh:
            probs.append(f"术语不规范：“{bad}”应写作“{good}”")
    if re.search(r"\bvariable propert", en) and "可变属性" in zh:
        probs.append("“variable property”指用 var 声明的属性，应译作“变量属性”")
    if "**" in zh and "**" not in en:
        probs.append("强调请用单个星号 *…*")
    if ke == "L" and list_items(en) != list_items(zh):
        probs.append(f"列表项数量不一致：{list_items(en)} / {list_items(zh)}")
    if ke == "T":
        le, lz = en.count("\n"), zh.count("\n")
        if le != lz:
            probs.append(f"表格行数不一致：{le + 1} / {lz + 1}")
    m = ASIDE_RE.match(en)
    if m and m.group(1) in ASIDE_LABELS and normalize_aside(en, zh) != zh:
        probs.append(f"提示框应以 “> {ASIDE_LABELS[m.group(1)]}: ” 开头（半角冒号，DocC 才会用它作标题）")
    if re.match(r"^> [^\s:]{1,4}:\s*(>\s*)?(备注|注意|注|提示|重要|警告|实验)\s*[:：]", zh):
        probs.append("提示框标签重复（如 “> 注意: 备注: ”）")
    if "\n\n" in zh:
        probs.append("译文中不能有空行（一个条目只对应一个 Markdown 块）")
    if not re.search(r"[一-鿿]", zh) and not ke.startswith("H"):
        probs.append("译文里没有中文")  # 标题可以保留英文（如 “## Actors”）
    if "``" in zh.replace("```", "") and "``" not in en.replace("```", ""):
        probs.append("双反引号 `` 在 DocC 中表示符号链接，请改用单反引号或转义 \\`")
    zh_spans = set(code_spans(zh))
    missing = list(dict.fromkeys(c for c in code_spans(en)
                                 if c not in zh_spans and re.search(r"[A-Za-z_]", c)))
    if missing:
        probs.append("译文缺少行内代码：" + "、".join(f"`{c}`" for c in missing[:5]))
    for bad in re.findall(r"<doc:([^>#]*[^\x00-\x7f][^>#]*)", zh):
        probs.append(f"链接应指向英文文档名：<doc:{bad}>")
    for doc, frag in re.findall(r"<doc:([A-Za-z0-9_-]+)(?:#([^>]+))?>", fix_links(zh, en, anchors)):
        if f"<doc:{doc}#{frag}>" in en or f"<doc:{doc}>" in en and not frag:
            continue  # 与英文原文相同的链接
        if doc not in docs:
            probs.append(f"链接指向不存在的文档：<doc:{doc}>")
        elif frag and frag not in docs[doc]:
            probs.append(f"链接锚点不存在：<doc:{doc}#{frag}>")
    return probs


def doc_anchors():
    docs = {}
    for rel in md_files(SRC):
        with open(os.path.join(SRC, rel), encoding="utf-8") as f:
            text = f.read()
        hs = set()
        for _, b in split_blocks(text):
            if block_kind(b).startswith("H"):
                hs.add(docc_anchor(heading_text(b)))
        docs[os.path.basename(rel)[:-3]] = hs
    docs["SummaryOfTheGrammar"] = set()
    return docs


def cmd_check(args):
    tables, anchors = load_tables()
    docs = doc_anchors()
    count = 0
    for rel, table in tables.items():
        if args.file and not any(f in rel for f in args.file):
            continue
        for e in table.values():
            if not e.msgstr or (e.fuzzy and not args.include_fuzzy):
                continue
            for p in check_entry(rel, e, anchors, docs):
                count += 1
                ref = e.refs[0] if e.refs else rel
                print(f"{ref}: {p}\n    {norm(e.msgid)[:90]}")
    fuzzy = sum(1 for t in tables.values() for e in t.values() if e.fuzzy)
    note = f"（另有 {fuzzy} 段 fuzzy 未检查，见 stats / todo）" if fuzzy else ""
    print(f"共 {count} 个问题{note}")
    sys.exit(1 if count else 0)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import-legacy", help="导入 SwiftGG 中文版译文")
    s.add_argument("zh_repo", help="the-swift-programming-language-in-chinese 仓库路径")
    s.add_argument("--en-ref", default="swift-6.2.3-fcs",
                   help="中文版所对应的英文上游 git 引用（默认 swift-6.2.3-fcs）")
    s.set_defaults(func=cmd_import_legacy)
    s = sub.add_parser("update", help="上游同步后更新 PO 文件")
    s.set_defaults(func=cmd_update)
    s = sub.add_parser("build", help="生成双语 DocC 目录")
    s.add_argument("-o", "--output", default=DEFAULT_OUT)
    s.add_argument("--include-fuzzy", action="store_true",
                   help="同时输出标记为 fuzzy（待复核）的译文")
    s.set_defaults(func=cmd_build)
    s = sub.add_parser("todo", help="导出未翻译/待复核条目为 JSON")
    s.add_argument("-o", "--output", default="-")
    s.add_argument("--file", action="append", help="只导出路径包含该字符串的章节，可重复")
    s.add_argument("--limit", type=int)
    s.add_argument("--with-problems", action="store_true",
                   help="同时导出 check 报告有问题的已译条目")
    s.set_defaults(func=cmd_todo)
    s = sub.add_parser("apply", help="把 JSON 中填好的译文写回 PO")
    s.add_argument("json", nargs="+")
    s.set_defaults(func=cmd_apply)
    s = sub.add_parser("check", help="检查译文格式、行内代码和链接")
    s.add_argument("--file", action="append")
    s.add_argument("--include-fuzzy", action="store_true")
    s.set_defaults(func=cmd_check)
    s = sub.add_parser("stats", help="翻译进度")
    s.set_defaults(func=cmd_stats)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
