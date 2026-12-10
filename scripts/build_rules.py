#!/usr/bin/env python3
"""把各上游识别库转换成 Go 版 ros-center 可下载的 ROS-DPI apps.yaml 分库文件。

设计目标（对应用户需求）：
- 每个上游源输出一个独立 yaml 文件，按原始项目/仓库命名，不合并。
  这样在 ros-center 识别库页里可以逐个添加、单独排优先级；同一域名在多个
  库里出现时，靠优先级决定归属，而不是在生成阶段硬合并。
- 格式为 ROS-DPI 原生 apps.yaml（apps / extend 段 + domains / full / cidrs），
  与 Go 版 libParseRosDIYL 完全对齐；域名与 CIDR 进同一个文件。
- curated.yaml 额外带 groups / categories / asn_kinds，是全部分库的分类骨架，
  必须排在所有库最前面（或作为独立 catalog 库）。
- 只依赖 Python 标准库；网络失败时保留上一版文件，不让整批更新失败。

用法：
    python3 build_rules.py                 # 更新全部源
    python3 build_rules.py v2fly ut1       # 只更新指定源
    python3 build_rules.py --out DIR       # 指定输出目录（默认脚本上级的 generated/）

GitHub Actions 里每天定时跑 `python3 build_rules.py`，然后 commit & push generated/。
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE.parent / "generated"
UA = "Mozilla/5.0 (compatible; ros-center-rules-builder/1.0)"

# 输出文件名 = 作者/仓库名（GitHub 风格，便于溯源）。官方 IP 段数据源用 组织/数据集名。
# 目录结构直接写在路径里：generated/v2fly/domain-list-community.yaml 等。
OUT = {
    "curated": "suyijun8182/ros-dpi.yaml",
    "v2fly": "v2fly/domain-list-community.yaml",
    "bm7": "blackmatrix7/ios_rule_script.yaml",
    "hagezi": "hagezi/dns-blocklists.yaml",
    "ut1": "olbat/ut1-blacklists.yaml",
    "cnlist": "felixonmars/dnsmasq-china-list.yaml",
    "google": "google/gstatic-ipranges.yaml",
    "cloudflare": "cloudflare/ips.yaml",
    "aws": "aws/ip-ranges.yaml",
    "github": "github/meta.yaml",
    "cn": "misakaio/chnroutes2.yaml",
}

# ---------------------------------------------------------------- 下载工具

def fetch(url: str, timeout: int = 120, headers: dict | None = None) -> bytes:
    h = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        return data


def fetch_text(url: str, **kw) -> str:
    return fetch(url, **kw).decode("utf-8", "replace")


def fetch_json(url: str, **kw):
    return json.loads(fetch_text(url, **kw))


# ---------------------------------------------------------------- YAML 写出
# 自己序列化，精确控制成 Go libParseRosDIYL 能吃的格式：
#   apps:
#     - id: xxx
#       name: "名字"
#       category: cat
#       domains: [a.com, b.com]
#       full: [exact.com]
#       cidrs: [1.2.3.0/24]

def _q(s: str) -> str:
    """标量加双引号，转义反斜杠与引号。"""
    s = str(s).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + s + '"'


def _flow_list(vals, quote: bool = False) -> str:
    parts = []
    for v in vals:
        v = str(v).strip()
        if not v:
            continue
        parts.append(_q(v) if quote else v)
    return "[" + ", ".join(parts) + "]"


def write_apps_yaml(path: Path, *, groups=None, categories=None, asn_kinds=None,
                    apps=None, extend=None, note: str = "") -> None:
    """写一个 ROS-DPI apps.yaml。apps/extend 元素为 dict，键见下。"""
    out = []
    out.append("# 由 ros-center 规则生成脚本自动生成，请勿手工修改。")
    out.append("# 源项目见各库 URL；格式：domains=后缀匹配，full=精确匹配，cidrs=IP段。")
    if note:
        out.append("# " + note)
    out.append("")

    if groups:
        out.append("groups:")
        for gid, g in groups.items():
            out.append(f"  {gid}: {{name: {_q(g.get('name', gid))}, name_en: {_q(g.get('name_en', gid))}}}")
        out.append("")
    if categories:
        out.append("categories:")
        for cid, c in categories.items():
            out.append(f"  {cid}: {{group: {c.get('group', 'other')}, name: {_q(c.get('name', cid))}, "
                       f"name_en: {_q(c.get('name_en', cid))}}}")
        out.append("")
    if asn_kinds:
        out.append("asn_kinds:")
        for kind, words in asn_kinds.items():
            out.append(f"  {kind}: {_flow_list(words, quote=True)}")
        out.append("")

    def emit(section: str, items):
        if not items:
            return
        out.append(f"{section}:")
        for it in items:
            ident = _q(it["id"])
            name = _q(it.get("name", it["id"]))
            cat = _q(it.get("category", "site"))
            out.append(f"  - id: {ident}")
            out.append(f"    name: {name}")
            out.append(f"    category: {cat}")
            if it.get("domains"):
                out.append(f"    domains: {_flow_list(it['domains'], quote=True)}")
            if it.get("full"):
                out.append(f"    full: {_flow_list(it['full'], quote=True)}")
            if it.get("cidrs"):
                out.append(f"    cidrs: {_flow_list(it['cidrs'])}")
            if it.get("asns"):
                out.append(f"    asns: {_flow_list(it['asns'])}")
            out.append("")

    emit("apps", apps)
    emit("extend", extend)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 通用解析

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
CIDR_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$|^[0-9a-f:]+/\d{1,3}$", re.I)


def clean_domain(s: str) -> str:
    s = s.strip().lower().strip(".")
    if s.startswith("*."):
        s = s[2:]
    return s


def valid_domain(s: str) -> bool:
    return bool(s) and len(s) <= 253 and DOMAIN_RE.match(s) is not None


def valid_cidr(s: str) -> bool:
    return bool(CIDR_RE.match(s.strip()))


def uniq(seq) -> list:
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def report(name: str, apps: int, domains: int, cidrs: int = 0, note: str = ""):
    print(f"[ok] {name:12} apps={apps:<6} domains={domains:<8} cidrs={cidrs:<7} {note}", file=sys.stderr)


# ================================================================ 各源转换

def gen_curated(out: Path):
    """内置 curated 库 apps.json -> curated.yaml（含分类骨架）。
    源：本仓库历史内置数据；上游 https://github.com/suyijun8182/ros-dpi"""
    src = HERE.parent / "sources" / "curated-apps.json"
    if not src.exists():
        raise FileNotFoundError(f"找不到 curated 数据源 {src}")
    d = json.loads(src.read_text(encoding="utf-8"))
    apps = []
    dom_n = cidr_n = asn_n = 0
    for a in d.get("apps", []):
        domains = uniq(clean_domain(x) for x in a.get("domains", []) if valid_domain(clean_domain(x)))
        cidrs = uniq(x for x in a.get("cidrs", []) if valid_cidr(x))
        asns = uniq(int(x) for x in a.get("asns", []) if str(x).isdigit() and int(x) > 0)
        dom_n += len(domains)
        cidr_n += len(cidrs)
        asn_n += len(asns)
        apps.append({"id": a["id"], "name": a.get("name", a["id"]),
                     "category": a.get("category", "site"),
                     "domains": domains, "cidrs": cidrs, "asns": asns})
    write_apps_yaml(out / OUT["curated"], groups=d.get("groups"),
                    categories=d.get("categories"), asn_kinds=d.get("asn_kinds"),
                    apps=apps, note="源: https://github.com/suyijun8182/ros-dpi (MIT)")
    report("curated", len(apps), dom_n, cidr_n, f"含骨架 + {asn_n} ASN→应用映射")


