# 决策分支预演 SOP（盘中场景的本地彩排）

全天候引擎的盘中判定只有交易时段才能真实观察；本 SOP 让你在任意时间把
`step_day` 的全部决策分支（进攻 4 条 / 防御 3 条 / 现金 2 条 / 牛攻熊空特例 + 滞回与出清边界）
在**本地库副本**上演练一遍：引擎断言 + 全链路 preview + 桌面/移动 UI 截图自审。
原库全程只读，跑完自动删除副本并校验 md5。

## 三层验证

| 层 | 位置 | 验证什么 | 何时跑 |
|---|---|---|---|
| Tier 1 引擎矩阵 | `backend/tests/test_decision_matrix.py` | 纯 `step_day`：18 个断言覆盖 12 个 reason 码、滞回双侧、up10 缺失、split_clean 剔除补足、8 位小数稳定 | 每次 pytest（已常跑） |
| Tier 2 全链路 | `backend/scripts/rehearsal.py --all` | DB checkpoint + 日历网格 + fact_macro_daily 行 + 排名快照 → `build_today_preview`，13 场景 reason/状态转移断言 | 改 preview/事实层后 |
| Tier 3 UI 预演 | `frontend/scripts/rehearsal_ui.cjs` | 每场景写 `allweather_preview` 快照 → 桌面 + 移动今日页断言命中泳道/中文原因 → 截图 | 改流水线卡/今日页后、发版前 |

## 快速命令

```bash
# Tier 1+2（无需服务）
cd backend && .venv/bin/python -m pytest tests/test_decision_matrix.py -q
.venv/bin/python scripts/rehearsal.py --prepare
.venv/bin/python scripts/rehearsal.py --all          # 期望 13/13
.venv/bin/python scripts/rehearsal.py --cleanup      # 校验原库 md5 未变

# Tier 3（需要预演服务）
cd backend
PENTAD_HOME=/tmp/pentad_rehearsal PENTAD_ENABLE_SCHEDULER=0 \
  .venv/bin/python -m uvicorn app.main:app --port 8004 &
cd ../frontend
VITE_API_TARGET=http://127.0.0.1:8004 npx vite --port 5199 --strictPort &
NODE_PATH=<含 playwright-core 的 node_modules> node scripts/rehearsal_ui.cjs   # 期望 UI 13/13
# 截图与 report.json 在 /tmp/mp_shots/rehearsal/
```

## 场景清单（SCENARIOS 单一事实源在 rehearsal.py）

昨日状态 × 危险象限 × up10 带（>35 / 灰区 / ≤30 / 缺失）× 网格（轮动 6k+4 / 偶数 / 奇数）：
defense_enter、attack_rotate_exhaust（出清日照常轮动）、attack_rotate_bull、attack_hold、
split_clean（合成 payload）、defense_rebalance、defense_hold、defense_exit、
defense_exit_exhaust（出清开转攻门）、defense_hold_bull、initial_buy_defense、
initial_hold、up10_missing（缺失按判熊）。

## 世界构造原理（只写副本）

- **宏观**：向 `fact_macro_daily` INSERT 一行 `signal_date=TODAY`（settled 路径直通引擎）
- **网格奇偶**：删除 `2026-12-20` 之前的若干 `trade_calendar` 日（不改数据只改索引），
  且保证 PREV 与 TODAY 之间无合成日（checkpoint 连续性要求前一日恰为 PREV）
- **昨日状态**：UPDATE `allweather_state_daily` 最后一行（attack/defense/cash；cash 清空持仓行）
- **行情**：`PreviewRequest.quotes` 注入"当日"合成批次（time=TODAY），否则全部 stale → blocked_price_missing
- **排名**：直接复用库内最近 `ranking_attack/defense` 快照 payload
- **split_clean**：依赖真实拆分事件链路过重，UI 层用合成 payload 覆盖，引擎层由 Tier 1 断言

## 加新场景

在 `rehearsal.py::SCENARIOS` 加一行（state/risk/up10/grid/expect/next_state），
并同步 `rehearsal_ui.cjs::SCENARIOS` 的 reasonText；Tier 1 在矩阵测试里补断言。

## 预演 harness 自身的坑（已修，勿回退）

- **基线恢复**：`set_grid` 的日历删除与 `set_state` 的 cash 持仓清空都会跨场景累积破坏世界，
  首次运行时把基线快照存到 `cal_baseline.json` / `state_baseline.json` / `pos_baseline.json`，
  每次 apply 先恢复再改
- **日历延伸**：真实日历止于年末，`prepare` 补 2027 年 1 月工作日，否则 calendar section
  的"下次换仓"合法为空、chip 显示"—"
- **服务生命周期**：`--cleanup` 删库后运行中的 uvicorn 仍持有旧 fd（WAL 更会污染新副本）；
  顺序必须 kill → rm → prepare → start
- **UI 断言取文本时机**：must/forbid 在桌面阶段取 `innerText`（移动壳 chip 文案不同）；
  chip 断言用完整前缀「换仓日 今天/下次」「偶数日 今天/下次」，避免误伤月历图例「● 偶数日」
- **世界必须按状态自洽**：`set_state('attack')` 要同步重写持仓为进攻篮子
  （5 只权益等权、真实最近收盘为基准），否则截图出现"状态进攻、持仓 60% 国债"
- **split_clean 合成底稿现取**：先跑 attack_hold 拿进攻态 payload 再改 reason
  （不能捞库里"最近快照"——上一场景可能是防御态）；并把命中票从目标名单
  换成攻击榜首未持有代码，与"清理换仓"语义一致

## 已固化的历史发现（回归锚点）

1. `cash_enter` 是牛攻熊空专用第 12 个 reason（转现金不复用 defense_enter）——引擎正确，勿"修"
2. 防御态偶数日但非轮动节点 + 判熊 → `defense_hold` 而非 defense_rebalance（再平衡只认 6k+4）
3. 移动端"今日动作"必须 preview.reason_text 优先（曾因读 official 显示昨日原因）
4. WAL 模式库不能直接拷文件（丢未 checkpoint 页），必须 sqlite3.backup
5. 信息按持仓状态裁剪（2026-12-27 精简）：进攻态不展示偶数日/下次允许建仓，现金态不展示换仓日/调仓网格；
   熊已确认/出清生效/安全区三 tag、"××盯…"观察句、"今日无拆分插队"属重复表述已删（无事不报）
