import { useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Empty,
  Grid,
  Row,
  Segmented,
  Space,
  Statistic,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import dayjs from 'dayjs';
import type { ECharts } from 'echarts';
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import ThemedECharts from '@/shared/charts/ThemedECharts';
import { fmtSignedPct, returnColor } from '@/shared/format';
import RecordDayModal from './RecordDayModal';
import RecordsDangerPanel from './RecordsDangerPanel';
import RecordsRangePanel from './RecordsRangePanel';
import RecordsSegmentsCard from './RecordsSegmentsCard';
import {
  RECORDS_REGIMES,
  RECORDS_REGIME_ORDER,
  buildRecordsChartOption,
  recordsChartHeight,
  recordsPlotBand,
} from './recordsChartOption';
import { clearRecordsCache } from './recordsCache';
import { DANGER_MERGE_GAP_DAYS, findDangerEpisodes } from './recordsDanger';
import { computeRangeStats, type RangeSelection } from './recordsRange';
import { useRecordsOverview } from './useRecords';

type Range = '1y' | '3y' | 'all' | 'custom' | `saved:${string}`;

interface SavedRange {
  id: string;
  label: string;
  start: string;
}

const RANGE_OPTIONS = [
  { label: '近1年', value: '1y' },
  { label: '近3年', value: '3y' },
  { label: '全部', value: 'all' },
];

const SAVED_RANGES_KEY = 'pentad.records.savedRanges.v1';
const STATE_LABEL: Record<string, string> = { attack: '进攻', defense: '防御', cash: '空仓' };

function startForRange(range: Range, customStart: string | null, savedRanges: SavedRange[]): string | undefined {
  if (range === 'all') return undefined;
  if (range === 'custom') return customStart ?? undefined;
  if (range.startsWith('saved:')) {
    return savedRanges.find((item) => `saved:${item.id}` === range)?.start;
  }
  return dayjs().subtract(range === '1y' ? 1 : 3, 'year').format('YYYY-MM-DD');
}

function savedRangeLabel(start: string, existing: SavedRange[]): string {
  const date = dayjs(start);
  const short = date.month() === 0 && date.date() === 1 ? `${date.year()}起` : date.format('YYYY-MM');
  return existing.some((item) => item.label === short) ? date.format('YYYY-MM-DD') : short;
}

function loadSavedRanges(): SavedRange[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(SAVED_RANGES_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const seen = new Set<string>();
    return parsed
      .flatMap((item): SavedRange[] => {
        if (!item || typeof item !== 'object') return [];
        const value = item as Partial<SavedRange>;
        if (typeof value.start !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value.start)) return [];
        if (seen.has(value.start)) return [];
        seen.add(value.start);
        const label =
          typeof value.label === 'string' && value.label.trim() ? value.label.trim() : value.start;
        return [{ id: value.start, label, start: value.start }];
      })
      .sort((a, b) => a.start.localeCompare(b.start));
  } catch {
    return [];
  }
}

function fmtRatio(value: number | null): string {
  return value == null || !Number.isFinite(value) ? '—' : value.toFixed(2);
}

