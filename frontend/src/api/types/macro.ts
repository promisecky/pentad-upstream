import type { StrategyOverviewMacro } from './daily';

/** 宏观总览：沪深300 K线 + MA250 + breadth60，不包含持仓/交易。 */
export interface MacroHistoryPoint {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  ma250: number | null;
  breadth60: number | null;
  threshold: number;
  risk: boolean;
}

export interface MacroBreadthEtf {
  code: string;
  name: string | null;
  /** themes.theme_of 的细分主题。 */
  theme: string;
  /** 热力图使用的粗主题分组。 */
  group: string;
  close: number;
  ma60: number;
  deviation: number;
  above: boolean;
  ret1: number | null;
  ret5: number | null;
  ret20: number | null;
  /** 近 5 日成交额代理(亿元)。 */
  amount_yi: number | null;
  /** 最新份额 × 收盘价(亿元)。 */
  aum_yi: number | null;
}

export interface MacroBreadthTheme {
  theme: string;
  valid: number;
  above: number;
  ratio: number | null;
  median_deviation: number | null;
  median_ret5: number | null;
}

export interface MacroBreadthSnapshot {
  date: string;
  value: number | null;
  computed_value: number | null;
  threshold: number;
  valid: number;
  above: number;
  below: number;
  ret5_up_ratio: number | null;
  ret20_up_ratio: number | null;
  median_ret5: number | null;
  median_ret20: number | null;
  etfs: MacroBreadthEtf[];
  themes: MacroBreadthTheme[];
}

export interface MacroOverview {
  as_of: string;
  macro: StrategyOverviewMacro;
  history: MacroHistoryPoint[];
  breadth: MacroBreadthSnapshot;
}
