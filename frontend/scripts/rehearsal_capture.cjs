/** 单轮捕获 13 张场景全页截图（带标牌），供逐张审阅。 */
const { chromium } = require('playwright-core');
const { execSync } = require('child_process');
const fs = require('fs');
const OUT = '/tmp/mp_shots/rehearsal_final';
fs.mkdirSync(OUT, { recursive: true });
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
(async () => {
  const browser = await chromium.connectOverCDP('http://localhost:9333');
  const ctx = browser.contexts()[0];
  const page = await ctx.newPage();
  await page.setViewportSize({ width: 1440, height: 950 });
  for (const [i, [id, desc]] of SCENARIOS.entries()) {
    execSync(`.venv/bin/python scripts/rehearsal.py --apply-ui ${id}`, { cwd: BACKEND, encoding: 'utf8' });
    await page.goto('http://localhost:5199/dictionary/today', { waitUntil: 'networkidle' });
    await page.waitForTimeout(1800);
    await page.evaluate(([n, d]) => {
      const el = document.createElement('div');
      el.style.cssText = 'position:fixed;top:60px;right:14px;z-index:9999;background:#10151c;color:#fff;padding:10px 16px;border-radius:10px;font-size:14px;line-height:1.7;max-width:460px;border:1px solid #cf1322;box-shadow:0 4px 16px rgba(0,0,0,.4)';
      el.innerHTML = `<b style="color:#ff7875">场景 ${n}/13</b> · ${d}`;
      document.body.appendChild(el);
    }, [i + 1, `<b>${id}</b> ${desc}`]);
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${OUT}/${String(i + 1).padStart(2, '0')}_${id}.png`, fullPage: true });
    console.log('captured', i + 1, id);
  }
  await page.close();
  console.log('CAPTURE_DONE');
  process.exit(0);
})().catch((e) => { console.error('FAIL', e.message); process.exit(1); });
