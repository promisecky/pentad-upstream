# ETF 分类设计说明

> ETF 分类的默认种子在代码库 CSV（`etf_categories_static.csv` / `etf_industry_exposures_static.csv`），
> 首次落库后由数据库作为运行期事实源；分类、行业、板块下拉元数据与单只 ETF 的分类关联/行业暴露
> 均可通过分类页在线增删改查，并可通过手动触发的内嵌 Agent 给出分析与受控变更建议。
> 不含自动分类规则引擎、待标记/已确认状态；所有影响策略的改动都记录分类版本并写待修复日志。

## 1. 分类为了回答什么问题

分类不是给 ETF 贴一个漂亮标签，而是回答四个策略问题：

1. **谁进入主题份额过热池？** 只有 `industry_theme` 进入 `theme_share_growth20` 和行业拆分风险池。
   宽基、风格策略、跨境、债券、商品货币、区域/国企等综合主题不进池，否则会污染主题过热信号。
2. **拆分了，谁应该被降权？** 单一行业 ETF 按 `industry` 降权 0.20；带板块归属的小宽基（科创/创业/双创）按 `board` 联动降权 0.20，大宽基不参与。
3. **哪些 ETF 只是板块归属信息？** 行业主题、风格、其他 ETF 的 `board` 只用于展示、检索和人工理解，
   不额外触发宽基联动扣分，避免双重惩罚。
4. **怎样防止数据变来变去？** 分类、行业、板块元数据与单只 ETF 关联都统一经后端写入入口校验，
   任何影响策略/拆分的改动递增 `etf_category_revision` 并写 `etf_data_change`，重建后才改变派生结果；
   静态 CSV 只作为缺失数据的默认种子，不覆盖已有编辑。

## 2. 六个分类的边界

| 分类 | 含义 | 收什么 | 不收什么 |
|---|---|---|---|
| `industry_theme` | 单一行业或边界清晰的行业主题 | 半导体、通信、计算机/AI、新能源、医药、消费、金融、有色周期、军工、农业、公用事业、高端制造等 | 宽基指数、宽基风格因子、区域主题、国企/央企综合改革、主动均衡、跨境、债券、商品货币 |
| `broad` | 宽基市场指数 | 沪深300、中证500/1000/2000、A500/A50、上证50/180/指数、深证成指/100、创业板/创业板50/综指、科创50/100/200/综指、双创50、国证2000、MSCI A股等；以及跟踪这些宽基指数的增强产品 | 单一行业子指数、红利/价值/成长/低波/现金流/ESG/质量/等权等因子策略 |
| `style` | 风格、因子与主动策略 | 红利、低波、价值、成长、质量、现金流、ESG、基本面、等权、治理、指数增强（非宽基指数本身）、主动价值/红利/成长/均衡等 | 纯宽基指数、单一行业 ETF、债券、跨境、商品货币 |
| `cross_border` | 境外/跨境与港股通 | 恒生、港股通、中概、纳指、标普500、日经、欧洲、沙特、巴西、东南亚、中韩、新兴亚洲等 QDII/互联互通产品 | A 股宽基/行业/红利、仅有“沪港深”但以 A 股为主的宽基需单独判断 |
| `bond` | 债券 ETF | 国债、地方债、政金债、信用债、公司债、城投债、可转债、科创债、短融等 | 股票 ETF、黄金/商品 |
| `other` | 商品、货币、区域/政策综合及其他 | 黄金、豆粕、有色/能化期货、货币 ETF、区域主题（大湾区/成渝/湖北/张江等）、国企/央企/民企改革等综合主题 | 有明确单一行业暴露的行业 ETF、宽基与风格 ETF |

### 判定顺序

1. 先看资产属性：债券 → `bond`；商品/货币/期货 → `other`；海外/港股/跨境 → `cross_border`。
2. 再看宽基/风格：纯宽基市场指数及宽基指数增强 → `broad`；因子倾斜或主动策略 → `style`。
3. 再看行业：只有单一行业/边界清晰的行业主题 → `industry_theme`，按底层指数的主要行业暴露给 `industry`。
4. 剩余区域、国企/央企改革、民企、政策综合、主动均衡等 → `other` 或 `style`（按是否策略因子判定）。

