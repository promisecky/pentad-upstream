import { Card, Space, Table, Tag, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { StrategyEntityHolding, StrategyEntityToday, StrategyIdKey, StrategyOverview } from '../../api/types';
import { fmtSignedPct, returnColor } from '../common/format';
import ExpandedKline from './ExpandedKline';
import { codeColumn, nameColumn } from './linkColumns';

interface MatrixRow {
  key: string;
  code: string;
  name: string | null;
  kind: 'equity' | 'treasury';
  core?: StrategyEntityToday['holdings'][number];
  defense?: StrategyEntityToday['holdings'][number];
  representative: StrategyEntityToday['holdings'][number];
  representativeStrategy: StrategyIdKey;
  entryDates: Array<{ strategy: StrategyIdKey; date: string | null }>;
}

const STRATEGY_LABEL: Record<StrategyIdKey, string> = {
  core: '原始',
  gated: '年线',
  defense: '防御',
};

function toMap(strategy: StrategyEntityToday): Map<string, StrategyEntityToday['holdings'][number]> {
  return new Map(strategy.holdings.map((h) => [h.code, h]));
}

function pickEntry(row: MatrixRow): string | null {
  const dates = row.entryDates.map((item) => item.date).filter((d): d is string => Boolean(d));
  return dates.length ? dates.sort()[0] : null;
}

function weightCell(holding: StrategyEntityHolding | undefined) {
  if (!holding) return <Typography.Text type="secondary">—</Typography.Text>;
  return <Typography.Text strong>{(holding.weight * 100).toFixed(1)}%</Typography.Text>;
}

/** 两策略持仓对照：同一行展示原始与防御权重，差异一眼可见。 */
export default function HoldingsMatrix({ overview }: { overview: StrategyOverview }) {
  const core = toMap(overview.strategies.core);
  const defense = toMap(overview.strategies.defense);
  const codes = new Set([...core.keys(), ...defense.keys()]);
  const rows: MatrixRow[] = Array.from(codes).map((code) => {
    const coreHolding = core.get(code);
    const defenseHolding = defense.get(code);
    const representative = coreHolding ?? defenseHolding!;
    const representativeStrategy: StrategyIdKey = coreHolding ? 'core' : 'defense';
    const entryDates: MatrixRow['entryDates'] = [
      { strategy: 'core' as const, date: coreHolding?.entry_date ?? null },
      { strategy: 'defense' as const, date: defenseHolding?.entry_date ?? null },
    ].filter((item) => item.date);
    return {
      key: code,
      code,
      name: representative.name,
      kind: code === '511010' ? 'treasury' : 'equity',
      core: coreHolding,
      defense: defenseHolding,
      representative,
      representativeStrategy,
      entryDates,
    };
  });
  rows.sort((a, b) => {
    const rank = (row: MatrixRow) => (row.kind === 'treasury' ? 9 : row.core ? 0 : 1);
    return rank(a) - rank(b) || a.code.localeCompare(b.code);
  });

  const defenseState = overview.strategies.defense.state.state;

  const columns: ColumnsType<MatrixRow> = [
    codeColumn<MatrixRow>(84),
    nameColumn<MatrixRow>(150),
    {
      title: '类型',
      width: 92,
      render: (_, row) =>
        row.kind === 'treasury' ? <Tag>国债</Tag> : row.core ? <Tag color="blue">权益</Tag> : <Tag color="orange">防御权益</Tag>,
    },
    {
      title: '原始',
      width: 88,
      align: 'right',
      render: (_, row) => weightCell(row.core),
    },
    {
      title: (
        <Tooltip title="策略+防御：正常时沿用原始；防御中持有 40% 动态权益 + 60% 国债。">
          <span>防御 {defenseState === 'defense' ? <Tag color="orange">防御中</Tag> : null}</span>
        </Tooltip>
      ),
      width: 112,
      align: 'right',
      render: (_, row) => weightCell(row.defense),
    },
    {
      title: '今日涨跌',
      width: 92,
      align: 'right',
      render: (_, row) => (
        <span style={{ color: returnColor(row.representative.day_return) }}>
          {fmtSignedPct(row.representative.day_return)}
        </span>
      ),
    },
    {
      title: '买入日',
      width: 150,
      render: (_, row) => {
        const earliest = pickEntry(row);
        if (!earliest) return '—';
        if (row.entryDates.length === 1) return earliest;
        return (
          <Tooltip
            title={row.entryDates.map((item) => `${STRATEGY_LABEL[item.strategy]} ${item.date}`).join(' · ')}
          >
            <span>
              {earliest} <Typography.Text type="secondary">等</Typography.Text>
            </span>
          </Tooltip>
        );
      },
    },
  ];

  return (
    <Card
      size="small"
      title="两策略持仓对照"
      extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>点击行展开持有期 K 线</Typography.Text>}
    >
      <Table<MatrixRow>
        size="small"
        rowKey="key"
        columns={columns}
        dataSource={rows}
        pagination={false}
        scroll={{ x: 780 }}
        locale={{ emptyText: '当前无持仓' }}
        onRow={() => ({ style: { cursor: 'pointer' } })}
        expandable={{
          expandedRowRender: (row) => (
            <ExpandedKline
              code={row.code}
              nodeDate={overview.strategies[row.representativeStrategy].state.date}
              entryDate={row.representative.entry_date ?? pickEntry(row)}
            />
          ),
          rowExpandable: () => true,
          expandRowByClick: true,
        }}
      />
      <Space size={12} wrap style={{ marginTop: 8 }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          权重按原始等权/防御权重展示；防御正常时沿用原始持仓。
        </Typography.Text>
      </Space>
    </Card>
  );
}