# ---- 官方 IP 段类：google / cloudflare / aws / github / cn -----------------

def gen_ip_source(out: Path, sid: str):
    apps, domains, cidrs = [], [], []
    if sid == "google":
        data = fetch_json("https://www.gstatic.com/ipranges/goog.json")
        cidrs = uniq(p[k] for p in data.get("prefixes", []) for k in ("ipv4Prefix", "ipv6Prefix") if k in p)
        apps = [{"id": "google", "name": "Google", "category": "cdn", "cidrs": cidrs}]
    elif sid == "cloudflare":
        c4 = fetch_text("https://www.cloudflare.com/ips-v4")
        c6 = fetch_text("https://www.cloudflare.com/ips-v6")
        cidrs = uniq([l.split("#")[0].strip() for l in (c4 + "\n" + c6).splitlines()]
                     )
        cidrs = [c for c in cidrs if valid_cidr(c)]
        apps = [{"id": "cloudflare", "name": "Cloudflare", "category": "cdn", "cidrs": cidrs}]
    elif sid == "aws":
        data = fetch_json("https://ip-ranges.amazonaws.com/ip-ranges.json")
        cidrs = uniq([p["ip_prefix"] for p in data.get("prefixes", [])]
                     + [p["ipv6_prefix"] for p in data.get("ipv6_prefixes", [])])
        apps = [{"id": "aws", "name": "Amazon AWS", "category": "cdn", "cidrs": cidrs}]
    elif sid == "github":
        data = fetch_json("https://api.github.com/meta")
        cidrs = uniq([c for k in ("git", "hooks", "pages", "web", "importers", "actions") for c in data.get(k, [])])
        apps = [{"id": "github", "name": "GitHub", "category": "dev", "cidrs": cidrs}]
    elif sid == "cn":
        text = fetch_text("https://raw.githubusercontent.com/misakaio/chnroutes2/master/chnroutes.txt")
        cidrs = uniq(l.split("#")[0].strip() for l in text.splitlines()
                     if l.split("#")[0].strip() and valid_cidr(l.split("#")[0].strip()))
        apps = [{"id": "cn_net", "name": "国内网络", "category": "cn_net", "cidrs": cidrs}]
    else:
        raise ValueError(f"未知 IP 源 {sid}")
    cidrs = [c for c in cidrs if valid_cidr(c)]
    write_apps_yaml(out / OUT[sid], apps=apps, note=f"官方/公开 IP 段: {sid}")
    report(sid, len(apps), 0, len(cidrs))