## 3. 行业字段 `industry`

18 个行业枚举（`marketdata/categories.py::INDUSTRIES`）：

- 半导体/芯片、通信、电子/消费电子、计算机/人工智能、科技/TMT
- 新能源/光伏、军工/国防、医药/医疗、消费、金融
- 有色/周期、高端制造、汽车、传媒/游戏、农业、公用事业、基建/地产/交运
- 其他/综合（不参与行业拆分降权）

原则：

- 按**底层指数主要暴露**判断，不按名称字面机械匹配；
- 名称里的基金公司简称不能误判，例如“工业有色ETF中银证券”是 `resources`，不是 `finance`；
- 生物科技、疫苗、医疗器械归 `healthcare`，不因名称有“科技”归 `technology`；
- 绿色能源归 `new_energy`，不因“能源”归 `resources`；
- 中证500医药卫生、中证800食品饮料、上证180金融等行业子指数，按行业主题归类，不因为含宽基名称归 `broad`。

## 4. 宽基板块 `board` 与联动

板块只描述“属于哪个市场板块”，不是行业：

- `star`：科创板宽基/科创板主题（科创50/100/200/综指、科创芯片/AI/医药等）
- `chinext`：创业板宽基/创业板主题（创业板、创业板50、创业板综、创业大盘、创业板新能源/电池/AI/软件等）
- `star_chinext`：双创/科创创业（双创50、科创创业50、科创创业AI等）

规则：

- `board` 随分类关联维护，可在分类清单行内编辑或由 Agent 建议后手动应用；板块关联行业在管理页维护；
- 只有 `category='broad'` 且带 `board` 归属的小宽基 ETF（科创/创业/双创）命中关联行业拆分风险时扣 0.20；沪深300/中证500等大宽基不参与；
- 行业主题、风格、其他 ETF 的 `board` 仅作板块归属展示，不参与联动扣分；
- `bond/cross_border` 不填板块（“科创债ETF”不是科创板宽基）；
- 行业拆分风险（0.20）优先于小宽基联动（0.20），两者不叠加。

## 5. 维护、元数据与修复纪律

- **默认种子**：代码库 `etf_categories_static.csv`（列：`code,category,industry,board`）与
  `etf_industry_exposures_static.csv`（`code,industry,weight`）只作为默认快照；旧库启动时由
  `ensure_category_schema` 迁移为四列并清理旧规则表。`sync_static_categories` 只为尚无分类/暴露的 ETF
  补默认值，不覆盖也不删除已有数据库记录；静态文件与当前库不一致时不再强行回写。
- **运行期元数据**：四张数据库表保存可维护的下拉选项，首次由代码默认常量播种（`app_meta` 标记
  `etf_classification_metadata_seeded`），之后运行期读写均以数据库为准：
  - `etf_category_option(value, label, description, sort_order, allow_industry, allow_board)`
  - `etf_industry_option(value, label, description, sort_order)`
  - `etf_board_option(value, label, description, sort_order)`
  - `etf_board_industry_link(board, industry)`（小宽基联动行业）
- **写入入口**：网页与 Agent 的写操作统一走 `finance/marketdata/repositories/classification_admin.py`
  （选项 CRUD 委托 `metadata.py`），经 `application/commands/classification.py::ManageEtfClassification`
  暴露给 HTTP。不保留第二套写入路径，也不提供规则引擎/`source/note/confirmed_at`/待确认状态。
- **校验**：分类关联按对应分类的 `allow_industry/allow_board` 校验主行业与板块；行业主题暴露权重合计
  必须 100%、必须包含主行业且主行业为最大权重；行业元数据删除前检查主行业/暴露/板块关联引用，
  分类与板块删除前检查分类关联与板块关联引用，仍被引用则拒绝。
