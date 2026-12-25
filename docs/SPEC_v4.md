# MarcoBubble v4.0 技术规格书（Spec）与演进路线图

> 基于 Deep Research 报告（2026-12）与当前基线 **v3.3.1** 整理。
> 执行方式采用 **Matt Pocock `/implement` + Vertical-Slice TDD** 方法：每个 Issue 明确公开测试接缝（Testing Seams），按「先写失败测试（Red）→ 最小实现通过（Green）→ 全量构建/单测反馈闭环 → 双轴自审（规范轴 + Spec 验收轴）→ 独立 Commit」逐个推进。

## 一、演进路线图（Milestones）

| 阶段 / 建议版本 | 核心目标 | 包含 Issue |
| :--- | :--- | :--- |
| **Phase 1（P0 · v3.4.0）** | 补齐宏观盲区 + 深挖现有期货篮子 | Issue #1, Issue #2 |
| **Phase 2（P0 · v3.5.0）** | 情报源降本提纯 + 本地仓位纪律第一步 | Issue #3, Issue #4 |
| **Phase 3（P1 · v3.6.0）** | 非美暗阀深化 + 完整低频决策闭环 | Issue #5, Issue #6, Issue #7, Issue #8 |
| **Phase 4（P2 · v4.0.0）** | 海外公开发布商用合规迁移 | Issue #9, Issue #10 |

## 二、产品与工程红线（Non-Goals）

1. **零术语主屏原则（`AGENTS.md`）**：首页永远用大白话先说结论，所有数字、公式、FRED 代码藏在点击展开层；纯大白话文案集中维护在 `app/src/utils/plain.js`。
2. **不做 5 年周线回测参数寻优**：Bailey 等人（2014）最小回测长度定理表明 5 年样本尝试超 45 组即过拟合；5 年回测仅作直观展示。
3. **不爬付费墙全文与禁爬站点**：不抓取 WSJ/FT/Bloomberg 付费正文喂给 AI，不爬 Freightos FBX，不依赖易变动的非官方境内政务爬虫。
4. **不用失真指标**：不用 `BDRY` 冒充现货 BDI；不给萨姆规则 `SAHMREALTIME` 赋主分权重；不用静态 `>30` 判金油比。
5. **严守非投顾边界**：纯前端本地算账提醒，绝不输出个股买卖点指令、分钟级盯盘或券商实盘跟单。

## 三、核心模块技术规格与测试接缝（Testing Seams）

### 3.1 Macro Pulse v4.0：正交双支柱底座 + 非对称尾部熔断（Issue #1）
- **底座重构（满分 100）**：
  - **支柱 A · 流动性冲量与全球管道（45%）**：
    - 美元净流动性 13 周冲量（`WALCL - TGA - RRP`）：**25%**（原 35%）
    - 美元货币市场管道基础分（剔除月末/季末 ±1 交易日毛刺的 `SOFR - IORB` 15 日均值 + `RPONTSYD` 常态）：**10%**
    - G3 流动性与套息环境（Phase 1 由 `USDJPY=X` 20 日波动与美日汇率动量平滑过渡；Phase 3 补全 `jgbcme.csv` 利差与 BIS 中国信贷脉冲）：**10%**
  - **支柱 B · 金融条件与实际定价（55%）**：
    - NFCI 信用+杠杆复合子指数（`0.5×NFCICREDIT + 0.5×NFCILEVERAGE`，剔除总 NFCI 中占 60.6% 的 Risk 噪声）：**20%**
    - 10 年期实际利率（`DFII10`）：**15%**
    - 广义贸易加权美元指数（`DTWEXBGS` 替代 `DXY`）：**10%**
    - 美债收益率曲线体制分（`T10Y3M` / `T10Y2Y` 位置及深倒挂后牛陡速度）：**10%**
- **非对称尾部熔断器（平时 0 分，叠加扣分上限 -35 分，总分保底 0）**：
  1. `credit_stress`（-8 至 -15 分）：`HY OAS > 500 bps` 或 20 日急扩 `> +100 bps`（备份/商用源 `OFR FSI Credit > +1.5`）。
  2. `vol_inversion`（-5 至 -10 分）：`^VIX / ^VIX3M > 1.00` 持续 ≥2 个交易日，或 `> 1.15`（附 `^MOVE` 辅助监控）。
  3. `repo_freeze`（-5 至 -10 分）：非月末 `SOFR - IORB > +20 bps` 或 `RPONTSYD > 30`（十亿美元）。
  4. `jpy_carry_unwind`（-5 分）：`USDJPY=X` 5 日急跌 `> 4%` 且 `^VIX > 25`。