# ---- cnlist：dnsmasq-china-list ------------------------------------------

def gen_cnlist(out: Path):
    text = fetch_text("https://raw.githubusercontent.com/felixonmars/dnsmasq-china-list/master/accelerated-domains.china.conf")
    doms = []
    for line in text.splitlines():
        if line.startswith("server=/"):
            p = line.split("/")
            if len(p) >= 3 and p[1]:
                d = clean_domain(p[1])
                if valid_domain(d):
                    doms.append(d)
    doms = uniq(doms)
    apps = [{"id": "cn_web", "name": "国内网站", "category": "cn_web", "domains": doms}]
    write_apps_yaml(out / OUT["cnlist"], apps=apps, note="源: felixonmars/dnsmasq-china-list (WTFPL)")
    report("cnlist", 1, len(doms), note="国内域名兜底")


# ---- UT1：按分类下载 domains ---------------------------------------------

UT1_CATS = {
    "jobsearch": ("work", "求职招聘"), "gambling": ("gambling", "赌博博彩"),
    "mixed_adult": ("adult", "成人内容"), "lingerie": ("adult", "成人内容"),
    "bank": ("bank", "银行金融"), "financial": ("finance", "金融理财"),
    "bitcoin": ("finance", "加密货币"), "webmail": ("mail", "邮箱"),
    "chat": ("im", "即时通讯"), "remote-control": ("remote", "远程控制"),
    "ai": ("ai", "人工智能"), "doh": ("network", "加密DNS"), "vpn": ("proxy", "代理VPN"),
    "update": ("update", "软件更新"), "filehosting": ("cloud", "网盘存储"),
    "download": ("download", "下载"), "warez": ("download", "下载"),
    "audio-video": ("video", "影音"), "radio": ("music", "音乐广播"),
    "manga": ("reading", "漫画"), "games": ("game", "游戏"),
    "educational_games": ("education", "教育"), "social_networks": ("social", "社交"),
    "forums": ("social", "论坛"), "dating": ("social", "交友"),
    "blog": ("reading", "博客"), "press": ("news", "新闻"),
    "sports": ("news", "体育"), "celebrity": ("news", "娱乐"),
    "shopping": ("shopping", "购物"), "publicite": ("ads", "广告"),
    "cryptojacking": ("mining", "挖矿"),
}
UT1_BASE = "https://raw.githubusercontent.com/olbat/ut1-blacklists/master/blacklists/{cat}/domains"