- **版本与修复**：单只 ETF 关联/暴露变化、关联移除、板块关联行业变化会递增
  `etf_category_revision` 并写 `etf_data_change(source='category', repair_from='2015-01-01')`，由盘后结算/
  夜间份额/自检触发受影响区间的宏观 → 排名 → 全天候重建。仅修改选项显示名称/说明/排序或分类
  `allow_*` 开关不触碰派生版本。
- **产品族一致性**：同一产品的不同基金公司份额应保持相同分类，例如所有“创业板电池ETF”都是
  行业主题 / 新能源·光伏 / 创业板宽基归属；页面编辑和 Agent 建议都应以产品族与底层指数暴露为依据。

## 6. 2026-12-19 全量人工复核

对全部 1915 只 ETF（约 600 个产品族）按底层指数与产品族逐族人工判定，不使用关键词规则自动覆盖。
本轮共写入 145 条变更：144 只既有分类修正 + 1 只未分类产品（`158122 创业板金融科技ETF易方达`）补齐。

主要修正：

| 变更 | 数量 | 示例与判定依据 |
|---|---:|---|
| `industry_theme → other` | 49 | 区域/国企央企/一带一路/长江保护/综合政策主题：`央企创新ETF`、`粤港澳大湾区ETF`、`长三角领先ETF`、`一带一路ETF`、`G60创新ETF` 等，不是单一行业暴露 |
| `broad → style` | 41 | 宽基因子与 ESG/现金流/等权产品：`沪深300成长/价值/红利/现金流ETF`、`A500红利低波ETF`、`中证500ESG基准ETF`、`创业板成长/价值ETF` 等 |
| `industry_theme → style` | 12 | 均衡主动、责任、可持续发展、创新100：`均衡主动ETF`、`责任ETF`、`可持续发展ETF`、`创新100ETF` |
| `industry_theme → broad` | 12 | `A股ETF`、`创50ETF`、`深证主板50ETF`、`核心50ETF`、`漂亮50ETF`、`民企300ETF` |
| `other → cross_border` | 8 | `中韩半导体ETF`、`东南亚科技ETF`、`巴西ETF`、`教育ETF`、`新兴亚洲ETF`、`新经济ETF`、`道琼斯ETF` |
| `broad → industry_theme` | 6 | 行业子指数：`中证500医药卫生`、`中证500原材料`、`中证500工业`、`中证800食品饮料`、`中证800汽车与零部件`、`上证180金融` |
| `style → broad` | 4 | 宽基指数增强：`1000增强ETF`、`500增强ETF`、`上证增强ETF` |
| `cross_border → style` | 2 | A 股红利：`标普A股红利ETF`、`标普中国A股红利100ETF` |
| `other → industry_theme` | 1 | `158108 创业板电池ETF易方达` 归新能源·光伏（全部创业板电池 ETF 同族一致） |
| `style → other` | 1 | `大宗商品ETF` |

行业修正：`创业板金融科技ETF` → `computer`；`工业有色ETF` → `resources`；`生物科技ETF`/`国证疫苗与生物科技ETF` → `healthcare`；`绿色能源ETF` → `new_energy`；`中证内地运输主题ETF` → `infrastructure`。

复核后分布：`industry_theme 876`、`broad 404`、`cross_border 283`、`style 217`、`other 94`、`bond 41`；
18 个行业枚举均有覆盖，`industry_theme/other` 清空为 0；全部 1915 只 ETF 已完成分类。

派生数据已按 `2015-01-05 → 2026-12-18` 全量重算（宏观 → 排名 → 全天候），`etf_data_change` 待修复清零，
`allweather_history_revision` 递增以触发记录页缓存重建。重算后最新净值 `17.15033381`：
近 3 年收益由 230.42% 升至 248.35%（最大回撤 -11.93%，Calmar 4.30 → 4.54），
2026 年以来收益由 53.46% 升至 61.70%。

## 7. 默认快照与分类页

