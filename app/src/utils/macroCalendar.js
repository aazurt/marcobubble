// Curated 2026-2027 official macro catalysts (Beijing Time, UTC+8)
// Covers FOMC, ECB, BOJ policy decisions + monthly US Non-Farm Payrolls (NFP) & US CPI.

const FIXED_EVENTS = [
  // 2026 Q4
  { date: '2026-12-10', time: '03:00', title: '美联储 FOMC 利率决议', region: '美国', watch: '看是否降息/加息及点阵图；若表态偏硬，美股、黄金和美债容易短线承压。' },
  { date: '2026-12-17', time: '21:15', title: '欧洲央行 (ECB) 利率决议', region: '欧洲', watch: '影响欧元汇率与全球流动性预期，进而间接带动美元指数波动。' },
  { date: '2026-12-18', time: '11:00', title: '日本央行 (BOJ) 利率决议', region: '日本', watch: '若日本意外加息，日元飙升容易引发全球套息交易平仓，冲击日股与美股。' },
  // 2027 Q1
  { date: '2027-01-28', time: '03:00', title: '美联储 FOMC 利率决议', region: '美国', watch: '全年首个议息决议，决定开年利率基调；偏鸽利好美股黄金，偏鹰压制风险资产。' },
  { date: '2027-01-22', time: '11:00', title: '日本央行 (BOJ) 利率决议', region: '日本', watch: '关注日本加息节奏与通胀展望，直接影响日元和日经指数。' },
  { date: '2027-02-04', time: '21:15', title: '欧洲央行 (ECB) 利率决议', region: '欧洲', watch: '关注欧元区降息步伐与经济增速指引。' },
  { date: '2027-03-18', time: '02:00', title: '美联储 FOMC 利率决议（含点阵图）', region: '美国', watch: '季度重磅决议并更新全年利率点阵图，通常会引发美股、美债和黄金剧烈波动。' },
  { date: '2027-03-19', time: '11:00', title: '日本央行 (BOJ) 利率决议', region: '日本', watch: '春斗加薪结果出炉后的关键议息，决定日本是否继续紧缩。' },
  // 2027 Q2
  { date: '2027-04-29', time: '02:00', title: '美联储 FOMC 利率决议', region: '美国', watch: '关注美联储对通胀黏性和就业降温的最新判断。' },
  { date: '2027-06-17', time: '02:00', title: '美联储 FOMC 利率决议（含点阵图）', region: '美国', watch: '年中重磅点阵图更新，决定下半年降息次数预期。' },
  // 2027 Q3-Q4
  { date: '2027-07-29', time: '02:00', title: '美联储 FOMC 利率决议', region: '美国', watch: '关注夏季通胀与油价传导是否改变美联储路线。' },
  { date: '2027-09-23', time: '02:00', title: '美联储 FOMC 利率决议（含点阵图）', region: '美国', watch: '秋季点阵图更新，历来是美股波动率放大的窗口。' },
  { date: '2027-11-04', time: '02:00', title: '美联储 FOMC 利率决议', region: '美国', watch: '年底前关键利率指引。' },
  { date: '2027-12-16', time: '03:00', title: '美联储 FOMC 利率决议（含点阵图）', region: '美国', watch: '收官议息并给出下一年利率路径。' }
];

function pad2(n) {
  return String(n).padStart(2, '0');
}

function isUsDst(year, month) {
  // Approximate US DST: April through October
  return month >= 4 && month <= 10;
}

function firstFridayOfMonth(year, month) {
  const d = new Date(Date.UTC(year, month - 1, 1));
  const dow = d.getUTCDay(); // 0=Sun ... 5=Fri
  const offset = (5 - dow + 7) % 7;
  return 1 + offset;
}

function secondWednesdayOfMonth(year, month) {
  const d = new Date(Date.UTC(year, month - 1, 1));
  const dow = d.getUTCDay(); // 3=Wed
  const firstWed = 1 + ((3 - dow + 7) % 7);
  return firstWed + 7;
}

function generateMonthlyUsEvents(nowDate) {
  const events = [];
  const startYear = nowDate.getUTCFullYear();
  const startMonth = nowDate.getUTCMonth() + 1;

  for (let i = 0; i < 3; i++) {
    const totalMonth = startMonth - 1 + i;
    const y = startYear + Math.floor(totalMonth / 12);
    const m = (totalMonth % 12) + 1;
    const t = isUsDst(y, m) ? '20:30' : '21:30';

    const nfpDay = firstFridayOfMonth(y, m);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(nfpDay)}`,
      time: t,
      title: '美国非农就业报告 (NFP)',
      region: '美国',
      watch: '就业过强会推迟降息（利空美债/黄金），就业大降会引发衰退担忧（冲击美股）。'
    });

    const cpiDay = secondWednesdayOfMonth(y, m);
    events.push({
      date: `${y}-${pad2(m)}-${pad2(cpiDay)}`,
      time: t,
      title: '美国 CPI 通胀数据',
      region: '美国',
      watch: '物价高于预期说明通胀顽固，降息预期降温，美股和美债短线容易跳水。'
    });
  }
  return events;
}

function parseBeijingToEpochMs(dateStr, timeStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const [hh, mm] = (timeStr || '21:30').split(':').map(Number);
  // Beijing is UTC+8
  return Date.UTC(y, m - 1, d, hh - 8, mm || 0, 0);
}

export function getUpcomingMacroEvents(backendEvents = null, maxCount = 5) {
  const nowMs = Date.now();
  const nowDate = new Date(nowMs);
  const raw =
    Array.isArray(backendEvents) && backendEvents.length > 0
      ? backendEvents
      : [...FIXED_EVENTS, ...generateMonthlyUsEvents(nowDate)];

  const horizonMs = 45 * 24 * 3600 * 1000;
  const upcoming = raw
    .map((ev) => {
      const tsMs = parseBeijingToEpochMs(ev.date, ev.time);
      const diffHours = (tsMs - nowMs) / 3600000;
      let countdown = '';
      if (diffHours <= 0) {
        countdown = '即将公布';
      } else if (diffHours < 24) {
        countdown = `${Math.max(1, Math.round(diffHours))}小时后`;
      } else {
        const days = Math.ceil(diffHours / 24);
        countdown = days === 1 ? '明天' : `${days}天后`;
      }
      return {
        ...ev,
        tsMs,
        diffHours,
        countdown,
        isSoon: diffHours > -2 && diffHours <= 48
      };
    })
    .filter((ev) => ev.tsMs >= nowMs - 2 * 3600 * 1000 && ev.tsMs <= nowMs + horizonMs)
    .sort((a, b) => a.tsMs - b.tsMs);

  // Deduplicate by date+title
  const seen = new Set();
  const deduped = [];
  for (const ev of upcoming) {
    const key = `${ev.date}|${ev.title}`;
    if (!seen.has(key)) {
      seen.add(key);
      deduped.push(ev);
    }
    if (deduped.length >= maxCount) break;
  }
  return deduped;
}