def gen_ut1(out: Path):
    apps, dom_n = [], 0
    for cat, (ros_cat, label) in UT1_CATS.items():
        try:
            text = fetch_text(UT1_BASE.format(cat=cat), timeout=60)
        except Exception as e:
            print(f"[warn] ut1/{cat}: {type(e).__name__}", file=sys.stderr)
            continue
        doms = uniq(clean_domain(l) for l in text.splitlines()
                    if valid_domain(clean_domain(l)))
        dom_n += len(doms)
        if doms:
            apps.append({"id": f"ut1_{cat.replace('-', '_')}", "name": f"UT1-{label}",
                         "category": ros_cat, "domains": doms})
    write_apps_yaml(out / OUT["ut1"], apps=apps, note="源: olbat/ut1-blacklists (CC BY-SA 4.0)")
    report("ut1", len(apps), dom_n)


# ---- hagezi：按 wildcard 列表下载 ----------------------------------------

HAGEZI_LISTS = {
    "multi": "ads", "multi-light": "ads", "multi-pro": "ads",
    "nsfw": "adult", "gambling": "gambling", "social": "social",
    "native-xiaomi": "ads", "native-huawei": "ads",
    "native-apple": "ads", "native-samsung": "ads",
    "native-windows": "ads", "doh-vpn-proxy-bypass": "proxy",
}
HAGEZI_BASE = "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/{name}-onlydomains.txt"


def gen_hagezi(out: Path):
    apps, dom_n = [], 0
    for name, ros_cat in HAGEZI_LISTS.items():
        try:
            text = fetch_text(HAGEZI_BASE.format(name=name), timeout=60)
        except Exception as e:
            print(f"[warn] hagezi/{name}: {type(e).__name__}", file=sys.stderr)
            continue
        doms = uniq(clean_domain(l) for l in text.splitlines()
                    if valid_domain(clean_domain(l)))
        dom_n += len(doms)
        if doms:
            apps.append({"id": f"hagezi_{name.replace('-', '_')}",
                         "name": f"hagezi-{name}", "category": ros_cat, "domains": doms})
    write_apps_yaml(out / OUT["hagezi"], apps=apps, note="源: hagezi/dns-blocklists (GPL-3.0)")
    report("hagezi", len(apps), dom_n)


# ---- bm7：ios_rule_script Clash 列表 -------------------------------------

BM7_BASE = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/{n}/{n}.list"
BM7_LISTS = {
    "Google": "site", "YouTube": "video", "Netflix": "video", "Disney": "video",
    "Telegram": "im", "WhatsApp": "im", "Twitter": "social", "Facebook": "social",
    "Instagram": "social", "TikTok": "social", "GitHub": "dev", "Microsoft": "dev",
    "Apple": "dev", "Steam": "game", "Spotify": "music", "PayPal": "finance",
    "ChatGPT": "ai", "OpenAI": "ai", "Bilibili": "video", "Zhihu": "reading",
    "JD": "shopping", "Taobao": "shopping", "Baidu": "search", "Alibaba": "shopping",
}


def gen_bm7(out: Path):
    apps, dom_n = [], 0
    for name, ros_cat in BM7_LISTS.items():
        try:
            text = fetch_text(BM7_BASE.format(n=name), timeout=60)
        except Exception as e:
            print(f"[warn] bm7/{name}: {type(e).__name__}", file=sys.stderr)
            continue
        doms, fulls = [], []
        for line in text.splitlines():
            line = line.strip()
            if not line or "," not in line:
                continue
            typ, _, val = line.partition(",")
            val = clean_domain(val)
            if not valid_domain(val):
                continue
            if typ.strip().upper() == "DOMAIN":
                fulls.append(val)
            else:
                doms.append(val)
        doms, fulls = uniq(doms), uniq(fulls)
        dom_n += len(doms) + len(fulls)
        if doms or fulls:
            apps.append({"id": f"bm7_{name.lower()}", "name": f"bm7-{name}",
                         "category": ros_cat, "domains": doms, "full": fulls})
    write_apps_yaml(out / OUT["bm7"], apps=apps, note="源: blackmatrix7/ios_rule_script (GPL-2.0)")
    report("bm7", len(apps), dom_n)


# ---- v2fly：domain-list-community ----------------------------------------

V2FLY_CATS = [
    ("category-ads", "ads"), ("category-ads-all", "ads"), ("category-games", "game"),
    ("category-games-cn", "game"), ("category-bank", "bank"), ("category-crypto", "finance"),
    ("category-cryptocurrency", "finance"), ("category-netdisk", "cloud"),
    ("category-ai", "ai"), ("category-dev", "dev"), ("category-proxy", "proxy"),
    ("category-vpn", "proxy"), ("category-media", "news"), ("category-porn", "adult"),
    ("category-ecommerce", "shopping"), ("category-social", "social"),
    ("category-communication", "im"), ("category-education", "education"),
    ("category-scholar", "education"), ("category-payment", "finance"),
    ("category-emby", "video"), ("category-novel", "reading"),
]