第 6 节复核后的 1915 只 ETF 分类已全部固化到 `backend/app/finance/marketdata/etf_categories_static.csv`，
作为首次部署/缺数据的默认种子；本地 `etf_category` 表保持 `code, category, industry, board` 四列，
`etf_category_rule` 与 `etf_category_bootstrapped_at` 已清理。前端分类页 `/dictionary/data/etf-categories`
现有四个 Tab：

- **分类清单**：汇总、分类/行业/板块筛选、搜索、分页；行内「编辑 / 设置分类」可维护分类、主行业、板块、
  行业暴露，未分类标的可设置分类，已关联标的可「移除关联」。
- **行业暴露**：行业主题 ETF 多行业暴露清单，支持搜索、包含行业、仅多行业筛选与行内编辑。
- **规则与配置**：数据覆盖、拆分风险参数、规则版本、分类/行业/板块说明与默认种子信息。
- **管理与 Agent**：子页「元数据管理」增删改查分类/行业/板块下拉选项与板块关联行业；
  子页「Agent 分析」配置供应商/API Key/模型、查看与复制提示词及协议、手动发起分析/纠错/优化并应用建议。

## 8. 行业暴露（多对多权重）

单值 `industry` 只表示主行业；策略拆分风险实际使用独立的**多行业暴露**层：

- 默认种子文件：`backend/app/finance/marketdata/etf_industry_exposures_static.csv`（`code,industry,weight`），
  覆盖初始 `industry_theme` ETF，按产品族维护，权重合计 100%；主行业必须在暴露中且权重最高；
- 数据表：`etf_industry_exposure(code, industry, weight)`；`sync_static_exposures` 只为尚无暴露记录的
  行业主题 ETF 播种默认值，不覆盖已有编辑；缺失记录的行业主题 ETF 读取时按主行业 100% 兜底；
  页面/Agent 的暴露写入统一走 `classification_admin.save_industry_exposures`，变化递增
  `etf_category_revision` 并写 `etf_data_change`；
- 匹配规则：拆分风险窗口内，取该 ETF 暴露的活跃行业中**最大暴露**，达到 `SPLIT_EXPOSURE_THRESHOLD = 0.30`
  视为命中，固定扣 0.20；多行业同时活跃只扣一次，不叠加；未命中行业再查小宽基 `board` 联动；
- 展示：`industry` 仍展示主行业，因子明细追加 `split_industry / split_exposure`，说明具体命中哪个行业及暴露；
- 例子：`588010 科创新材料ETF博时` 主行业 `resources`，暴露为 `resources 40% / semiconductor 30% / new_energy 20% / manufacturing 10%`；
  半导体拆分时达到 30% 阈值，会扣 0.20，不再因为主行业是资源而漏判。


## 9. 内嵌分类 Agent（手动 + 自动新增分类）

分类页「管理与 Agent → Agent 分析」内嵌一个只做分析与建议的 Agent，用于简单数据分析、纠错和行业暴露优化。
页面手动触发时只返回建议、不直接写库；另有每日 00:20 的新增 ETF 自动分类定时任务复用同一 Agent 与校验写入口（见 9.5）。

### 9.1 配置与密钥

- 预置供应商 `deepseek`，默认模型 `deepseek-chat`，默认地址 `https://api.deepseek.com/chat/completions`
  （OpenAI 兼容 chat completions，JSON 输出模式；部分兼容网关不支持 `response_format` 时后端自动去掉重试一次）；
- 前端提供供应商 / API Key / 模型 / Base URL 配置。API Key 只保存在浏览器 `localStorage`
  （key `pentad.etf-category.agent.v1`），随每次请求的 `api_key` 发给本机后端；不写数据库、不写日志、不写入代码；
- 后端密钥优先级：本次请求 `api_key` → 环境变量 `DEEPSEEK_API_KEY` → `PENTAD_AGENT_API_KEY`；
  `/agent/config` 只返回环境变量密钥是否已配置的布尔值，绝不返回密钥内容；
