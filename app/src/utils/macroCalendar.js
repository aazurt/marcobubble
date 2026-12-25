// Curated 2026-2027 official China & US macro + industry reports calendar (Beijing Time, UTC+8)
// - Shows upcoming reports within the next 14 days (2 weeks)
// - Keeps published reports visible for 7 days (1 week) with auto-matched AI / official summaries

const FIXED_EVENTS = [
  // 2026 Dec
  {
    date: '2026-12-10',
    time: '03:00',
    title: '美联储 FOMC 利率决议',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '看是否降息及最新点阵图；表态偏硬则美股、黄金和美债承压。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '利率决议', '降息', '加息']
  },
  {
    date: '2026-12-17',
    time: '21:15',
    title: '欧洲央行 (ECB) 利率决议',
    region: '欧洲',
    category: '央行',
    snapshotKey: 'ecb_rate',
    watch: '影响欧元与美元指数强弱，间接带动全球风险偏好。',
    matchKeywords: ['ecb', 'lagarde', 'european central bank', '欧央行', '欧洲央行']
  },
  {
    date: '2026-12-18',
    time: '11:00',
    title: '日本央行 (BOJ) 利率决议',
    region: '日本',
    category: '央行',
    snapshotKey: 'boj_rate',
    watch: '若日本超预期加息，日元飙升易引发套息交易平仓，冲击日股与美股。',
    matchKeywords: ['boj', 'bank of japan', 'ueda', '日本央行', '日央行']
  },
  // 2027 Q1
  {
    date: '2027-01-22',
    time: '11:00',
    title: '日本央行 (BOJ) 利率决议',
    region: '日本',
    category: '央行',
    snapshotKey: 'boj_rate',
    watch: '关注日本加息节奏与通胀展望，直接影响日元和日经指数。',
    matchKeywords: ['boj', 'bank of japan', 'ueda', '日本央行', '日央行']
  },
  {
    date: '2027-01-28',
    time: '03:00',
    title: '美联储 FOMC 利率决议',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '全年首个议息决议，决定开年利率基调；偏鸽利好美股黄金。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '利率决议']
  },
  {
    date: '2027-02-04',
    time: '21:15',
    title: '欧洲央行 (ECB) 利率决议',
    region: '欧洲',
    category: '央行',
    snapshotKey: 'ecb_rate',
    watch: '关注欧元区降息步伐与经济增速指引。',
    matchKeywords: ['ecb', 'lagarde', 'european central bank', '欧央行', '欧洲央行']
  },
  {
    date: '2027-03-18',
    time: '02:00',
    title: '美联储 FOMC 利率决议（含点阵图）',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '季度重磅决议并更新全年点阵图，通常会引发美股、美债和黄金剧烈波动。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '点阵图']
  },
  {
    date: '2027-03-19',
    time: '11:00',
    title: '日本央行 (BOJ) 利率决议',
    region: '日本',
    category: '央行',
    snapshotKey: 'boj_rate',
    watch: '春斗加薪结果出炉后的关键议息，决定日本是否继续紧缩。',
    matchKeywords: ['boj', 'bank of japan', 'ueda', '日本央行', '日央行']
  },
  {
    date: '2027-04-29',
    time: '02:00',
    title: '美联储 FOMC 利率决议',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '关注美联储对通胀黏性和就业降温的最新判断。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '利率决议']
  },
  {
    date: '2027-06-17',
    time: '02:00',
    title: '美联储 FOMC 利率决议（含点阵图）',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '年中重磅点阵图更新，决定下半年降息次数预期。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '点阵图']
  },
  {
    date: '2027-07-29',
    time: '02:00',
    title: '美联储 FOMC 利率决议',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '关注夏季通胀与油价传导是否改变美联储路线。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '利率决议']
  },
  {
    date: '2027-09-23',
    time: '02:00',
    title: '美联储 FOMC 利率决议（含点阵图）',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '秋季点阵图更新，历来是美股波动率放大的窗口。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '点阵图']
  },
  {
    date: '2027-11-04',
    time: '02:00',
    title: '美联储 FOMC 利率决议',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '年底前关键利率指引。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '利率决议']
  },
  {
    date: '2027-12-16',
    time: '03:00',
    title: '美联储 FOMC 利率决议（含点阵图）',
    region: '美国',
    category: '央行',
    snapshotKey: 'us_fomc',
    watch: '收官议息并给出下一年利率路径。',
    matchKeywords: ['fomc', 'federal reserve', 'powell', '美联储', '点阵图']
  }
];

