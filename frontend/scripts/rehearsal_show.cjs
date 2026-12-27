/** 决策分支现场放映：每 10 秒切换一个场景并刷新，页面右上角浮场景标牌。Ctrl+C 或 kill 停止。 */
const { chromium } = require('playwright-core');
const { execSync } = require('child_process');

const SCENARIOS = [
  ['defense_enter', '判熊（危险+up10 36%>35）→ 当天切防御'],
  ['attack_rotate_exhaust', '恐慌出清（up10 34%≤35 判非熊）+ 轮动日 → 照常换票'],
  ['attack_rotate_bull', '安全区 + 轮动日 → 定期轮动'],
  ['attack_hold', '安全区 + 非节点 → 装死（持仓漂移）'],
  ['split_clean', '拆分 T+1 命中持仓 + 非节点 → 插队强换（合成 payload）'],
  ['defense_rebalance', '判熊 + 轮动日 → 防御再平衡'],
  ['defense_hold', '判熊 + 非节点 → 防御装死'],
  ['defense_exit', '象限解除 + 偶数日 → 切进攻'],
  ['defense_exit_exhaust', '恐慌出清（up10 28%≤30）+ 偶数日 → 出防门开'],
  ['defense_hold_bull', '非熊 + 奇数日 → 装死（提示宏观转牛）'],
  ['initial_buy_defense', '现金 + 判熊 + 偶数日 → 首次建仓（防御）'],
  ['initial_hold', '现金 + 奇数日 → 持币等待'],
  ['up10_missing', 'up10 缺失 + 危险象限 → 按判熊处理'],
];
const BACKEND = '/Users/huangcheng/Desktop/workspace/pentad/backend';
const URL = 'http://localhost:5199/dictionary/today';
const HOLD_MS = 10000;

(async () => {
  const browser = await chromium.connectOverCDP('http://localhost:9333');
  const ctx = browser.contexts()[0];
  let page = ctx.pages().find((p) => p.url().includes(':5199'));
  if (!page) page = await ctx.newPage();
  await page.setViewportSize({ width: 1440, height: 950 });
  console.log(`放映开始：${SCENARIOS.length} 个场景 × ${HOLD_MS / 1000}s，循环播放`);
  let round = 0;
  for (;;) {
    round += 1;
    for (const [i, [id, desc]] of SCENARIOS.entries()) {
      execSync(`.venv/bin/python scripts/rehearsal.py --apply-ui ${id}`, { cwd: BACKEND, encoding: 'utf8' });
      await page.goto(URL, { waitUntil: 'networkidle' }).catch(() => {});
      await page.evaluate(
        ([badge, n, total, r]) => {
          let el = document.getElementById('rehearsal-badge');
          if (!el) {
            el = document.createElement('div');
            el.id = 'rehearsal-badge';
            el.style.cssText =
              'position:fixed;top:64px;right:16px;z-index:9999;background:#10151c;color:#fff;' +
              'padding:10px 16px;border-radius:10px;font-size:13px;line-height:1.7;max-width:420px;' +
              'box-shadow:0 4px 16px rgba(0,0,0,.35);border:1px solid #cf1322';
            document.body.appendChild(el);
          }
          el.innerHTML = `<b style="color:#ff7875">预演 ${r} · ${n + 1}/${total}</b><br>${badge}`;
        },
        [`<b>${id}</b> · ${desc}`, i, SCENARIOS.length, round],
      );
      console.log(`[round ${round}] ${id} — ${desc}`);
      await page.waitForTimeout(HOLD_MS);
    }
  }
})().catch((e) => { console.error('FAIL', e.message); process.exit(1); });