- 未配置密钥时仍能查看提示词/协议，发起 chat 返回 400 并提示缺少 DeepSeek API Key；
  定时任务需要的密钥只从后端环境变量读取：后端启动时会调用 `load_agent_env()`，按
  `PENTAD_AGENT_ENV_FILE`（未设置则 `~/.config/pentad/agent.env`）加载本机私有 env 文件，
  只补未设置的 `DEEPSEEK_API_KEY` / `PENTAD_AGENT_API_KEY` / `DEEPSEEK_MODEL` / `DEEPSEEK_BASE_URL`，
  不覆盖已有环境变量、不打印内容；文件建议 `chmod 600` 且不得提交仓库。

### 9.2 提示词与协议

- 提示词版本 `etf-classification-agent-v2`，后端从当前数据库元数据动态生成，页面可查看和复制：
  - 系统提示词：分类准则（六个分类边界、判定顺序、主行业与多行业暴露规则、拆分风险与 T+1 clean 规则）、
    当前可用分类/行业/板块与关联行业元数据、规则版本、允许的变更动作和输出 JSON 协议；
  - 任务提示词：`analyze`（分析范围合理性）、`correct`（纠错）、`optimize_exposure`（优化行业暴露比例）。
- 请求：

  ```json
  {
    "provider": "deepseek",
    "api_key": "可选；前端本地配置，后端可回退环境变量",
    "model": "可选；默认 deepseek-chat",
    "base_url": "可选；默认 https://api.deepseek.com/chat/completions",
    "message": "用户输入的分析/纠错/优化目标",
    "context": {
      "active_tab": "list | exposures | config | manage",
      "filters": {"category": "...", "industry": "...", "board": "...", "q": "..."},
      "visible_codes": ["510300"],
      "selected_codes": ["510300"]
    }
  }
  ```

- 后端按 `context` 只读截取当前范围 ETF 分类/暴露快照（`selected_codes` 优先，否则按 `category/industry/board/q`；
  支持暴露页的 `exposure_industry/exposure_multi_only/exposure_q`，先按全部条件过滤再截断，最多 160 条并标记
  `truncated`）；快照同时带 `total_matching / returned / summary_basis / summary`（按分类、主行业、板块和
  多行业数量汇总当前返回行），帮助模型在截断时理解样本结构；与页面参数、用户问题一起拼入用户提示词；
- 响应：

  ```json
  {
    "provider": "deepseek",
    "model": "deepseek-chat",
    "reply": "中文分析说明",
    "changes": [
      {
        "action": "set_classification | set_exposures | set_board_industries",
        "payload": {"code": "588010", "exposures": [{"industry": "resources", "weight": 0.4}]},
        "reason": "依据"
      }
    ],
    "warnings": ["解析提示（可选）"],
    "usage": {
      "prompt_tokens": 2422,
      "completion_tokens": 186,
      "total_tokens": 2608,
      "prompt_cache_hit_tokens": 384,
      "prompt_cache_miss_tokens": 2038
    }
  }
  ```

- Agent 只能返回三种受控动作；不存在的代码/分类/行业/板块、非法权重等会在应用阶段被后端拒绝。
  模型回复不是合法 JSON 时按普通文本返回并给出 warning；单条变更格式非法时忽略并记 warning。


### 9.4 上下文与提示词缓存优化

为了让 Agent 尽量理解当前页面上下文、同时控制长上下文成本：

- **稳定前缀在前**：系统提示词顺序固定为「角色与分类准则 → 允许动作 → 上下文数据说明 → 输出协议 →
  当前元数据快照（放最后）」。规则、动作与协议不随数据库元数据变化；元数据修改时前面的稳定前缀仍可命中缓存；
- **动态数据规范化**：用户提示词顺序固定为「context → scope_data → 用户问题（放最后）」；
  `filters` 按键排序、`visible_codes/selected_codes` 去重排序、JSON 使用确定性紧凑序列化，
  等价请求生成相同前缀，便于 DeepSeek 自动前缀缓存覆盖系统提示词乃至当前范围快照；
- **同一范围连续提问更省**：同一 `selected_codes/筛选` 下只改用户问题时，系统提示词与范围数据前缀均可命中缓存；
  切换范围后至少系统提示词前缀仍可命中；