function pad2(n) {
  return String(n).padStart(2, '0');
}

function isUsDst(year, month) {
  return month >= 4 && month <= 10;
}

function daysInMonth(year, month) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function firstWeekdayOfMonth(year, month, targetDow) {
  const d = new Date(Date.UTC(year, month - 1, 1));
  const dow = d.getUTCDay();
  return 1 + ((targetDow - dow + 7) % 7);
}

function lastWeekdayOfMonth(year, month, targetDow) {
  const lastDay = daysInMonth(year, month);
  const d = new Date(Date.UTC(year, month - 1, lastDay));
  const dow = d.getUTCDay();
  return lastDay - ((dow - targetDow + 7) % 7);
}

function nextBusinessDay(year, month, day) {
  const maxD = daysInMonth(year, month);
  let d = Math.min(day, maxD);
  const dow = new Date(Date.UTC(year, month - 1, d)).getUTCDay();
  if (dow === 6) d = Math.min(d + 2, maxD);
  else if (dow === 0) d = Math.min(d + 1, maxD);
  return d;
}

function generateMonthlyChinaUsReports(nowDate) {
  const events = [];
  const baseYear = nowDate.getUTCFullYear();
  const baseMonth = nowDate.getUTCMonth() + 1;

  // Generate for prev month, current month, and next month so 7-day lookback + 14-day lookahead are always covered
  for (let offset = -1; offset <= 1; offset++) {
    const totalMonth = baseMonth - 1 + offset;
    const y = baseYear + Math.floor(totalMonth / 12);
    const m = ((totalMonth % 12) + 12) % 12 + 1;
    const usTime = isUsDst(y, m) ? '20:30' : '21:30';
    const ismTime = isUsDst(y, m) ? '22:00' : '23:00';

    // --- US Official & Industry Reports ---
    const ismDay = nextBusinessDay(y, m, 1);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(ismDay)}`,
      time: ismTime,
      title: '美国 ISM 制造业 PMI',
      region: '美国',
      category: '景气/行业',
      snapshotKey: 'us_ism',
      watch: '50 是荣枯线：高于 50 说明美国工业扩张（利好美股与铜），跌破则警惕经济放缓。',
      matchKeywords: ['ism', 'manufacturing pmi', '制造业pmi', '美国制造业']
    });

    const nfpDay = firstWeekdayOfMonth(y, m, 5); // 1st Friday
    events.push({
      date: `${y}-${pad2(m)}-${pad2(nfpDay)}`,
      time: usTime,
      title: '美国非农就业报告 (NFP)',
      region: '美国',
      category: '就业',
      snapshotKey: 'us_nfp',
      watch: '就业过强会推迟降息（利空美债/黄金），就业大降会引发衰退担忧（冲击美股）。',
      matchKeywords: ['nonfarm', 'payrolls', 'jobs report', 'unemployment', '非农', '就业报告']
    });

    const cpiDay = firstWeekdayOfMonth(y, m, 3) + 7; // ~2nd Wednesday
    events.push({
      date: `${y}-${pad2(m)}-${pad2(Math.min(cpiDay, 15))}`,
      time: usTime,
      title: '美国 CPI 通胀数据',
      region: '美国',
      category: '通胀',
      snapshotKey: 'us_cpi',
      watch: '物价高于预期说明通胀顽固，降息预期降温，美股和美债短线容易跳水。',
      matchKeywords: ['cpi', 'consumer price', 'inflation', '美国cpi', '通胀']
    });

    const retailDay = nextBusinessDay(y, m, 15);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(retailDay)}`,
      time: usTime,
      title: '美国零售销售（消费报告）',
      region: '美国',
      category: '景气/行业',
      snapshotKey: 'us_retail',
      watch: '美国经济 70% 靠消费，零售数据超预期说明经济韧性强，但也可能让利率维持高位。',
      matchKeywords: ['retail sales', '美国零售', '零售销售']
    });

    const pceDay = lastWeekdayOfMonth(y, m, 5); // Last Friday
    events.push({
      date: `${y}-${pad2(m)}-${pad2(pceDay)}`,
      time: usTime,
      title: '美国核心 PCE 物价指数',
      region: '美国',
      category: '通胀',
      snapshotKey: 'us_pce',
      watch: '美联储最看重的官方通胀尺子；若继续回落，打开降息空间，利好股市与黄金。',
      matchKeywords: ['pce', 'personal consumption', '核心pce', '个人消费支出']
    });

    // --- China Official & Industry Reports ---
    const cnTradeDay = nextBusinessDay(y, m, 8);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnTradeDay)}`,
      time: '11:00',
      title: '中国进出口贸易数据（海关总署）',
      region: '中国',
      category: '景气/行业',
      snapshotKey: 'cn_trade',
      watch: '看外贸出口韧性与大宗商品进口量，直接影响 A股/港股出口链与铜/原油需求预期。',
      matchKeywords: ['china exports', 'china trade', 'customs', '中国出口', '进出口', '贸易顺差']
    });

    const cnCpiDay = nextBusinessDay(y, m, 9);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnCpiDay)}`,
      time: '09:30',
      title: '中国 CPI & PPI 通胀报告（统计局）',
      region: '中国',
      category: '通胀',
      snapshotKey: 'cn_cpi',
      watch: '看内需恢复与工业品出厂价是否企稳回升，决定消费与顺周期板块盈利预期。',
      matchKeywords: ['china cpi', 'china ppi', 'deflation', '中国cpi', 'ppi', '统计局']
    });

    const cnCreditDay = nextBusinessDay(y, m, 12);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnCreditDay)}`,
      time: '16:00',
      title: '中国社融与新增信贷报告（央行）',
      region: '中国',
      category: '增长/信贷',
      snapshotKey: 'cn_credit',
      watch: '衡量国内实体借钱意愿与放水力度的核心指标，社融超预期通常提振 A股与港股。',
      matchKeywords: ['social financing', 'china loans', 'pboc', '社融', '新增贷款', '信贷']
    });

    const cnMacroDay = nextBusinessDay(y, m, 16);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnMacroDay)}`,
      time: '10:00',
      title: '中国经济三驾马车（工业/消费/投资）',
      region: '中国',
      category: '增长/信贷',
      snapshotKey: 'cn_macro',
      watch: '国家统计局月度国民经济运行报告，综合反映工厂开工、社会消费与基建地产温度。',
      matchKeywords: ['industrial output', 'retail sales', 'china gdp', '工业增加值', '社零', '固定资产投资']
    });

    const cnLprDay = nextBusinessDay(y, m, 20);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnLprDay)}`,
      time: '09:15',
      title: '中国 LPR 贷款市场报价利率',
      region: '中国',
      category: '央行',
      snapshotKey: 'cn_lpr',
      watch: '1年期与5年期 LPR 决定企业贷款与房贷利率；若下调，直接利好 A股/港股与地产链。',
      matchKeywords: ['lpr', 'loan prime rate', 'pboc', '贷款市场报价利率', '降息']
    });

    const cnPmiDay = daysInMonth(y, m);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cnPmiDay)}`,
      time: '09:30',
      title: '中国官方制造业 & 服务业 PMI',
      region: '中国',
      category: '景气/行业',
      snapshotKey: 'cn_pmi',
      watch: '国内最早出炉的月度经济体检表：站上 50 荣枯线说明工厂订单回暖，利好 A股/港股与铜。',
      matchKeywords: ['china pmi', 'nbs pmi', 'manufacturing pmi', '中国pmi', '制造业pmi', '官方pmi']
    });

    // --- Global Energy Industry Report ---
    const opecDay = nextBusinessDay(y, m, 13);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(opecDay)}`,
      time: '20:00',
      title: 'OPEC 月度原油市场报告 (MOMR)',
      region: '全球',
      category: '景气/行业',
      snapshotKey: 'opec_momr',
      watch: '给出全球原油需求预测与产油国产量变化，直接牵动 WTI 与布伦特原油期货走势。',
      matchKeywords: ['opec', 'crude', 'oil demand', '原油报告', '欧佩克']
    });

    // --- Asia-Pacific Tech & Trade Leading Reports ---
    const krExpDay = nextBusinessDay(y, m, 1);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(krExpDay)}`,
      time: '08:00',
      title: '韩国月度出口数据（全球贸易金丝雀）',
      region: '亚太',
      category: '景气/行业',
      snapshotKey: 'kr_exports',
      watch: '全球芯片与外贸最早的月度风向标，韩国半导体出口走强通常领先全球科技股盈利。',
      matchKeywords: ['korea exports', 'south korea', 'bok', '韩国出口', '半导体出口']
    });

    const siaDay = nextBusinessDay(y, m, 5);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(siaDay)}`,
      time: '22:00',
      title: 'SIA 全球月度半导体销售额报告',
      region: '全球',
      category: '景气/行业',
      snapshotKey: 'sia_chips',
      watch: '验证全球 AI 算力与芯片周期是否延续扩张，直接影响纳指与亚太科技链。',
      matchKeywords: ['semiconductor sales', 'sia', 'chip sales', '半导体销售', '芯片周期']
    });

    const twMoeaDay = nextBusinessDay(y, m, 20);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(twMoeaDay)}`,
      time: '16:00',
      title: '台湾经济部 (MOEA) 月度外销订单',
      region: '亚太',
      category: '景气/行业',
      snapshotKey: 'tw_moea',
      watch: '全球 AI 服务器与消费电子供应链最硬的订单晴雨表，超预期利好科技股与铜。',
      matchKeywords: ['taiwan export orders', 'moea', '外销订单', '台湾出口']
    });
  }

  return events;
}

