import { Alert, Card, Col, Empty, Row, Select, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { EChartsOption } from 'echarts';
import ReactECharts from 'echarts-for-react';
import { useMemo, useState } from 'react';
import type { CoreFactor, DailyScreenRow, KlineBar, SharesPoint } from '../../api/types';
import { useKline, useShares } from '../../hooks/useEtfs';
import { useDailyDays, useDailyScreen } from '../../hooks/useDailyPick';
import { fmtSignedNum, fmtSignedPct } from '../common/format';
import { buildMacdOption, buildPriceOption, buildSharesOption, buildVolumeOption } from './factorChart';
import { buildExample } from './factorExample';
import { buildMockCase, mockZ } from './mockCases';
import { FACTORS, FACTOR_BY_KEY, type FactorKey, type FactorMeta } from './factorMeta';

function rawText(factor: CoreFactor | undefined): string {
  if (!factor || factor.value == null) return '—';
  if (factor.kind === 'pct') return fmtSignedPct(factor.value, 2);
  if (factor.kind === 'days') return `${Math.round(factor.value)} 天`;
  return fmtSignedNum(factor.value, 3);
}

function initialFactor(): FactorKey {
  const value = new URLSearchParams(window.location.search).get('factor') as FactorKey | null;
  return value && FACTORS.some((f) => f.key === value) ? value : 'dd60';
}

function weightText(weight: number): string {
  return `${weight > 0 ? '+' : '−'}${Math.abs(weight).toFixed(2)}`;
}

function mockHint(meta: FactorMeta, favorable: boolean): string {
  const hints: Record<string, [string, string]> = {
    dd60: ['贴近 60 日高点，回撤很浅', '深度回撤，离 60 日高点很远'],
    z20: ['20 日强势上行，风险调整后收益高', '20 日走弱，风险调整后收益为负'],
    r250: ['长期上行趋势', '长期下行趋势'],
    vol20: ['低波动，走势平滑', '高波动，日内大起大落'],
    flow_z_60: ['份额持续流出，拥挤度低', '份额快速流入，拥挤度高'],
    amount_z_60: ['近期缩量，成交额低于 60 日均', '近期放量，成交额远高于 60 日均'],
    hist_norm: ['MACD 红柱扩张，动能增强', 'MACD 绿柱加深，动能走弱'],
    zero_cross_age: ['长期未穿轴，趋势稳定', '频繁穿轴，趋势反复'],
  };
  return hints[meta.key]?.[favorable ? 0 : 1] ?? '';
}

function mockRawText(meta: FactorMeta, value: number | null): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (meta.key === 'dd60' || meta.key === 'r250' || meta.key === 'vol20') return fmtSignedPct(value, 2);
  if (meta.key === 'zero_cross_age') return `${Math.round(value)} 天`;
  return fmtSignedNum(value, 3);
}

interface CaseChartsProps {
  meta: FactorMeta;
  bars: KlineBar[];
  shares: SharesPoint[];
  interactive?: boolean;
  priceHeight: number;
  miniHeight: number;
  activeHeight?: number;
}

function MiniPanel({ title, active, height, option }: { title: string; active?: boolean; height: number; option: EChartsOption }) {
  return (
    <div style={{ border: '1px solid #f0f0f0', borderRadius: 6, padding: '4px 4px 0', background: active ? '#f0f7ff' : '#fafafa' }}>
      <Space size={4} style={{ paddingLeft: 2 }}>
        <Typography.Text strong={active} style={{ fontSize: 11 }}>
          {title}
        </Typography.Text>
        {active && <Tag color="blue" style={{ fontSize: 9, lineHeight: '16px', marginInlineEnd: 0 }}>本因子</Tag>}
      </Space>
      <ReactECharts option={option} style={{ height }} notMerge />
    </div>
  );
}

