# MarcoBubble 海外商用发布与 Cloudflare R2 迁移清单

> 对应 Issue #10。当 `marcobubble` 从个人自用切换至海外公开发布（Google Play / Apple App Store）时，按本清单执行零遗漏合规迁移。

## 1. 静态加密数据包迁移（GitHub Pages → Cloudflare R2 + CDN）

GitHub Pages 条款禁止商业产品托管，商用前须将 `docs/dashboard_data.enc`、`docs/news_data.enc`、`docs/version.json` 迁至 Cloudflare R2：

1. 在 Cloudflare 创建 R2 Bucket（如 `marcobubble-data`），绑定自定义域名（如 `https://data.marcobubble.app`）。
2. 为自定义域名配置 Cache Rule：`Cache-Control: public, max-age=300, stale-while-revalidate=60`（10 万月活下边缘缓存命中率 >99%，R2 零出站流量费，静态分发成本 `$0/月`）。
3. 构建商用版前端时注入环境变量覆盖数据源根地址（无需改代码）：
   ```bash
   VITE_DATA_BASE_URL=https://data.marcobubble.app npm run build
   ```

## 2. 商用数据源双轨切换（月成本 ~$258–$313）

运行数据引擎前设置 `MARCOBUBBLE_DATA_MODE=commercial`：
- **FRED 版权隔离**：自动屏蔽 `BAMLH0A0HYM2`、`VIXCLS`、`SP500`，信用熔断无缝改用美国财政部公有领域 `OFR FSI CSV`。
- **全美股 ETF 代理**：`3033.HK→KWEB`、`CL=F→USO`、`BZ=F→BNO`、`NG=F→UNG`、`HG=F→CPER`、`SI=F→SLV`、`ZN=F→IEF`、`DX-Y.NYB→UUP`，统一走 Tiingo Base Equities Redistribution Startup（`$250/月`）+ CoinMarketCap Basic（`$0/月`）。
- **AI 与调度**：切换至 Groq Pay-As-You-Go Developer Tier（`~$3/月`）+ Cloudflare Workers Paid（`$5/月`）。

## 3. 海外双商店合规声明自检

### Google Play
- [ ] **Financial Features Declaration**：声明应用仅提供宏观公开数据展示与纯本地个人记账/纪律提醒，不提供证券经纪、放贷、资金托管或个性化投资建议。
- [ ] **Data Safety 表单**：声明零账号体系、持仓与自定义提醒 100% 存储在用户设备本地 `localStorage`，不上传服务器。
- [ ] **免责声明入口**：在「设置」与「仓位体检」保留显著非投顾免责提示。

### Apple App Store
- [ ] **EU DSA 交易者身份声明**：在 App Store Connect 完成存量账号交易者（Trader）合规申报（2027-02-01 截止）。
- [ ] **Guideline 5.1 / 3.1.5 审核预案**：确保无加密货币交易/钱包功能、无个股买卖信号，仅以金融信息与教育工具类目提审。