function parseBeijingToEpochMs(dateStr, timeStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const [hh, mm] = (timeStr || '21:30').split(':').map(Number);
  return Date.UTC(y, m - 1, d, hh - 8, mm || 0, 0);
}

function matchNewsSummary(ev, newsData) {
  const keywords = (ev.matchKeywords || []).map((k) => k.toLowerCase());
  if (!keywords.length || !newsData) return { aiDigest: null, wireDigest: null };

  const liveItems = Array.isArray(newsData.items) ? newsData.items : [];
  const archivedItems = Array.isArray(newsData.report_digests) ? newsData.report_digests : [];
  const aiPool = [...liveItems, ...archivedItems];
  const headlines = Array.isArray(newsData.headlines) ? newsData.headlines : [];

  // Prefer AI-explained Tier-1 items (live + 10-day archived report_digests) within [-24h, +7d]
  const windowStart = ev.tsMs - 24 * 3600 * 1000;
  const windowEnd = ev.tsMs + 7 * 24 * 3600 * 1000;

  let aiDigest = null;
  for (const item of aiPool) {
    const itemMs = Number(item.ts || 0) * 1000;
    if (itemMs && (itemMs < windowStart || itemMs > windowEnd)) continue;
    const hay = `${item.title || ''} ${item.title_zh || ''} ${item.what || ''} ${item.takeaway || ''}`.toLowerCase();
    if (keywords.some((kw) => hay.includes(kw))) {
      const takeaway = item.takeaway || item.summary_zh || '';
      const facts = Array.isArray(item.facts) ? item.facts.slice(0, 3) : [];
      if (takeaway || facts.length > 0) {
        aiDigest = {
          type: 'ai',
          title: item.title_zh || item.title,
          takeaway,
          what: item.what || '',
          facts,
          source: item.source || '',
          url: item.url || ''
        };
        break;
      }
    }
  }

  let wireDigest = null;
  for (const row of headlines) {
    const rowMs = Number(row.ts || 0) * 1000;
    if (rowMs && (rowMs < windowStart || rowMs > windowEnd)) continue;
    const hay = `${row.title || ''} ${row.title_zh || ''}`.toLowerCase();
    if (keywords.some((kw) => hay.includes(kw))) {
      wireDigest = {
        type: 'wire',
        title: row.title_zh || row.title,
        takeaway: '',
        what: '',
        facts: [],
        source: row.source || '',
        url: row.url || ''
      };
      break;
    }
  }

  return { aiDigest, wireDigest };
}

