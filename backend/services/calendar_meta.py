"""日历事件的可读解释：它属于哪一层、为什么重要、应该看什么。

只做展示语义，不参与策略/交易；事件标题来自外部源，分类用关键词匹配，
新增重要数据时在这里补一条即可。实际值/预期值/前值仍以数据源为准。
"""

from __future__ import annotations

from typing import Any

LIQUIDITY = "liquidity"
GROWTH = "growth"
INFLATION = "inflation"
EXTERNAL = "external"
POLICY = "policy"
SYSTEM = "system"
MACRO = "macro"


def _result(layer: str, why: str, watch: str) -> dict[str, str]:
    return {"layer": layer, "why": why, "watch": watch}


def explain_event(event: dict[str, Any]) -> dict[str, str]:
    title = str(event.get("title") or "")
    category = str(event.get("category") or "")

    if category == "system":
        return _result(
            SYSTEM,
            "Pentad 的定时刷新/换仓任务，不是宏观事件；它只说明系统什么时候写库或重算。",
            "是否按时完成、是否失败重试；不构成交易信号。",
        )

    if category == "policy":
        if "中央经济工作会议" in title:
            return _result(
                POLICY,
                "定调次年经济政策，是市场政策预期最主要的锚。",
                "增长目标、赤字率/特别国债、财政货币措辞、地产/消费/资本市场表述，以及会后部委落实。",
            )
        if "政治局" in title:
            return _result(
                POLICY,
                "定调下一阶段政策方向，通常是中央经济工作会议和两会的预热。",
                "稳增长/逆周期措辞、财政与货币定调、地产和资本市场表述；具体日期以官方通稿为准。",
            )
        if "两会" in title:
            return _result(
                POLICY,
                "确定年度增长目标和预算，是政策落地的窗口。",
                "GDP 目标、赤字率、专项债规模、产业政策；看会后执行而不是只看开幕。",
            )
        return _result(
            POLICY,
            "政策会议改变的是预期，不是当期盈利；市场常先交易预期、再交易落实。",
            "通稿措辞、后续部委文件、信用/流动性数据是否跟上。",
        )

    if any(word in title for word in ("M0", "M1", "M2", "货币供应", "社会融资", "新增人民币贷款")):
        return _result(
            LIQUIDITY,
            "最直接的“宽货币→宽信用”验证，决定 A 股 Risk-on 能否持续。",
            "M1-M2 剪刀差、社融结构（政府债 vs 企业中长期贷款）、居民/企业中长期贷款。",
        )
    if any(word in title for word in ("LPR", "贷款市场报价利率")):
        return _result(
            LIQUIDITY,
            "贷款定价基准；5 年期影响房贷和长久期资产估值，1 年期影响短端融资。",
            "1 年/5 年 LPR 是否跟随 MLF 调整；银行息差与房贷需求。",
        )
    if any(word in title for word in ("MLF", "中期借贷便利")):
        return _result(
            LIQUIDITY,
            "政策利率与流动性投放信号，但 MLF 可能被其他工具替代。",
            "MLF 利率、净投放；同时看 7 天逆回购、DR007 和资金面。",
        )
    if "CPI" in title:
        return _result(
            INFLATION,
            "通胀决定政策宽松空间和消费/服务业的定价能力。",
            "CPI 同比/环比、核心 CPI、食品与服务分项；弱通胀既利空盈利，也可能打开宽松空间。",
        )
    if "PPI" in title:
        return _result(
            INFLATION,
            "工业品价格决定上游利润、库存周期和 PPI-CPI 剪刀差。",
            "PPI 同比/环比、上游/下游价格、PPI-CPI 剪刀差；PPI 回升通常更利好周期。",
        )
    if "PMI" in title:
        return _result(
            GROWTH,
            "月度景气领先指标；RatingDog/财新是民间样本，和官方 PMI 有差异。",
            "50 荣枯线、新订单 vs 产成品库存、新出口订单、就业；单月不要外推。",
        )
    if "工业企业利润" in title:
        return _result(
            INFLATION,
            "企业盈利的滞后确认，主要验证 PPI 和利润率方向。",
            "同比、上游/下游利润分配、库存；不是领先信号。",
        )
    if any(word in title for word in ("工业增加值", "规模以上工业")):
        return _result(
            GROWTH,
            "生产端景气，反映工业需求和企业开工。",
            "同比/环比、高技术/装备制造分项；生产强但订单弱，可能只是补库存。",
        )
    if any(word in title for word in ("社会消费品零售", "社零")):
        return _result(
            GROWTH,
            "消费需求与居民信心的直接读数。",
            "同比/环比、可选消费/服务消费、汽车和餐饮分项。",
        )
    if any(word in title for word in ("固定资产投资", "房地产开发")):
        return _result(
            GROWTH,
            "投资需求，拆开看地产、基建、制造业三条线。",
            "地产投资/销售、基建、制造业投资；只有基建撑住，说明私人需求仍弱。",
        )
    if any(word in title for word in ("贸易", "进出口")):
        return _result(
            EXTERNAL,
            "外需与内需的相对强弱，也会影响人民币和全球周期品。",
            "出口/进口同比、对美/东盟分项；进口弱通常意味着内需偏弱。",
        )
    if "外汇储备" in title:
        return _result(
            EXTERNAL,
            "反映汇率估值和跨境资本流动，通常不是 A 股的核心驱动。",
            "美元/黄金估值效应、跨境资金；大幅下降才需要关注流动性。",
        )
    return _result(
        MACRO,
        "宏观数据/事件，重点是实际值相对预期的偏差，而不是标题本身。",
        "实际 vs 预期、前值修正、市场即时反应和随后 3-5 天的延续性。",
    )