- **用量可见**：DeepSeek 原始响应的 `usage.prompt_cache_hit_tokens / prompt_cache_miss_tokens` 会被解析为
  chat 响应的 `usage`，页面在回复标签旁显示输入/缓存命中/未命中/输出 token 数，便于观察成本和缓存效果；
- **上下文边界**：远端预览仍是只读范围快照，不含行情/净值/回测或拆分事件历史；`truncated=true` 时提示模型
  不得对被截断标的推断，并提示用户缩小筛选或勾选标的。
### 9.3 手动应用与边界

- 页面把回复展示为分析文本 + 建议变更列表；用户可勾选、也可全选/清空，点击「应用选中变更」并二次确认
  （提示会写入数据库与待修复变化，历史排名/全天候需重建后生效）；
- `POST /api/etfs/categories/agent/apply` 顺序调用与网页相同的校验写入入口（`classification_admin` /
  `metadata.set_board_industries`），不提供 Agent 专用写表路径；逐条提交、遇错带序号抛 ValueError
  （此前已成功的条目不回滚）；不自动触发重建；
- 页面手动调用不写入 `ops_task_run`、不参与定时任务；自动新增分类任务由调度器触发并写入执行记录；密钥不落库、不写日志。

### 9.5 新增 ETF 自动分类定时任务

- 调度：每日 00:20 且当天 ETF 清单 00:05 刷新成功后；任务键 `etf_auto_classify:{date}`，无未分类标的时只读检查后直接成功，不调用模型；
  失败后按 30 分钟冷却重试。实现入口 `AutoClassifyNewEtfs.run`（`application/commands/etf_auto_classify.py`）。
- 目标范围：`etfs.status='active'` 且 `etf_category` 无关联记录的 ETF；按代码排序，每批 20 只、单次最多 40 只
  （超出部分留待后续轮次）。把这些代码放入 Agent 的 `selected_codes`，用户消息附带名称/类型/上市日/跟踪指数。
- 自动写入硬限制：只允许这些目标新代码的 `set_classification` 与 `set_exposures`，先分类后暴露；
  `set_board_industries`、非本批目标代码、已被分类的代码都会被跳过并记录 warning；行业暴露仍走
  `classification_admin.save_industry_exposures`，分类仍走 `save_category_association`，与网页校验完全一致。
- 写入后按原有机制递增 `etf_category_revision` 并记录 `etf_data_change` 待修复；任务本身不直接重建派生数据。
  无法确定的标的保留未分类，任务结果记录 `remaining`，下次定时任务继续分析。密钥不写入任务结果或日志。

## 10. 分类管理 API 一览

| 方法与路径 | 用途 |
|---|---|
| `GET /api/etfs/categories` | 分类清单读模型（汇总/元数据/规则配置/分页行，含行业暴露） |
| `GET /api/etfs/categories/exposures` | 行业暴露读模型（汇总/多行业筛选/分页） |
| `POST /api/etfs/categories/associations` | 新增/修改单只 ETF 分类、主行业、板块、暴露 |
| `DELETE /api/etfs/categories/associations/{code}` | 移除单只 ETF 分类关联与暴露 |
| `PUT /api/etfs/categories/exposures/{code}` | 整体替换行业主题 ETF 的暴露权重 |
| `POST /api/etfs/categories/options/{kind}` | 新增分类/行业/板块下拉选项 |
| `PUT /api/etfs/categories/options/{kind}/{value}` | 修改选项标签/说明/排序/分类下拉开关 |
| `DELETE /api/etfs/categories/options/{kind}/{value}` | 删除未被引用的选项 |
| `PUT /api/etfs/categories/boards/{board}/industries` | 替换板块关联行业（影响小宽基联动） |
| `GET /api/etfs/categories/agent/config` | 供应商默认值、提示词、协议、环境变量密钥状态 |
| `POST /api/etfs/categories/agent/chat` | 手动调用 Agent 返回分析/建议（不写库） |
| `POST /api/etfs/categories/agent/apply` | 手动应用 Agent 建议变更（同一后端校验入口） |