/** 把某个交易日的 x 轴坐标换算成图表容器内的像素横坐标。 */
function datePixel(chart: ECharts, date: string): number | null {
  const pixel = chart.convertToPixel({ xAxisIndex: 1 }, date);
  const value = Array.isArray(pixel) ? pixel[0] : pixel;
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** 记录：全天候历史走势 + 换仓区间 + 日度明细。 */
export default function RecordsPage() {
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const chartResizeObserver = useRef<ResizeObserver | null>(null);
  const chartRef = useRef<ECharts | null>(null);
  const chartElementRef = useRef<HTMLDivElement | null>(null);
  const rangeBandRef = useRef<HTMLDivElement | null>(null);
  const rangeGuideRef = useRef<HTMLDivElement | null>(null);
  const rangeDateTagRef = useRef<HTMLDivElement | null>(null);
  const rangeModeRef = useRef(false);
  const rangeSelectionRef = useRef<RangeSelection | null>(null);
  const rangeDragRef = useRef<{ anchorIndex: number; currentIndex: number } | null>(null);
  const [chartWidth, setChartWidth] = useState<number | null>(null);
  const chartContainerRef = useCallback((node: HTMLDivElement | null) => {
    chartElementRef.current = node;
    chartResizeObserver.current?.disconnect();
    chartResizeObserver.current = null;
    if (!node) return;
    setChartWidth(Math.round(node.clientWidth));
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width) setChartWidth(Math.round(width));
    });
    observer.observe(node);
    chartResizeObserver.current = observer;
  }, []);
  useEffect(() => () => chartResizeObserver.current?.disconnect(), []);
  const queryClient = useQueryClient();
  const [range, setRange] = useState<Range>('3y');
  const [customStart, setCustomStart] = useState<string | null>(null);
  const [savedRanges, setSavedRanges] = useState<SavedRange[]>(loadSavedRanges);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [rangeMode, setRangeMode] = useState(false);
  const [rangeSelection, setRangeSelection] = useState<RangeSelection | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(SAVED_RANGES_KEY, JSON.stringify(savedRanges));
    } catch {
      // 隐私模式下 localStorage 可能不可用，快捷区间仍可在本次会话中使用。
    }
  }, [savedRanges]);

  useEffect(() => {
    const container = document.querySelector<HTMLElement>('.records-toolbar .ant-segmented');
    const selected = container?.querySelector<HTMLElement>('.ant-segmented-item-selected');
    if (!container || !selected) return;
    const bounds = container.getBoundingClientRect();
    const item = selected.getBoundingClientRect();
    if (item.left < bounds.left) container.scrollLeft -= bounds.left - item.left + 8;
    else if (item.right > bounds.right) container.scrollLeft += item.right - bounds.right + 8;
  }, [range, savedRanges.length]);

  const activeSavedRange =
    range.startsWith('saved:')
      ? savedRanges.find((item) => `saved:${item.id}` === range)
      : undefined;
  const customIsSaved = customStart
    ? savedRanges.some((item) => item.start === customStart)
    : false;
  const start = startForRange(range, customStart, savedRanges);
  const rangeOptions = [
    ...RANGE_OPTIONS,
    ...savedRanges.map((item) => ({
      value: `saved:${item.id}`,
      label: (
        <span className="records-saved-range" title={`${item.start} 起，截止最新交易日`}>
          {item.label}
        </span>
      ),
    })),
  ];

  const saveCurrentRange = () => {
    if (!customStart) return;
    const existing = savedRanges.find((item) => item.start === customStart);
    if (existing) {
      setRange(`saved:${existing.id}`);
      return;
    }
    const saved: SavedRange = {
      id: customStart,
      label: savedRangeLabel(customStart, savedRanges),
      start: customStart,
    };
    setSavedRanges((previous) =>
      [...previous, saved].sort((a, b) => a.start.localeCompare(b.start)),
    );
    setRange(`saved:${saved.id}`);
  };

  const deleteActiveRange = () => {
    if (!activeSavedRange) return;
    const fallbackStart = activeSavedRange.start;
    setSavedRanges((previous) => previous.filter((item) => item.id !== activeSavedRange.id));
    setCustomStart(fallbackStart);
    setRange('custom');
  };

  const overview = useRecordsOverview(start);
  const data = overview.data;
  const rows = useMemo(() => data?.rows ?? [], [data]);
  const dangerEpisodes = useMemo(() => findDangerEpisodes(rows), [rows]);
  const baseChartHeight = screens.md ? 680 : 540;
  const chartHeight = useMemo(
    () =>
      rows.length
        ? recordsChartHeight(isMobile, rows.length, dangerEpisodes, chartWidth ?? undefined)
        : baseChartHeight,
    [isMobile, rows.length, dangerEpisodes, chartWidth, baseChartHeight],
  );
  const rowsRef = useRef(rows);
  useEffect(() => {
    rowsRef.current = rows;
  }, [rows]);
  const plotBand = useMemo(() => recordsPlotBand(chartHeight, isMobile), [chartHeight, isMobile]);
  const rangeStats = useMemo(() => computeRangeStats(rows, rangeSelection), [rows, rangeSelection]);

  const hideRangeBand = useCallback(() => {
    if (rangeBandRef.current) rangeBandRef.current.style.display = 'none';
  }, []);

  const hideRangeCursor = useCallback(() => {
    if (rangeGuideRef.current) rangeGuideRef.current.style.display = 'none';
    if (rangeDateTagRef.current) rangeDateTagRef.current.style.display = 'none';
  }, []);

  /** 鼠标悬停显示对应当前交易日；拖动时同时显示规范后的起止日期。 */
  const syncRangeCursor = useCallback(
    (index: number, anchorIndex: number | null = null) => {
      const chart = chartRef.current;
      const guide = rangeGuideRef.current;
      const tag = rangeDateTagRef.current;
      const currentRows = rowsRef.current;
      const date = currentRows[index]?.date;
      if (!chart || !guide || !tag || !date) {
        hideRangeCursor();
        return;
      }
      const x = datePixel(chart, date);
      if (x == null) {
        hideRangeCursor();
        return;
      }
      const width = chart.getWidth() || chartElementRef.current?.clientWidth || 0;
      guide.style.display = 'block';
      guide.style.left = `${Math.max(0, Math.min(width, x))}px`;

      const startIndex = anchorIndex == null ? index : Math.min(anchorIndex, index);
      const endIndex = anchorIndex == null ? index : Math.max(anchorIndex, index);
      const startDate = currentRows[startIndex]?.date ?? date;
      const endDate = currentRows[endIndex]?.date ?? date;
      tag.textContent = startDate === endDate ? startDate : `${startDate} → ${endDate}`;
      tag.style.display = 'block';
      const tagWidth = tag.offsetWidth || 120;
      const half = tagWidth / 2;
      const tagLeft = width > tagWidth ? Math.max(half, Math.min(width - half, x)) : width / 2;
      tag.style.left = `${tagLeft}px`;
    },
    [hideRangeCursor],
  );

  const syncBandPixels = useCallback((startIndex: number, endIndex: number) => {
    const chart = chartRef.current;
    const band = rangeBandRef.current;
    const currentRows = rowsRef.current;
    if (!chart || !band || !currentRows.length) {
      if (band) band.style.display = 'none';
      return;
    }
    const start = Math.max(0, Math.min(startIndex, endIndex));
    const end = Math.min(currentRows.length - 1, Math.max(startIndex, endIndex));
    const x1 = datePixel(chart, currentRows[start].date);
    if (x1 == null) {
      band.style.display = 'none';
      return;
    }
    let x2: number | null = null;
    if (end < currentRows.length - 1) x2 = datePixel(chart, currentRows[end + 1].date);
    if (x2 == null) {
      const xEnd = datePixel(chart, currentRows[end].date);
      if (xEnd == null) {
        band.style.display = 'none';
        return;
      }
      const previous = end > 0 ? datePixel(chart, currentRows[end - 1].date) : null;
      const step = previous != null ? Math.abs(xEnd - previous) : 2;
      x2 = xEnd + Math.max(step, 2);
    }
    const width = chart.getWidth() || chartElementRef.current?.clientWidth || 0;
    const left = Math.max(0, Math.min(width, Math.min(x1, x2)));
    const right = Math.max(0, Math.min(width, Math.max(x1, x2)));
    if (right - left < 0.5) {
      band.style.display = 'none';
      return;
    }
    band.style.display = 'block';
    band.style.left = `${left}px`;
    band.style.width = `${right - left}px`;
  }, []);

  const syncSelectionBand = useCallback(() => {
    if (!rangeModeRef.current) {
      hideRangeBand();
      return;
    }
    const selection = rangeSelectionRef.current;
    if (!selection) {
      hideRangeBand();
      return;
    }
    const currentRows = rowsRef.current;
    const startIndex = currentRows.findIndex((row) => row.date === selection.startDate);
    const endIndex = currentRows.findIndex((row) => row.date === selection.endDate);
    if (startIndex < 0 || endIndex < 0) {
      hideRangeBand();
      return;
    }
    syncBandPixels(startIndex, endIndex);
  }, [hideRangeBand, syncBandPixels]);

  useEffect(() => {
    if (!rangeMode || !rangeSelection) {
      hideRangeBand();
      return;
    }
    const hasStart = rows.some((row) => row.date === rangeSelection.startDate);
    const hasEnd = rows.some((row) => row.date === rangeSelection.endDate);
    if (!hasStart || !hasEnd) {
      hideRangeBand();
      return;
    }
    const frame = window.requestAnimationFrame(() => syncSelectionBand());
    return () => window.cancelAnimationFrame(frame);
  }, [
    rangeMode,
    rangeSelection,
    rows,
    chartHeight,
    chartWidth,
    isMobile,
    hideRangeBand,
    syncSelectionBand,
  ]);

  const option = useMemo(
    () =>
      data
        ? buildRecordsChartOption(data, isMobile, dangerEpisodes, chartHeight, chartWidth ?? undefined)
        : null,
    [data, isMobile, dangerEpisodes, chartHeight, chartWidth],
  );

  const first = rows[0];
  const last = rows[rows.length - 1];
  const cumulative = first && last && first.nav ? last.nav / first.nav - 1 : null;
  const hs300Cumulative = last?.hs300_nav == null ? null : last.hs300_nav - 1;
  const excess = cumulative == null || hs300Cumulative == null ? null : cumulative - hs300Cumulative;
  const maxDrawdown = rows.length
    ? Math.min(...rows.map((row) => row.drawdown ?? 0))
    : null;
  const dailyReturns = rows
    .slice(1)
    .map((row) => row.day_return)
    .filter((value): value is number => value != null && Number.isFinite(value));
  const meanDaily = dailyReturns.length
    ? dailyReturns.reduce((sum, value) => sum + value, 0) / dailyReturns.length
    : null;
  const dailyStd =
    meanDaily == null || dailyReturns.length < 2
      ? null
      : Math.sqrt(
          dailyReturns.reduce((sum, value) => sum + (value - meanDaily) ** 2, 0) /
            (dailyReturns.length - 1),
        );
  const sharpe = meanDaily == null || !dailyStd ? null : (meanDaily / dailyStd) * Math.sqrt(252);
  const periods = Math.max(rows.length - 1, 1);
  const annualized = cumulative != null && 1 + cumulative > 0 && rows.length > 1
    ? Math.pow(1 + cumulative, 252 / periods) - 1
    : null;
  const calmar =
    annualized != null && maxDrawdown != null && maxDrawdown < 0
      ? annualized / Math.abs(maxDrawdown)
      : null;
  const selectedRow = selectedDate ? rows.find((row) => row.date === selectedDate) : undefined;

  const toggleRangeMode = () => {
    const next = !rangeMode;
    rangeModeRef.current = next;
    setRangeMode(next);
    if (next) {
      chartRef.current?.dispatchAction({ type: 'hideTip' });
      return;
    }
    rangeDragRef.current = null;
    rangeSelectionRef.current = null;
    setRangeSelection(null);
    hideRangeBand();
    hideRangeCursor();
  };

  const clearRangeSelection = () => {
    rangeDragRef.current = null;
    rangeSelectionRef.current = null;
    setRangeSelection(null);
    hideRangeBand();
    hideRangeCursor();
  };

  const indexFromClientX = (clientX: number): number | null => {
    const chart = chartRef.current;
    const container = chartElementRef.current;
    const currentRows = rowsRef.current;
    if (!chart || !container || !currentRows.length) return null;
    const bounds = container.getBoundingClientRect();
    const converted: unknown = chart.convertFromPixel({ xAxisIndex: 1 }, clientX - bounds.left);
    const raw = Array.isArray(converted) ? converted[0] : converted;
    if (typeof raw === 'string') {
      const index = currentRows.findIndex((row) => row.date === raw);
      return index >= 0 ? index : null;
    }
    if (typeof raw === 'number' && Number.isFinite(raw)) {
      return Math.max(0, Math.min(currentRows.length - 1, Math.round(raw)));
    }
    return null;
  };

  const handleRangePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!rangeModeRef.current || event.button !== 0) return;
    const index = indexFromClientX(event.clientX);
    if (index == null) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    chartRef.current?.dispatchAction({ type: 'hideTip' });
    rangeDragRef.current = { anchorIndex: index, currentIndex: index };
    syncBandPixels(index, index);
    syncRangeCursor(index, index);
  };

  const handleRangePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!rangeModeRef.current) return;
    const index = indexFromClientX(event.clientX);
    if (index == null) {
      hideRangeCursor();
      return;
    }
    const drag = rangeDragRef.current;
    if (!drag) {
      syncRangeCursor(index);
      return;
    }
    drag.currentIndex = index;
    syncBandPixels(drag.anchorIndex, index);
    syncRangeCursor(index, drag.anchorIndex);
  };

  const handleRangePointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = rangeDragRef.current;
    if (!drag) return;
    rangeDragRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    const index = indexFromClientX(event.clientX) ?? drag.currentIndex;
    const startIndex = Math.min(drag.anchorIndex, index);
    const endIndex = Math.max(drag.anchorIndex, index);
    const currentRows = rowsRef.current;
    const startDate = currentRows[startIndex]?.date;
    const endDate = currentRows[endIndex]?.date;
    if (!startDate || !endDate) {
      syncSelectionBand();
      return;
    }
    const selection = { startDate, endDate };
    rangeSelectionRef.current = selection;
    setRangeSelection(selection);
    syncBandPixels(startIndex, endIndex);
    syncRangeCursor(index, drag.anchorIndex);
  };

  const handleRangePointerCancel = () => {
    rangeDragRef.current = null;
    hideRangeCursor();
    syncSelectionBand();
  };

  const handleRangePointerLeave = () => {
    if (rangeDragRef.current) return;
    hideRangeCursor();
  };

  /** 折线本身很难点中；用 zrender 把任意网格内的点击换算成日期。 */
  const onChartReady = (chart: ECharts) => {
    chartRef.current = chart;
    chart.on('datazoom', () => {
      hideRangeCursor();
      syncSelectionBand();
    });
    chart.getZr().on('click', (event) => {
      if (rangeModeRef.current) return;
      const point = [event.offsetX, event.offsetY];
      for (const gridIndex of [0, 1, 2]) {
        if (!chart.containPixel({ gridIndex }, point)) continue;
        const converted = chart.convertFromPixel({ gridIndex }, point)?.[0];
        const index = typeof converted === 'number' ? Math.round(converted) : null;
        const date =
          typeof converted === 'string'
            ? converted
            : index == null
              ? undefined
              : rowsRef.current[index]?.date;
        if (date) setSelectedDate(date);
        break;
      }
    });
    syncSelectionBand();
  };

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Card size="small">
        <Typography.Title level={4} style={{ margin: 0 }}>
          全天候记录
        </Typography.Title>
        <Typography.Text type="secondary">
          按日观察净值与回撤；悬停查看 ETF 贡献，点击查看完整归因与成交。
        </Typography.Text>
      </Card>

      <Card
        size="small"
        title="全天候走势"
        extra={
          <div className="records-toolbar">
            <Segmented
              size="small"
              value={range}
              options={rangeOptions}
              onChange={(value) => {
                setRange(String(value) as Range);
                setCustomStart(null);
                clearRangeSelection();
              }}
            />
            <div className="records-toolbar__start">
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                启动
              </Typography.Text>
              <DatePicker
                size="small"
                allowClear
                value={customStart ? dayjs(customStart) : start ? dayjs(start) : null}
                placeholder="选择启动日期"
                format="YYYY-MM-DD"
                disabledDate={(current) => Boolean(current && current > dayjs().endOf('day'))}
                onChange={(value) => {
                  if (value) {
                    const formatted = value.format('YYYY-MM-DD');
                    const existing = savedRanges.find((item) => item.start === formatted);
                    setCustomStart(formatted);
                    setRange(existing ? `saved:${existing.id}` : 'custom');
                  } else {
                    setCustomStart(null);
                    setRange('3y');
                  }
                  clearRangeSelection();
                }}
              />
              {range === 'custom' && customStart && !customIsSaved ? (
                <Typography.Link
                  style={{ fontSize: 11, whiteSpace: 'nowrap' }}
                  title="保存当前起始日为本地快捷区间（仅当前浏览器），截止始终为最新交易日"
                  onClick={saveCurrentRange}
                >
                  保存
                </Typography.Link>
              ) : null}
              {activeSavedRange ? (
                <Typography.Link
                  style={{ fontSize: 11, whiteSpace: 'nowrap' }}
                  title={`删除快捷区间 ${activeSavedRange.label}`}
                  onClick={deleteActiveRange}
                >
                  删除
                </Typography.Link>
              ) : null}
              <Typography.Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                截止 {data?.end ?? '最新'}
              </Typography.Text>
              {overview.isFetching && data ? (
                <Typography.Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                  更新中…
                </Typography.Text>
              ) : null}
              <Typography.Link
                className="records-toolbar__refresh"
                style={{ fontSize: 11, whiteSpace: 'nowrap' }}
                title="清除本地记录缓存并重新拉取当前区间，全量重建后可手动刷新"
                onClick={() => {
                  void clearRecordsCache().then(() =>
                    queryClient.invalidateQueries({ queryKey: ['records', 'overview'] }),
                  );
                }}
              >
                刷新历史
              </Typography.Link>
            </div>
          </div>
        }
      >
        {overview.error ? (
          <Alert type="error" showIcon message="记录走势加载失败" description={String(overview.error)} />
        ) : overview.isLoading ? (
          <Card size="small" loading />
        ) : !data || rows.length < 2 ? (
          <Empty description="该区间暂无全天候记录" />
        ) : (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Row gutter={[16, 12]}>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title="区间累计"
                  value={fmtSignedPct(cumulative)}
                  valueStyle={{ color: returnColor(cumulative) }}
                />
              </Col>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title="最大回撤"
                  value={fmtSignedPct(maxDrawdown)}
                  valueStyle={{ color: returnColor(maxDrawdown) }}
                />
              </Col>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title={
                    <Tooltip title="按日收益年化：日收益均值 ÷ 日收益标准差 × √252，无风险利率按 0。">
                      <span>夏普比率</span>
                    </Tooltip>
                  }
                  value={fmtRatio(sharpe)}
                />
              </Col>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title={
                    <Tooltip title="区间年化收益 ÷ 最大回撤绝对值；最大回撤为 0 时不展示。">
                      <span>卡玛比率</span>
                    </Tooltip>
                  }
                  value={fmtRatio(calmar)}
                />
              </Col>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title="相对沪深300"
                  value={fmtSignedPct(excess)}
                  valueStyle={{ color: returnColor(excess) }}
                />
              </Col>
              <Col xs={12} sm={8} lg={4}>
                <Statistic
                  title="当前状态"
                  value={STATE_LABEL[last.state] ?? last.state}
                  valueStyle={{
                    color:
                      last.state === 'defense'
                        ? 'var(--pentad-amber)'
                        : last.state === 'attack'
                          ? 'var(--pentad-up)'
                          : undefined,
                  }}
                  suffix={
                    <Typography.Text type="secondary">
                      {last.regime === 'bear' ? '熊市' : last.regime === 'bull' ? '牛市' : '—'}
                    </Typography.Text>
                  }
                />
              </Col>
            </Row>
            <Space wrap size={8} style={{ fontSize: 12 }}>
              <Typography.Text type="secondary">
                {data.start} → {data.end} · {data.count} 个交易日
              </Typography.Text>
              <Button
                size="small"
                type={rangeMode ? 'primary' : 'default'}
                onClick={toggleRangeMode}
                title="进入后可在图表上按住鼠标拖动，选择起止日期统计区间表现"
              >
                {rangeMode ? '退出区间统计' : '区间统计'}
              </Button>
              {RECORDS_REGIME_ORDER.map((key) => (
                <Tag key={key} color={RECORDS_REGIMES[key].color} style={{ marginInlineEnd: 0 }}>
                  {RECORDS_REGIMES[key].label}
                </Tag>
              ))}
              <Typography.Text type="secondary">背景 = 执行口径（熊市 / 恐慌出清 / 其余宏观象限）；竖线 = 状态切换</Typography.Text>
            </Space>
            <RecordsRangePanel active={rangeMode} stats={rangeStats} onClear={clearRangeSelection} />
            {option ? (
              <div ref={chartContainerRef} className="records-chart-wrap">
                <ThemedECharts
                  option={option}
                  style={{ height: chartHeight }}
                  notMerge
                  onChartReady={onChartReady}
                />
                <div
                  className="records-range-layer"
                  style={{ top: plotBand.top, height: plotBand.height }}
                >
                  <div ref={rangeBandRef} className="records-range-band" />
                  {rangeMode ? (
                    <>
                      <div ref={rangeGuideRef} className="records-range-guide" />
                      <div ref={rangeDateTagRef} className="records-range-date-tag" />
                      <div
                        className="records-range-capture"
                        onPointerDown={handleRangePointerDown}
                        onPointerMove={handleRangePointerMove}
                        onPointerUp={handleRangePointerUp}
                        onPointerCancel={handleRangePointerCancel}
                        onPointerLeave={handleRangePointerLeave}
                      />
                    </>
                  ) : null}
                </div>
              </div>
            ) : (
              <Empty description="该区间暂无足够的净值数据" />
            )}
            <RecordsDangerPanel episodes={dangerEpisodes} />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              上格：沪深300 / MA250 偏离、breadth60 与 10日均上涨ETF占比（蓝虚线 35% 为恐慌出清线）；中格：全天候与沪深300累计净值（红框 = 熊市区间，相邻间隔 ≤{DANGER_MERGE_GAP_DAYS} 个交易日的熊市合并为一段）；下格：回撤。
              超过 10 个交易日的区间必标时长与沪深300最大回撤，较短区间尽量标注；
              悬停红色区间可看本段熊市时长、实际熊市天数与沪深300最大回撤，全部区间见上方明细。
              悬停查看当日 ETF 贡献，点击任意日期查看完整持仓、归因与成交。
            </Typography.Text>
          </Space>
        )}
      </Card>

      {data && rows.length > 0 && (
        <RecordsSegmentsCard rows={rows} onDayClick={setSelectedDate} />
      )}

      <RecordDayModal
        date={selectedDate}
        overviewRow={selectedRow}
        onClose={() => setSelectedDate(null)}
      />
    </Space>
  );
}
