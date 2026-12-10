# ros-center 识别规则库

给 [ros-center](https://github.com/BackspaceM/ros-center) 用的**可下载识别库**。每个上游源一个独立 YAML 文件，按 `作者/仓库` 命名便于溯源；不做合并，重叠由 ros-center 的库优先级决定归属。

ros-center 不再内置规则数据：所有 app → 域名/IP 规则都从本仓库下载。本地脚本 `scripts/build_rules.py` 每天自动抓取各上游、转换格式并提交，GitHub Actions 负责定时执行。

## 在 ros-center 里添加

进入「识别库」→ 添加，逐条粘贴下面的 raw URL。按表格从上到下添加即为推荐优先级（越靠前优先级越高）。

| 优先级 | 库 | raw URL | 内容 |
|---|---|---|---|
| 1 | curated（手工精标） | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/suyijun8182/ros-dpi.yaml` | 中文名应用、细分类、分类骨架 |
| 2 | v2fly | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/v2fly/domain-list-community.yaml` | 2637 个应用的域名 |
| 3 | bm7 | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/blackmatrix7/ios_rule_script.yaml` | 常见海外应用 Clash 规则 |
| 4 | hagezi | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/hagezi/dns-blocklists.yaml` | 广告/成人/赌博/遥测域名 |
| 5 | ut1 | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/olbat/ut1-blacklists.yaml` | 分类域名（银行/购物/社交等） |
| 6 | cnlist | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/felixonmars/dnsmasq-china-list.yaml` | 国内域名兜底 |
| 7 | google | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/google/gstatic-ipranges.yaml` | Google 官方 IP 段 |
| 8 | cloudflare | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/cloudflare/ips.yaml` | Cloudflare 官方 IP 段 |
| 9 | aws | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/aws/ip-ranges.yaml` | AWS 官方 IP 段 |
| 10 | github | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/github/meta.yaml` | GitHub 官方 IP 段 |
| 11 | cn | `https://raw.githubusercontent.com/BackspaceM/ros-center-rules/main/generated/misakaio/chnroutes2.yaml` | 国内 IP 段兜底 |
| — | ASN 归属库（非识别库） | `https://iptoasn.com/data/ip2asn-combined.tsv.gz` | IP 段 → ASN 归属；在识别库卡片②「按 IP 认应用」处下载，**不要**粘贴到「新建识别库」 |

### ASN 是怎么认出应用的

- **IP → ASN 归属**：上表的 iptoasn.com 数据（`ip2asn-combined.tsv.gz`），在识别库卡片②下载到本地，每天自动更新。
- **ASN → 应用**：由 curated 库 `generated/suyijun8182/ros-dpi.yaml` 的 `asns` 字段提供（当前 51 条映射 / 31 个应用）。
- 没有域名命中时，才按 IP 归属走到 ASN → 应用的映射。

### 优先级怎么用

- **A 库没命中、B 库有** → 以 B 为准。"其他"是所有库都问完后的最终兜底，不会中途挡住后面的库。
- **A、B 都定义了同一域名或 IP** → 按上面的顺序，排前面的赢。
- 域名命中优先于 IP 段命中。

拖拽「规则优先级」即可调整顺序；改完立即生效，不用重启。

## 文件格式

ROS-DPI 原生 `apps.yaml`：`apps:` / `extend:` 段，字段 `domains`（后缀匹配）、`full`（精确匹配）、`cidrs`（IP 段），域名与 IP 可共存于同一文件。curated 库额外带 `groups` / `categories` / `asn_kinds`（固定的分类骨架；Go 版 ros-center 已内置同名骨架，此处仅为兼容其它实现）。

## 数据规模（最近一次生成）

| 库 | 应用 | 域名 | IP 段 |
|---|---:|---:|---:|
| curated | 312 | 1185 | 10 |
| v2fly | 1426 | 26613 | 0 |
| bm7 | 19 | 5830 | 0 |
| hagezi | 5 | 1005191 | 0 |
| ut1 | 32 | 243362 | 0 |
| cnlist | 1 | 107829 | 0 |
| google / cloudflare / aws / github / cn | 各 1 | 0 | 148 / 22 / 11569 / 8494 / 3859 |

## 本地生成

依赖：Python 3.10+（仅标准库）。

```bash
python3 scripts/build_rules.py            # 全部源
python3 scripts/build_rules.py v2fly ut1  # 指定源
python3 scripts/build_rules.py --out DIR  # 指定输出目录
```

单个源下载失败会保留上一版文件，不影响其它源。

## 上游出处与许可

- curated — suyijun8182/ros-dpi (MIT)
- v2fly — v2fly/domain-list-community (MIT)
- bm7 — blackmatrix7/ios_rule_script (GPL-2.0)
- hagezi — hagezi/dns-blocklists (GPL-3.0)
- ut1 — olbat/ut1-blacklists (CC BY-SA 4.0)
- cnlist — felixonmars/dnsmasq-china-list (WTFPL)
- google / cloudflare / aws / github — 各官方公开数据
- cn — misakaio/chnroutes2 (CC BY-SA 4.0)