def _cat_for(name: str) -> str:
    for pat, cat in V2FLY_CATS:
        p = pat.replace("*", ".*")
        if re.fullmatch(p, name):
            return cat
    return "site"


def _parse_v2fly_list(text: str):
    suffix, full, includes = [], [], []
    for raw in text.splitlines():
        body = raw.split("#", 1)[0].strip()
        if not body:
            continue
        parts = body.split()
        rule = parts[0]
        if rule.startswith("include:"):
            includes.append(rule[8:].strip())
            continue
        if ":" in rule:
            kind, _, val = rule.partition(":")
        else:
            kind, val = "domain", rule
        if kind in ("keyword", "regexp"):
            continue
        val = val.lower().strip(".")
        if "." not in val or not valid_domain(val):
            continue
        (full if kind == "full" else suffix).append(val)
    return uniq(suffix), uniq(full), includes


def gen_v2fly(out: Path):
    data = fetch("https://codeload.github.com/v2fly/domain-list-community/tar.gz/refs/heads/master", timeout=180)
    lists = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            parts = m.name.split("/")
            if len(parts) == 3 and parts[1] == "data" and m.isfile():
                try:
                    lists[parts[2]] = tf.extractfile(m).read().decode("utf-8", "replace")
                except Exception:
                    pass
    parsed = {n: _parse_v2fly_list(t) for n, t in lists.items()}
    apps, dom_n = [], 0
    for n in sorted(parsed):
        if n.startswith("category-"):
            continue
        suffix, full, _ = parsed[n]
        if not suffix and not full:
            continue
        cat = _cat_for(n)
        dom_n += len(suffix) + len(full)
        apps.append({"id": f"v2_{n.replace('-', '_')}".lower(),
                     "name": n, "category": cat, "domains": suffix, "full": full})
    write_apps_yaml(out / OUT["v2fly"], apps=apps, note="源: v2fly/domain-list-community (MIT)")
    report("v2fly", len(apps), dom_n)


# ================================================================ 调度

ALL = {
    "curated": gen_curated,
    "v2fly": gen_v2fly,
    "bm7": gen_bm7,
    "hagezi": gen_hagezi,
    "ut1": gen_ut1,
    "cnlist": gen_cnlist,
    "google": lambda o: gen_ip_source(o, "google"),
    "cloudflare": lambda o: gen_ip_source(o, "cloudflare"),
    "aws": lambda o: gen_ip_source(o, "aws"),
    "github": lambda o: gen_ip_source(o, "github"),
    "cn": lambda o: gen_ip_source(o, "cn"),
}

# 每个源失败时保留旧文件：先写临时目录，成功的才替换。这里用内存缓存结果文件名。
PRODUCES = {k: [v] for k, v in OUT.items()}


def main():
    ap = argparse.ArgumentParser(description="生成 ros-center 分库 yaml")
    ap.add_argument("sources", nargs="*", help="只生成指定源（默认全部）")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录")
    a = ap.parse_args()

    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / ".stage2"
    tmp.mkdir(exist_ok=True)

    targets = a.sources or list(ALL)
    ok, fail = [], []
    for sid in targets:
        fn = ALL.get(sid)
        if not fn:
            print(f"[skip] 未知源 {sid}", file=sys.stderr)
            fail.append(sid)
            continue
        try:
            fn(tmp)
            ok.append(sid)
        except Exception as e:
            print(f"[FAIL] {sid}: {type(e).__name__}: {e}", file=sys.stderr)
            fail.append(sid)

    # 只把成功的源提交到输出目录（失败的保留上一版）
    for sid in ok:
        for name in PRODUCES[sid]:
            src = tmp / name
            dst = out / name
            if src.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.replace(dst)

    # 清理 stage 残留（含作者子目录）
    for d in sorted(tmp.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if d.is_file():
            d.unlink()
        elif d.is_dir():
            try:
                d.rmdir()
            except OSError:
                pass

    print(f"\n完成：成功 {len(ok)}/{len(targets)}，失败 {len(fail)}。输出 → {out}", file=sys.stderr)
    if fail:
        print("失败源：" + ", ".join(fail), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