export function getMacroReportBoard(newsData = null, reportSnapshots = null, nowDateInput = null) {
  const nowMs = nowDateInput ? new Date(nowDateInput).getTime() : Date.now();
  const nowDate = new Date(nowMs);
  const allRaw = [...FIXED_EVENTS, ...generateMonthlyChinaUsReports(nowDate)];

  const lookaheadMs = 14 * 24 * 3600 * 1000; // Next 2 weeks
  const lookbackMs = 7 * 24 * 3600 * 1000;   // Past 1 week

  const upcomingMap = new Map();
  const recentMap = new Map();

  for (const ev of allRaw) {
    const tsMs = parseBeijingToEpochMs(ev.date, ev.time);
    const diffMs = tsMs - nowMs;
    const key = `${ev.date}|${ev.title}`;

    if (diffMs >= -1 * 3600 * 1000 && diffMs <= lookaheadMs) {
      if (!upcomingMap.has(key)) {
        const diffHours = diffMs / 3600000;
        let countdown = '即将公布';
        if (diffHours > 0 && diffHours < 24) {
          countdown = `${Math.max(1, Math.round(diffHours))}小时后`;
        } else if (diffHours >= 24) {
          const days = Math.ceil(diffHours / 24);
          countdown = days === 1 ? '明天' : `${days}天后`;
        }
        upcomingMap.set(key, {
          ...ev,
          tsMs,
          countdown,
          isSoon: diffHours <= 48
        });
      }
    } else if (diffMs < -1 * 3600 * 1000 && diffMs >= -lookbackMs) {
      if (!recentMap.has(key)) {
        const daysAgo = Math.max(1, Math.floor(Math.abs(diffMs) / (24 * 3600 * 1000)));
        const enriched = { ...ev, tsMs };
        const { aiDigest, wireDigest } = matchNewsSummary(enriched, newsData);
        const snap = ev.snapshotKey && reportSnapshots ? reportSnapshots[ev.snapshotKey] : null;
        const officialDigest = snap
          ? {
              type: 'official',
              title: snap.headline || ev.title,
              takeaway: snap.takeaway || ev.watch || '',
              what: snap.detail || '',
              facts: Array.isArray(snap.facts) ? snap.facts : [],
              source: snap.source || '官方统计',
              url: ''
            }
          : null;

        let digest = null;
        if (aiDigest) {
          digest = {
            ...aiDigest,
            takeaway: aiDigest.takeaway || officialDigest?.takeaway || ev.watch || '',
            facts: aiDigest.facts.length > 0 ? aiDigest.facts : (officialDigest?.facts || [])
          };
        } else if (officialDigest) {
          digest = officialDigest;
        } else if (wireDigest) {
          digest = {
            ...wireDigest,
            takeaway: ev.watch || '',
            what: wireDigest.source ? `${wireDigest.title}（${wireDigest.source}）` : wireDigest.title
          };
        }

        recentMap.set(key, {
          ...enriched,
          daysAgoLabel: daysAgo === 1 ? '昨天已发布' : `${daysAgo}天前已发布`,
          digest
        });
      }
    }
  }

  const upcoming = Array.from(upcomingMap.values()).sort((a, b) => a.tsMs - b.tsMs);
  const recent = Array.from(recentMap.values()).sort((a, b) => b.tsMs - a.tsMs);

  return { upcoming, recent };
}

export function getUpcomingMacroEvents(backendEvents = null, maxCount = 5) {
  return getMacroReportBoard(null, null).upcoming.slice(0, maxCount);
}