- **辅助标签（不进主分）**：`SAHMREALTIME`（萨姆规则）折叠展示在「宏观水位」展开层。
- **Testing Seams**：
  - `scripts/fetch_data.py::calc_macro_pulse_v4(...)`（纯函数：输入已清洗序列/最新值，输出 `base_score`, `fuse_penalty`, `final_score`, `active_fuses`, `pillars`, `sahm_tag`）
  - `scripts/fetch_data.py::filter_month_end_spikes(series)`（纯函数：剔除月末/季末 ±1 交易日毛刺）
  - `app/src/utils/plain.js::buildVerdict(data)` 与 `fuseAlertPlain(fuse)`

### 3.2 跨资产比率深化（Issue #2）
- 零新增行情接口，复用现有 `SPY`、`GLD`、`CL=F`、`BZ=F`、`NG=F`、`HG=F`、`SI=F`、`ZN=F`：
  - **股债相关性体制（`SPY vs ZN=F`）**：63 日/126 日滚动相关系数。`< -0.20` 绿灯（安全气囊有效）、`-0.20 ~ +0.20` 黄灯、`> +0.30` 持续 4 周红灯（触发 `airbag_failed` 并升级 `stagflation`）。
  - **布伦特-WTI 价差（`BZ=F - CL=F`）**：`> 7` 美元/桶或 20 日急扩 `> +3` 美元/桶，区分海上地缘断供 vs 需求过热。
  - **铜金比（`HG=F / GLD`）**：5 年滚动 Z-Score 经 `tanh` 映射至 `[-1, +1]`，`> +0.3` 强化实体扩张，`< -0.3` 提示增长降温。
  - **金银比（`GLD / SI=F`）**：`> 85` 或 20 日急升 `> +12%` 提示风险厌恶。
  - **拆解版金油比（`GLD / CL=F`）**：3 年 Z-Score `> +2.0` **且** WTI 3 个月跌幅 `> 15%` 双条件才判通缩休克。
- **Testing Seams**：
  - `scripts/fetch_data.py::calc_cross_ratios(price_map)`（纯函数）
  - `scripts/fetch_data.py::build_cross_signals(...)` 与 `app/src/utils/plain.js::evaluateCrossSignalsFull(data)`

### 3.3 0–低 Token 情报管线与 Groq 2026.12 适配（Issue #3）
- 0 Token 结构化源：EIA Open Data API v2（周原油/天然气库存摘要并入报告看板）。
- 高信噪比免费 RSS：BIS（研究/行长演讲/通稿）、NY Fed Liberty Street Economics、St. Louis Fed FRED Blog、The Maritime Executive、Splash 24/7、Chatham House。
- Groq 2026.12 双模型分流与限流：Stage 1 初筛 `openai/gpt-oss-20b`（~38K TPD），Stage 2 Top 15 + 早晚简报核验 `openai/gpt-oss-120b`（~43K TPD），请求间隔 8–10 秒，严守 `is_fact_grounded` 核验。
- **Testing Seams**：
  - `scripts/fetch_news.py` 既有 `test_fetch_news.py` 套件 + 新增 Stage1/Stage2 分流与 EIA 0-Token 模板单测。

### 3.4 本地低频纪律决策引擎（Issue #4 & Issue #8）
- **Issue #4（P0）**：5/25 偏离度再平衡（大类 `≥20%` 绝对偏离 `≥5%`，小类 `<20%` 相对偏离 `≥25%`）+ 90 天冷静期 + 现金流优先补仓算账 + 联动股债 126 日相关性给出“防御垫质地切换提醒”。
- **Issue #8（P1）**：有界估值定投系数（`1.4x / 1.2x / 1.0x / 0.8x / 0.7x`，子弹池上限锁死 15%–20%）+ 月末 10 月均线风险刹车（`0.98 × 10M SMA`，黄/橙/红三档）+ 5 年回测局限提示。
- **Testing Seams**：
  - `app/src/utils/portfolio.js::evaluateRebalancePlan(...)`、`evaluateDefenseCushion(...)`、`evaluateBoundedDca(...)`、`evaluateMonthlyBrake(...)`（纯 JS 函数，可用 `node --test` 直接 TDD 验证）。

### 3.5 非美暗阀、行业景气与商用合规双轨（Issue #5, #6, #7, #9, #10）
- **Issue #5**：日本财务省 `jgbcme.csv` + BIS SDMX `Q.CN.P.A.M.770.A` 中国信贷脉冲。
- **Issue #6**：3-2-1 原油裂解价差（`RB=F`/`HO=F`）+ NY Fed GSCPI + Caldara GPR（威胁/行动双分项）。
- **Issue #7**：Oaktree（Howard Marks Art19 RSS）、J.P. Morgan Making Sense、Vanguard Perspectives、BOJ RSS、台湾 MOEA 外销订单/SIA/韩国 ECOS。
- **Issue #9**：`DATA_MODE = "personal" | "commercial"` 双轨配置（FRED 版权隔离 + 6 期货/港股→全美股 ETF 代理）。
- **Issue #10**：Cloudflare R2 + CDN 静态分发迁移与 Google Play / Apple 商用合规声明文档。
