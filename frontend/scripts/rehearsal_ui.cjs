/** 决策分支 UI 预演：逐场景应用快照 → 桌面/移动双端断言命中步骤与中文原因 → 截图。 */
const { chromium } = require('playwright-core');
const { execSync } = require('child_process');
const fs = require('fs');
const OUT = '/tmp/mp_shots/rehearsal';
fs.mkdirSync(OUT, { recursive: true });

const SCENARIOS = [
  // must/forbid 用 chip 完整前缀（「换仓日 今天/下次」「偶数日 今天/下次」），
  // 避免误伤月历图例「● 偶数日」；进攻禁偶数日 chip 与建仓提示，现金禁换仓日 chip
  { id: 'defense_enter', reasonText: '宏观转熊，进入防御', must: ['换仓日 下次'], forbid: ['偶数日 下次', '偶数日 今天', '熊已确认', '进攻盯', '今日无拆分插队', '安全区：'] },
  { id: 'attack_rotate_exhaust', reasonText: '进攻组合定期轮动', must: ['换仓日 今天'], forbid: ['偶数日 今天', '偶数日 下次', '下次允许建仓', '出清生效'] },
  { id: 'attack_rotate_bull', reasonText: '进攻组合定期轮动', must: ['换仓日 今天'], forbid: ['偶数日 今天', '下次允许建仓'] },
  { id: 'attack_hold', reasonText: '未到轮动日，继续持有', must: ['换仓日 下次'], forbid: ['偶数日 下次', '进攻盯'] },
  { id: 'split_clean', reasonText: '拆分风险命中持仓，立即清理换仓', must: ['拆分 T+1 命中持仓'], forbid: ['今日无拆分插队', '偶数日 下次'] },
  { id: 'defense_rebalance', reasonText: '防御组合定期再平衡', must: ['换仓日 今天', '偶数日 今天'], forbid: ['防御盯'] },
  { id: 'defense_hold', reasonText: '防御状态，继续持有', must: ['换仓日 下次', '偶数日 下次'], forbid: ['出清生效'] },
  { id: 'defense_exit', reasonText: '宏观转牛，退出防御回到进攻', must: ['偶数日 今天'], forbid: [] },
  { id: 'defense_exit_exhaust', reasonText: '宏观转牛，退出防御回到进攻', must: ['偶数日 今天'], forbid: ['出清生效：'] },
  { id: 'defense_hold_bull', reasonText: '宏观转牛，等待允许转攻日退出防御', must: ['偶数日 下次', '换仓日 下次'], forbid: ['防御盯'] },
  { id: 'initial_buy_defense', reasonText: '首次建仓', must: ['偶数日 今天'], forbid: ['换仓日 今天', '换仓日 下次', '现金盯'] },
  { id: 'initial_hold', reasonText: '未到允许建仓日（偶数日），保持现金', must: ['偶数日 下次'], forbid: ['换仓日 下次', '换仓日 今天'] },
  { id: 'up10_missing', reasonText: '宏观转熊，进入防御', must: ['按判熊处理'], forbid: ['偶数日 下次'] },
];

const BACKEND = '/Users/huangcheng/Desktop/workspace/pentad/backend';
const BE = process.argv[2] || 'http://localhost:5199';

(async () => {
  const browser = await chromium.connectOverCDP('http://localhost:9333');
  const ctx = browser.contexts()[0];
  const results = [];
  for (const sc of SCENARIOS) {
    execSync(`.venv/bin/python scripts/rehearsal.py --apply-ui ${sc.id}`, { cwd: BACKEND, encoding: 'utf8' });
    const page = await ctx.newPage();
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BE}/dictionary/today`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2200);
    const dHit = await page.locator('text=命中').count();
    const dReason = await page.locator(`text=${sc.reasonText}`).count();
    await page.screenshot({ path: `${OUT}/${sc.id}_desktop.png`, clip: { x: 0, y: 0, width: 1440, height: 1200 } });
    // 状态裁剪断言在桌面页取文本（移动壳 chip 文案不同，不参与 must/forbid）
    const dText = await page.evaluate(() => document.body.innerText);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${BE}/m/today`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);
    const mFired = await page.locator('.m-lane.fired').count();
    const mText = (await page.locator('.m-action-line').textContent().catch(() => '')) || '';
    await page.screenshot({ path: `${OUT}/${sc.id}_mobile.png` });
    const missMust = (sc.must ?? []).filter((t) => !dText.includes(t));
    const hitForbid = (sc.forbid ?? []).filter((t) => dText.includes(t));
    const pass = dHit >= 1 && dReason >= 1 && mFired === 1 && mText.includes(sc.reasonText)
      && missMust.length === 0 && hitForbid.length === 0;
    results.push({ id: sc.id, desktop_hit: dHit, desktop_reason: dReason, mobile_fired: mFired, missMust, hitForbid, pass });
    console.log(JSON.stringify(results[results.length - 1]));
    await page.close();
  }
  fs.writeFileSync(`${OUT}/report.json`, JSON.stringify(results, null, 1));
  const ok = results.filter((r) => r.pass).length;
  console.log(`===== UI ${ok}/${results.length} =====`);
  process.exit(ok === results.length ? 0 : 1);
})().catch((e) => { console.error('FAIL', e.message); process.exit(1); });