function CaseCharts({ meta, bars, shares, interactive = false, priceHeight, miniHeight, activeHeight = 190 }: CaseChartsProps) {
  const price = useMemo(() => buildPriceOption(meta, bars, interactive), [meta, bars, interactive]);
  const isMacd = meta.key === 'hist_norm' || meta.key === 'zero_cross_age';
  const isFlow = meta.key === 'flow_z_60';
  const isAmount = meta.key === 'amount_z_60';
  const volume = useMemo(() => buildVolumeOption(meta, bars), [meta, bars]);
  const share = useMemo(() => buildSharesOption(meta, shares), [meta, shares]);
  const macd = useMemo(() => buildMacdOption(meta, bars, !isMacd), [meta, bars, isMacd]);

  const volumePanel = <MiniPanel title={isAmount ? '成交额' : '成交量'} active={isAmount} height={miniHeight} option={volume} />;
  const sharePanel = <MiniPanel title="ETF 份额" active={isFlow} height={miniHeight} option={share} />;
  const macdPanel = <MiniPanel title="MACD" active={isMacd} height={miniHeight} option={macd} />;

  return (
    <Space direction="vertical" size={6} style={{ width: '100%' }}>
      <ReactECharts option={price} style={{ height: priceHeight }} notMerge />
      {isMacd ? (
        <>
          <Row gutter={[6, 6]}>
            <Col span={12}>{volumePanel}</Col>
            <Col span={12}>{sharePanel}</Col>
          </Row>
          <MiniPanel title="MACD（本因子核心）" active height={activeHeight} option={macd} />
        </>
      ) : isFlow ? (
        <>
          <Row gutter={[6, 6]}>
            <Col span={12}>{volumePanel}</Col>
            <Col span={12}>{macdPanel}</Col>
          </Row>
          <MiniPanel title="ETF 份额（本因子核心）" active height={activeHeight} option={share} />
        </>
      ) : isAmount ? (
        <>
          <Row gutter={[6, 6]}>
            <Col span={12}>{sharePanel}</Col>
            <Col span={12}>{macdPanel}</Col>
          </Row>
          <MiniPanel title="成交量 / 成交额（本因子核心）" active height={activeHeight} option={volume} />
        </>
      ) : (
        <Row gutter={[6, 6]}>
          <Col span={8}>{volumePanel}</Col>
          <Col span={8}>{sharePanel}</Col>
          <Col span={8}>{macdPanel}</Col>
        </Row>
      )}
    </Space>
  );
}

interface FactorRow {
  key: FactorKey;
  meta: FactorMeta;
  factor?: CoreFactor;
}

