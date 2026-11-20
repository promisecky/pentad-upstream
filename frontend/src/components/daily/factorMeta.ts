/** 策略分 8 因子的展示元数据: 与 services/scoring/core/score.py 的 CORE_WEIGHTS 保持一致。 */
export type FactorKey =
  | 'dd60'
  | 'z20'
  | 'r250'
  | 'vol20'
  | 'flow_z_60'
  | 'amount_z_60'
  | 'hist_norm'
  | 'zero_cross_age';

export type FactorChart = 'price60' | 'price20' | 'price250' | 'returns' | 'shares' | 'amount' | 'macd';

export interface FactorMeta {
  key: FactorKey;
  label: string;
  weight: number;
  /** 正向=因子值越高越加分; 反向=越高越扣分。 */
  direction: '正向' | '反向';
  chart: FactorChart;
  formula: string;
  window: string;
  desc: string;
}

export const FACTORS: FactorMeta[] = [
  {
    key: 'dd60',
    label: '60日回撤',
    weight: 0.2,
    direction: '正向',
    chart: 'price60',
    formula: '收盘 / 近 60 日最高收盘 − 1',
    window: '近 60 根日 K',
    desc: '值域 [-100%, 0]。权重为正，所以越接近 60 日高点（回撤越浅）分越高，实际是顺势，不是“跌得越深越好”。',
  },
  {
    key: 'z20',
    label: '20日超跌',
    weight: 0.2,
    direction: '正向',
    chart: 'price20',
    formula: 'r20 / (vol20 / √252 × √20)',
    window: '近 61 根日 K',
    desc: '20 日收益除以 20 日波动，等价于“20 日涨幅相当于几个 20 日波动”。权重为正，越强越加分。',
  },
  {
    key: 'r250',
    label: '250日动量',
    weight: 0.1,
    direction: '正向',
    chart: 'price250',
    formula: '收盘 / 251 根前收盘 − 1',
    window: '近 251 根日 K',
    desc: '长期动量。不足 251 根时该因子缺失，rank_z 记 0（中性），不扣分。',
  },
  {
    key: 'vol20',
    label: '20日年化波动',
    weight: -0.15,
    direction: '反向',
    chart: 'returns',
    formula: '近 20 个日收益标准差 × √252',
    window: '近 20 个日收益',
    desc: '权重为负，波动越低越加分。45% 以上还会叠加“高位高波”扣分（另算）。',
  },
  {
    key: 'flow_z_60',
    label: '5日份额拥挤',
    weight: -0.15,
    direction: '反向',
    chart: 'shares',
    formula: '(flow_5d − 近 60 点 5 日增速均值) / 标准差',
    window: '近 60 个份额点',
    desc: '先和自己历史比，再做截面排名。权重为负：净流入越拥挤越扣分，净流出反而加分。未识别的份额折算可能污染这个因子。',
  },
  {
    key: 'amount_z_60',
    label: '5日放量',
    weight: -0.1,
    direction: '反向',
    chart: 'amount',
    formula: '(近 5 日均额 − 近 60 日均额) / 近 60 日标准差',
    window: '近 60 根日 K',
    desc: '成交额用 volume × close 近似。权重为负，近期放量越明显越扣分。',
  },
  {
    key: 'hist_norm',
    label: 'MACD柱体强度',
    weight: 0.1,
    direction: '正向',
    chart: 'macd',
    formula: 'MACD柱体 / 收盘价 / (vol20/√252)',
    window: '60 根 MACD 观察窗',
    desc: '柱体先除以价格，再除以日波动。权重为正，红柱相对强度越高越加分。',
  },
  {
    key: 'zero_cross_age',
    label: 'MACD穿轴天数',
    weight: 0.1,
    direction: '正向',
    chart: 'macd',
    formula: '最近一次 DIF/DEA 变号距今天数（0~60）',
    window: '60 根 MACD 观察窗',
    desc: '权重为正，距上次穿轴越久/没穿过越加分，衡量趋势稳定；刚穿轴反而是低分。',
  },
];

export const FACTOR_BY_KEY = Object.fromEntries(FACTORS.map((f) => [f.key, f])) as Record<FactorKey, FactorMeta>;