export default function FactorPanel() {
  const days = useDailyDays();
  const latest = useMemo(
    () => [...(days.data ?? [])].reverse().find((d) => (d.scored ?? 0) > 0),
    [days.data],
  );
  const screen = useDailyScreen(latest?.signal_date);
  const rows = useMemo(() => screen.data?.rows ?? [], [screen.data]);
  const scored = useMemo(() => rows.filter((r) => r.core_factors && r.core8_rank != null), [rows]);

  const candidates = useMemo(() => {
    const byCode = new Map(scored.map((r) => [r.code, r]));
    const held = (screen.data?.core_codes ?? [])
      .map((code) => byCode.get(code))
      .filter((r): r is DailyScreenRow => Boolean(r));
    const top = [...scored]
      .sort((a, b) => (a.core8_rank ?? 9999) - (b.core8_rank ?? 9999))
      .slice(0, 30);
    return [...held, ...top].filter((r, i, arr) => arr.findIndex((x) => x.code === r.code) === i);
  }, [scored, screen.data]);

  const [pickedCode, setPickedCode] = useState<string | undefined>(
    () => new URLSearchParams(window.location.search).get('etf') ?? undefined,
  );
  const [factorKey, setFactorKey] = useState<FactorKey>(initialFactor);
  const selectedCode = pickedCode ?? candidates[0]?.code ?? '';
  const row = scored.find((r) => r.code === selectedCode);
  const meta = FACTOR_BY_KEY[factorKey];
  const factor = row?.core_factors?.find((f) => f.key === factorKey);
  const penalty = row?.core_factors?.find((f) => f.key === 'high_vol_penalty');

  const kline = useKline(selectedCode, 'day', 320, false, latest?.signal_date);
  const shares = useShares(selectedCode, 80);
  const shareRows = useMemo(
    () => (shares.data?.rows ?? []).filter((p) => !latest?.signal_date || p.date <= latest.signal_date),
    [shares.data, latest],
  );
  const example = useMemo(
    () => buildExample(meta, kline.data?.bars ?? [], shareRows),
    [meta, kline.data, shareRows],
  );
  const positive = useMemo(() => buildMockCase(meta, true), [meta]);
  const negative = useMemo(() => buildMockCase(meta, false), [meta]);
  const positiveExample = useMemo(
    () => buildExample(meta, positive.bars, positive.shares),
    [meta, positive],
  );
  const negativeExample = useMemo(
    () => buildExample(meta, negative.bars, negative.shares),
    [meta, negative],
  );
  const positiveZ = mockZ(meta, true);
  const negativeZ = mockZ(meta, false);

  if (!latest) {
    return <Empty description="还没有可用的日度评分结果，先运行「重算全部」" />;
  }
  if (screen.isLoading) {
    return <Card size="small" loading />;
  }
  if (screen.isError) {
    return <Alert type="error" showIcon message="筛选快照加载失败" description={String(screen.error)} />;
  }
  if (!row) {
    return <Empty description="该日没有进入评分池的标的" />;
  }

  const tableRows: FactorRow[] = FACTORS.map((item) => ({
    key: item.key,
    meta: item,
    factor: row.core_factors?.find((f) => f.key === item.key),
  }));

  const columns: ColumnsType<FactorRow> = [
    {
      title: '因子',
      dataIndex: ['meta', 'label'],
      width: 150,
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong={r.key === factorKey}>{r.meta.label}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {r.meta.direction} · {r.meta.window}
          </Typography.Text>
        </Space>
      ),
    },
    {
      title: '权重',
      width: 66,
      align: 'right',
      render: (_, r) => (
        <Typography.Text type={r.meta.weight > 0 ? 'danger' : 'success'} style={{ fontSize: 12 }}>
          {weightText(r.meta.weight)}
        </Typography.Text>
      ),
    },
    { title: '原始值', width: 92, align: 'right', render: (_, r) => rawText(r.factor) },
    {
      title: '截面 z',
      width: 82,
      align: 'right',
      render: (_, r) => (r.factor?.z == null ? '—' : fmtSignedNum(r.factor.z, 3)),
    },
    {
      title: '贡献',
      width: 82,
      align: 'right',
      render: (_, r) => (
        <Typography.Text type={(r.factor?.contrib ?? 0) >= 0 ? 'danger' : 'success'}>
          {r.factor ? fmtSignedNum(r.factor.contrib, 4) : '—'}
        </Typography.Text>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Card size="small">
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Typography.Text strong>策略分公式</Typography.Text>
          <Typography.Paragraph style={{ margin: 0, fontFamily: 'monospace', fontSize: 12 }} copyable={false}>
            0.20×z(60日回撤) + 0.20×z(20日超跌) + 0.10×z(250日动量) − 0.15×z(20日波动)
            <br />
            − 0.15×z(5日份额拥挤) − 0.10×z(5日放量) + 0.10×z(MACD柱体强度) + 0.10×z(MACD穿轴天数)
          </Typography.Paragraph>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            原始值 → 当日全池排名 → 截面 z（−1~+1）→ 权重 × z = 贡献；另：vol20 ≥ 45% 且距 250 日最高价 ≤ 3% 时，总分再 −0.10（只减不加）。
          </Typography.Text>
          <Alert
            type="warning"
            showIcon
            message="分位是 rank_z ∈ [-1, +1]，不是 0~100 的百分位；缺失记 0，单因子有效样本 <20 只时全员记 0。"
            description="dd60、z20、zero_cross_age 的名称与实际方向相反：这套代码实际是“贴近高点 + 短期强势 + 趋势稳定”加分，不是深回撤/超跌的均值回复。分数只在当日截面内有意义，不能跨日直接比较。"
          />
          <Space wrap>
            <Tag color="gold">策略第 {row.core8_rank} 名</Tag>
            <Tag>策略分 {row.core8_score?.toFixed(4)}</Tag>
            <Tag>候选池 {screen.data?.scored} 只</Tag>
            <Tag>信号日 {screen.data?.signal_date}</Tag>
            {penalty && <Tag color="red">高位高波 {fmtSignedNum(penalty.contrib, 2)}</Tag>}
          </Space>
        </Space>
      </Card>

      <Card size="small">
        <Space wrap>
          <Typography.Text type="secondary">示例标的</Typography.Text>
          <Select
            style={{ width: 320 }}
            value={selectedCode}
            onChange={setPickedCode}
            options={candidates.map((r) => ({ value: r.code, label: `${r.code} · ${r.name ?? ''}` }))}
            showSearch
            optionFilterProp="label"
          />
          <Typography.Text type="secondary">选一个标的，逐项看它的原始值、截面分位和贡献</Typography.Text>
        </Space>
      </Card>

      <Row gutter={[12, 12]}>
        <Col xs={24} lg={10}>
          <div className="factor-sticky">
          <Card size="small" title="八因子拆解" extra={<Typography.Text type="secondary">点行切换</Typography.Text>}>
            <Table<FactorRow>
              size="small"
              rowKey="key"
              columns={columns}
              dataSource={tableRows}
              pagination={false}
              onRow={(r) => ({ onClick: () => setFactorKey(r.key) })}
              rowClassName={(r) => (r.key === factorKey ? 'factor-row-active' : '')}
            />
            <style>{`.factor-row-active td { background: #e6f4ff !important; }`}</style>
          </Card>
          </div>
        </Col>
        <Col xs={24} lg={14}>
          <Card
            size="small"
            title={`${meta.label} · 权重 ${weightText(meta.weight)}`}
            extra={
              <Space size={4}>
                <Tag color="blue">真实案例 · 可缩放</Tag>
                <Typography.Text type="secondary">
                  {row.code} · {row.name}
                </Typography.Text>
              </Space>
            }
            loading={kline.isLoading || shares.isLoading}
          >
            <Space direction="vertical" size={8} style={{ width: '100%' }}>
              <Typography.Text type="secondary">{meta.formula}</Typography.Text>
              <CaseCharts meta={meta} bars={kline.data?.bars ?? []} shares={shareRows} interactive priceHeight={340} miniHeight={140} />

              <Row gutter={[8, 8]}>
                <Col xs={24}>
                  <Card
                    size="small"
                    type="inner"
                    title={<Typography.Text type="danger">正面案例（mock）</Typography.Text>}
                    extra={<Tag color="red">贡献 {fmtSignedNum(meta.weight * positiveZ, 3)}</Tag>}
                  >
                    <CaseCharts meta={meta} bars={positive.bars} shares={positive.shares} priceHeight={200} miniHeight={110} activeHeight={170} />
                    <Space direction="vertical" size={1} style={{ marginTop: 4 }}>
                      <Typography.Text style={{ fontSize: 12 }}>原始值 {mockRawText(meta, positiveExample.raw)}</Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>{mockHint(meta, true)}</Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                        mock 截面 z {fmtSignedNum(positiveZ, 2)} × 权重 {weightText(meta.weight)} = {fmtSignedNum(meta.weight * positiveZ, 3)}
                      </Typography.Text>
                    </Space>
                  </Card>
                </Col>
                <Col xs={24}>
                  <Card
                    size="small"
                    type="inner"
                    title={<Typography.Text type="success">负面案例（mock）</Typography.Text>}
                    extra={<Tag color="green">贡献 {fmtSignedNum(meta.weight * negativeZ, 3)}</Tag>}
                  >
                    <CaseCharts meta={meta} bars={negative.bars} shares={negative.shares} priceHeight={200} miniHeight={110} activeHeight={170} />
                    <Space direction="vertical" size={1} style={{ marginTop: 4 }}>
                      <Typography.Text style={{ fontSize: 12 }}>原始值 {mockRawText(meta, negativeExample.raw)}</Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>{mockHint(meta, false)}</Typography.Text>
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                        mock 截面 z {fmtSignedNum(negativeZ, 2)} × 权重 {weightText(meta.weight)} = {fmtSignedNum(meta.weight * negativeZ, 3)}
                      </Typography.Text>
                    </Space>
                  </Card>
                </Col>
              </Row>
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                后两张为合成数据，仅用于演示该因子“什么形态算好/算坏”；卡片里的“贡献”= 权重 × mock 截面 z（±0.90 为演示值），是单因子得分，不是总分。真实分数以左侧表格和「本例计算」为准。
              </Typography.Text>

              <Typography.Paragraph style={{ margin: 0 }}>{meta.desc}</Typography.Paragraph>

              <Card size="small" type="inner" title="本例计算">
                {example.note ? (
                  <Typography.Text type="warning">{example.note}</Typography.Text>
                ) : (
                  <Space direction="vertical" size={2}>
                    {example.lines.map((line) => (
                      <Typography.Text key={line} style={{ fontSize: 12 }}>
                        · {line}
                      </Typography.Text>
                    ))}
                  </Space>
                )}
              </Card>

              <Card size="small" type="inner" title="为什么用这个因子">
                <Typography.Paragraph style={{ margin: 0 }}>{meta.why}</Typography.Paragraph>
              </Card>

              <Card size="small" type="inner" title="怎么读这个数">
                <Space direction="vertical" size={3}>
                  {meta.read.map((line) => (
                    <Typography.Text key={line} style={{ fontSize: 12 }}>
                      · {line}
                    </Typography.Text>
                  ))}
                </Space>
              </Card>

              <Card size="small" type="inner" title="什么时候会失效 / 注意">
                <Space direction="vertical" size={3}>
                  {meta.caveat.map((line) => (
                    <Typography.Text key={line} type="secondary" style={{ fontSize: 12 }}>
                      · {line}
                    </Typography.Text>
                  ))}
                </Space>
              </Card>

              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                和别的因子：{meta.relation}
              </Typography.Text>

              <Space wrap>
                <Tag>原始值 {rawText(factor)}</Tag>
                <Tag>截面 z {factor?.z == null ? '—' : fmtSignedNum(factor.z, 3)}</Tag>
                <Tag>贡献 {factor ? fmtSignedNum(factor.contrib, 4) : '—'}</Tag>
                {factor?.z != null && factor.weight != null && (
                  <Tag color="blue">
                    {weightText(factor.weight)} × {fmtSignedNum(factor.z, 3)} = {fmtSignedNum(factor.contrib, 4)}
                  </Tag>
                )}
                {factor?.z != null && factor.value != null && (
                  <Tag color="purple">
                    原始值在全池第 {Math.min(100, Math.max(0, (factor.z / 2 + 0.5) * 100)).toFixed(1)} 百分位
                  </Tag>
                )}
              </Space>
            </Space>
          </Card>
        </Col>
      </Row>
      <style>{`
        @media (min-width: 992px) {
          .factor-sticky {
            position: sticky;
            top: 12px;
            z-index: 2;
          }
        }
      `}</style>
    </Space>
  );
}
