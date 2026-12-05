import { Alert, App as AntdApp, Button, Card, Col, Collapse, Empty, Row, Select, Space, Statistic, Table, Tabs, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { EChartsOption } from 'echarts';
import { useMemo, useState } from 'react';
import type {
  ArchitectureApi,
  ArchitecturePage,
  ArchitecturePayload,
  ArchitecturePipeline,
  ArchitectureRole,
  ArchitectureStep,
  ArchitectureTable,
} from '../api/types';
import ThemedECharts from '../components/common/ThemedECharts';
import { useArchitecture, useClearReadModel } from '../hooks/useArchitecture';

const LAYER_COLOR: Record<string, string> = {
  source: '#8c8c8c',
  L1: '#faad14',
  L2: '#52c41a',
  L3: '#722ed1',
  page: '#1677ff',
};

const KIND_LABEL: Record<ArchitectureTable['kind'], string> = {
  remote: '远程',
  seed: 'Seed',
  computed: '计算',
  cache: '缓存',
  manual: '手工',
};

const KIND_COLOR: Record<ArchitectureTable['kind'], string> = {
  remote: 'gold',
  seed: 'default',
  computed: 'green',
  cache: 'purple',
  manual: 'orange',
};

const LAYER_LABEL: Record<string, string> = {
  source: '外部来源',
  L1: 'L1 原始',
  L2: 'L2 派生',
  L3: 'L3 策略/账本',
};

const ROLE_LABEL: Record<ArchitectureRole, string> = {
  raw: '原始',
  fact: '事实',
  read_model: '读模型',
  legacy: '迁移',
};

const ROLE_COLOR: Record<ArchitectureRole, string> = {
  raw: 'gold',
  fact: 'green',
  read_model: 'blue',
  legacy: 'red',
};

function TableTags({ names, data, onPick }: { names: string[]; data: ArchitecturePayload; onPick?: (name: string) => void }) {
  const map = useMemo(() => new Map(data.tables.map((table) => [table.name, table])), [data]);
  if (!names.length) return <Typography.Text type="secondary">—</Typography.Text>;
  return (
    <Space size={[4, 4]} wrap>
      {names.map((name) => {
        const table = map.get(name);
        return (
          <Tag
            key={name}
            color={table ? KIND_COLOR[table.kind] : undefined}
            style={{ marginInlineEnd: 0, cursor: onPick ? 'pointer' : undefined }}
            onClick={() => onPick?.(name)}
          >
            {name}
          </Tag>
        );
      })}
    </Space>
  );
}

function TableDetail({ table, data }: { table: ArchitectureTable; data: ArchitecturePayload }) {
  const pipelineNames = new Map(data.pipelines.map((pipeline) => [pipeline.id, pipeline.name]));
  return (
    <Card
      size="small"
      title={`表 · ${table.name}`}
      extra={<Space size={4}><Tag color={ROLE_COLOR[table.role]}>{ROLE_LABEL[table.role]}</Tag><Tag color={KIND_COLOR[table.kind]}>{KIND_LABEL[table.kind]}</Tag></Space>}
    >
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        <Typography.Text>{table.description}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          来源：{table.origin} · 层级：{LAYER_LABEL[table.layer] ?? table.layer}
        </Typography.Text>
        {(table.canonical || table.replacement) && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {table.canonical ? `规范来源：${table.canonical}` : ''}
            {table.canonical && table.replacement ? ' · ' : ''}
            {table.replacement ? `替代表：${table.replacement}` : ''}
          </Typography.Text>
        )}
        {table.overlaps?.length ? (
          <Space size={[4, 4]} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>重叠：</Typography.Text>
            {table.overlaps.map((name) => <Tag key={name}>{name}</Tag>)}
            {table.planned_merge && <Tag color="orange">计划合并 → {table.planned_merge}</Tag>}
          </Space>
        ) : null}
        <Typography.Text strong style={{ fontSize: 12 }}>谁写入</Typography.Text>
        <Space size={[4, 4]} wrap>
          {table.producers.length ? table.producers.map((producer) => (
            <Tag key={`${producer.pipeline}-${producer.step}`} color="orange">
              {pipelineNames.get(producer.pipeline) ?? producer.pipeline} · {producer.step}
            </Tag>
          )) : <Typography.Text type="secondary">—</Typography.Text>}
        </Space>
        <Typography.Text strong style={{ fontSize: 12 }}>哪些接口读它</Typography.Text>
        <Space size={[4, 4]} wrap>
          {table.readers.length ? table.readers.map((id) => <Tag key={id}>{id}</Tag>) : <Typography.Text type="secondary">—</Typography.Text>}
        </Space>
        <Typography.Text strong style={{ fontSize: 12 }}>哪些页面用它的数据</Typography.Text>
        <Space size={[4, 4]} wrap>
          {table.pages.length ? table.pages.map((route) => <Tag key={route} color="blue">{route}</Tag>) : <Typography.Text type="secondary">—</Typography.Text>}
        </Space>
      </Space>
    </Card>
  );
}

function PageLineage({ page, data, onPickTable }: { page: ArchitecturePage; data: ArchitecturePayload; onPickTable: (name: string) => void }) {
  const apiMap = useMemo(() => new Map(data.apis.map((api) => [api.id, api])), [data]);
  const tableMap = useMemo(() => new Map(data.tables.map((table) => [table.name, table])), [data]);
  const apis = page.api_details.map((detail) => apiMap.get(detail.id)).filter((api): api is ArchitectureApi => Boolean(api));
  const tables = page.tables.map((name) => tableMap.get(name)).filter((table): table is ArchitectureTable => Boolean(table));
  const byLayer = new Map<string, ArchitectureTable[]>();
  for (const table of tables) {
    const list = byLayer.get(table.layer) ?? [];
    list.push(table);
    byLayer.set(table.layer, list);
  }
  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Card size="small" title={`页面 · ${page.name}`}>
        <Space direction="vertical" size={4}>
          <Typography.Text code>{page.route}</Typography.Text>
          <Typography.Text type="secondary">{page.description || '—'}</Typography.Text>
          <Typography.Text style={{ fontSize: 12 }}>
            调用 {apis.length} 个接口，读取 {tables.length} 张表
          </Typography.Text>
        </Space>
      </Card>
      <Card size="small" title="接口">
        <Row gutter={[12, 12]}>
          {apis.map((api) => (
            <Col xs={24} lg={12} key={api.id}>
              <Card size="small" style={{ height: '100%' }}>
                <Space direction="vertical" size={6} style={{ width: '100%' }}>
                  <Space size={6} wrap>
                    <Tag color={api.method === 'GET' ? 'blue' : 'orange'}>{api.method}</Tag>
                    <Typography.Text code style={{ fontSize: 12 }}>{api.path}</Typography.Text>
                    <Typography.Text strong>{api.name}</Typography.Text>
                  </Space>
                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                    被 {api.pages.length} 个页面使用{api.description ? ` · ${api.description}` : ''}
                  </Typography.Text>
                  <TableTags names={api.reads} data={data} onPick={onPickTable} />
                </Space>
              </Card>
            </Col>
          ))}
        </Row>
      </Card>
      <Card size="small" title="读取的表（按层）">
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          {Array.from(byLayer.entries()).map(([layer, rows]) => (
            <div key={layer}>
              <Tag color={LAYER_COLOR[layer]} style={{ marginBottom: 6 }}>{LAYER_LABEL[layer] ?? layer}</Tag>
              <Row gutter={[8, 8]}>
                {rows.map((table) => (
                  <Col xs={24} md={12} xl={8} key={table.name}>
                    <Card size="small" hoverable onClick={() => onPickTable(table.name)}>
                      <Space direction="vertical" size={4}>
                        <Space size={6} wrap>
                          <Typography.Text strong style={{ fontSize: 12 }}>{table.name}</Typography.Text>
                          <Tag color={ROLE_COLOR[table.role]}>{ROLE_LABEL[table.role]}</Tag>
                          <Tag color={KIND_COLOR[table.kind]}>{KIND_LABEL[table.kind]}</Tag>
                        </Space>
                        <Typography.Text type="secondary" style={{ fontSize: 11 }}>{table.description}</Typography.Text>
                        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                          {table.pages.length} 个页面共享 · {table.producers.length} 个写入步骤
                        </Typography.Text>
                      </Space>
                    </Card>
                  </Col>
                ))}
              </Row>
            </div>
          ))}
        </Space>
      </Card>
    </Space>
  );
}

type GraphNode = {
  id: string;
  name: string;
  category: number;
  x: number;
  y: number;
  symbolSize: number;
  value?: string;
  label?: { show?: boolean; width?: number; overflow?: string };
};

function buildGraph(data: ArchitecturePayload, focusPage: string | null): EChartsOption {
  const apiMap = new Map(data.apis.map((api) => [api.id, api]));
  const tableMap = new Map(data.tables.map((table) => [table.name, table]));

  const pages = focusPage ? data.pages.filter((page) => page.route === focusPage) : data.pages;
  const pageApis = new Set(pages.flatMap((page) => page.apis));
  const apis = focusPage ? data.apis.filter((api) => pageApis.has(api.id)) : data.apis;
  const tableNames = focusPage
    ? new Set(pages.flatMap((page) => page.tables))
    : new Set(data.tables.map((table) => table.name));
  const tables = data.tables.filter((table) => tableNames.has(table.name));
  const pipelines = focusPage
    ? data.pipelines.filter((pipeline) =>
        pipeline.steps.some((step) => step.writes.some((name) => tableNames.has(name))))
    : data.pipelines;

  const categories = [
    { name: '页面', itemStyle: { color: LAYER_COLOR.page } },
    { name: '接口', itemStyle: { color: '#13c2c2' } },
    { name: 'L1 原始', itemStyle: { color: LAYER_COLOR.L1 } },
    { name: 'L2 派生', itemStyle: { color: LAYER_COLOR.L2 } },
    { name: 'L3 策略/账本', itemStyle: { color: LAYER_COLOR.L3 } },
    { name: '定时器', itemStyle: { color: '#fa541c' } },
  ];
  const categoryOf = (layer: string) => (layer === 'L1' ? 2 : layer === 'L2' ? 3 : 4);

  const spacing = 28;
  const positions = (count: number) => Array.from({ length: count }, (_, i) => (i - (count - 1) / 2) * spacing);
  const pageY = positions(pages.length);
  const apiY = positions(apis.length);
  const tableY = positions(tables.length);
  const pipelineY = positions(pipelines.length);

  const nodes: GraphNode[] = [
    ...pages.map((page, i) => ({
      id: `page:${page.route}`,
      name: page.route,
      category: 0,
      x: 0,
      y: pageY[i],
      symbolSize: 24,
      value: page.name,
      label: { show: true, width: 110, overflow: 'truncate' },
    })),
    ...apis.map((api, i) => ({
      id: `api:${api.id}`,
      name: `${api.method} ${api.path.replace('/api/', '')}`,
      category: 1,
      x: 300,
      y: apiY[i],
      symbolSize: 14,
      value: `${api.name} · ${api.pages.length} 页面`,
      label: { show: Boolean(focusPage), width: 130, overflow: 'truncate' },
    })),
    ...tables.map((table, i) => ({
      id: `table:${table.name}`,
      name: table.name,
      category: categoryOf(table.layer),
      x: 600,
      y: tableY[i],
      symbolSize: 14 + Math.min(10, table.pages.length * 2),
      value: `${ROLE_LABEL[table.role]} · ${table.description} · ${table.pages.length} 页面`,
      label: { show: Boolean(focusPage), width: 150, overflow: 'truncate' },
    })),
    ...pipelines.map((pipeline, i) => ({
      id: `pipeline:${pipeline.id}`,
      name: pipeline.name,
      category: 5,
      x: 900,
      y: pipelineY[i],
      symbolSize: 20,
      value: `${pipeline.schedule} · ${pipeline.trigger}`,
      label: { show: Boolean(focusPage), width: 120, overflow: 'truncate' },
    })),
  ];

  const links: Array<Record<string, unknown>> = [];
  for (const page of pages) {
    for (const apiId of page.apis) {
      if (apiMap.has(apiId)) {
        links.push({ source: `page:${page.route}`, target: `api:${apiId}`, lineStyle: { color: '#1677ff', opacity: 0.35 } });
      }
    }
  }
  for (const api of apis) {
    for (const name of [...api.reads, ...api.writes]) {
      if (tableMap.has(name) && tableNames.has(name)) {
        links.push({ source: `api:${api.id}`, target: `table:${name}`, lineStyle: { color: '#52c41a', opacity: 0.3 } });
      }
    }
  }
  for (const pipeline of pipelines) {
    for (const step of pipeline.steps) {
      for (const name of step.writes) {
        if (tableMap.has(name) && tableNames.has(name)) {
          links.push({ source: `pipeline:${pipeline.id}`, target: `table:${name}`, lineStyle: { color: '#fa541c', opacity: 0.35 } });
        }
      }
    }
  }

  const series = {
    type: 'graph',
    layout: 'none',
    roam: true,
    draggable: true,
    categories,
    data: nodes,
    links,
    edgeSymbol: ['none', 'arrow'],
    edgeSymbolSize: 5,
    lineStyle: { width: 1, curveness: 0.1 },
    emphasis: { focus: 'adjacency', lineStyle: { width: 2 } },
    label: { show: true, position: 'right', fontSize: 10 },
  };
  return {
    tooltip: {
      formatter: (params: unknown) => {
        const item = params as { dataType?: string; data?: Record<string, unknown> };
        const node = item.data ?? {};
        if (item.dataType === 'edge') return '读取 / 写入关系';
        return `<b>${String(node.name ?? '')}</b><br/>${String(node.value ?? '')}`;
      },
    },
    series: [series],
  } as EChartsOption;
}

const PIPELINE_COLUMNS: ColumnsType<ArchitectureStep> = [
  { title: '步骤', dataIndex: 'name', width: 130 },
  {
    title: '读取',
    width: 280,
    render: (_, step) => step.reads.join('、') || '—',
  },
  { title: '算法', dataIndex: 'algorithm', width: 300, render: (value: string) => <Typography.Text code style={{ fontSize: 11 }}>{value}</Typography.Text> },
  {
    title: '写入',
    width: 300,
    render: (_, step) => step.writes.join('、') || '—',
  },
  { title: '说明', dataIndex: 'note', width: 220, render: (value: string) => value || '—' },
];

function PipelinePanel({ pipeline }: { pipeline: ArchitecturePipeline }) {
  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      <Space size={8} wrap>
        <Tag color="orange">{pipeline.schedule}</Tag>
        <Tag>{pipeline.trigger}</Tag>
        <Typography.Text type="secondary">{pipeline.description}</Typography.Text>
      </Space>
      <Table<ArchitectureStep>
        size="small"
        rowKey={(step) => `${pipeline.id}-${step.name}`}
        columns={PIPELINE_COLUMNS}
        dataSource={pipeline.steps}
        pagination={false}
        scroll={{ x: 1200 }}
      />
    </Space>
  );
}

export default function ArchitecturePage() {
  const { message } = AntdApp.useApp();
  const { data, isLoading, error } = useArchitecture();
  const clearCache = useClearReadModel();
  const [focusPage, setFocusPage] = useState<string>('');
  const [selectedTable, setSelectedTable] = useState<string | null>(null);
  const [roleFilter, setRoleFilter] = useState<ArchitectureRole | 'all'>('all');

  const graph = useMemo(() => (data ? buildGraph(data, focusPage || null) : null), [data, focusPage]);
  const pageOptions = data?.pages.map((page) => ({ label: `${page.name}（${page.route}）`, value: page.route })) ?? [];
  const page = data && focusPage ? data.pages.find((item) => item.route === focusPage) ?? null : null;
  const table = data && selectedTable ? data.tables.find((item) => item.name === selectedTable) ?? null : null;

  if (error) {
    return <Alert type="error" showIcon message="数据架构加载失败" description={String(error)} />;
  }

  const sharedTables = data
    ? [...data.tables]
        .filter((table) => roleFilter === 'all' || table.role === roleFilter)
        .sort((a, b) => b.pages.length - a.pages.length || a.name.localeCompare(b.name))
    : [];
  const sharedTableColumns: ColumnsType<ArchitectureTable> = [
    { title: '表', dataIndex: 'name', width: 190, render: (value: string) => <Typography.Text strong>{value}</Typography.Text> },
    { title: '层', dataIndex: 'layer', width: 100, render: (value: string) => <Tag color={LAYER_COLOR[value]}>{LAYER_LABEL[value] ?? value}</Tag> },
    { title: '角色', dataIndex: 'role', width: 90, render: (value: ArchitectureRole) => <Tag color={ROLE_COLOR[value]}>{ROLE_LABEL[value]}</Tag> },
    { title: '来源', dataIndex: 'kind', width: 80, render: (value: ArchitectureTable['kind']) => <Tag color={KIND_COLOR[value]}>{KIND_LABEL[value]}</Tag> },
    { title: '写入步骤', width: 300, render: (_, row) => row.producers.length ? `${row.producers.length} 个` : '—' },
    { title: '读取接口', width: 100, render: (_, row) => row.readers.length },
    { title: '使用页面', width: 100, render: (_, row) => row.pages.length },
    {
      title: '页面',
      render: (_, row) => (
        <Space size={[4, 4]} wrap>
          {row.pages.map((route) => <Tag key={route} color="blue">{route}</Tag>)}
        </Space>
      ),
    },
  ];

  const pageColumns: ColumnsType<ArchitecturePage> = [
    { title: '路由', dataIndex: 'route', width: 180, render: (value: string) => <Typography.Text code>{value}</Typography.Text> },
    { title: '页面', dataIndex: 'name', width: 160 },
    { title: '接口数', width: 90, render: (_, row) => row.apis.length },
    { title: '表数', width: 90, render: (_, row) => row.tables.length },
    { title: '说明', dataIndex: 'description', render: (value: string) => value || '—' },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title="数据架构与数据血缘"
        extra={
          <Space size={8} wrap>
            <Typography.Text type="secondary">页面 → 接口 → 表 → 定时器/来源</Typography.Text>
            <Button
              size="small"
              loading={clearCache.isPending}
              onClick={() =>
                clearCache.mutate(undefined, {
                  onSuccess: () => message.success('已清空读模型缓存，下一次请求会重新构建'),
                })
              }
            >
              清空读模型缓存
            </Button>
          </Space>
        }
      >
        <Row gutter={[16, 16]}>
          <Col xs={12} md={6}><Statistic title="表" value={data?.counts.tables ?? 0} loading={isLoading} /></Col>
          <Col xs={12} md={6}><Statistic title="接口" value={data?.counts.apis ?? 0} loading={isLoading} /></Col>
          <Col xs={12} md={6}><Statistic title="页面" value={data?.counts.pages ?? 0} loading={isLoading} /></Col>
          <Col xs={12} md={6}><Statistic title="定时器/任务" value={data?.counts.pipelines ?? 0} loading={isLoading} /></Col>
        </Row>
        {data && (
          <Space size={[6, 6]} wrap style={{ marginTop: 12 }}>
            {(Object.keys(ROLE_LABEL) as ArchitectureRole[]).map((role) => (
              <Tag key={role} color={ROLE_COLOR[role]}>
                {ROLE_LABEL[role]} {data.tables.filter((table) => table.role === role).length}
              </Tag>
            ))}
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              读模型可随时清理重建；事实层与原始层不可当缓存清理
            </Typography.Text>
          </Space>
        )}
      </Card>

      <Card size="small" loading={isLoading}>
        {!data ? <Empty description="暂无架构数据" /> : (
          <Tabs
            items={[
              {
                key: 'lineage',
                label: '数据血缘',
                children: (
                  <Space direction="vertical" size={12} style={{ width: '100%' }}>
                    <Space wrap>
                      <Typography.Text strong>选择页面</Typography.Text>
                      <Select
                        allowClear
                        showSearch
                        style={{ minWidth: 280 }}
                        placeholder="全部页面（按表查看共享关系）"
                        options={pageOptions}
                        value={focusPage || undefined}
                        onChange={(value) => { setFocusPage(value ?? ''); setSelectedTable(null); }}
                      />
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        清空后显示所有表的“被哪些页面共享”汇总
                      </Typography.Text>
                    </Space>
                    {page ? <PageLineage page={page} data={data} onPickTable={setSelectedTable} /> : (
                      <Card
                        size="small"
                        title="全部表 · 共享关系"
                        extra={
                          <Select
                            size="small"
                            style={{ width: 120 }}
                            value={roleFilter}
                            onChange={(value) => setRoleFilter(value as ArchitectureRole | 'all')}
                            options={[
                              { label: '全部角色', value: 'all' },
                              { label: '原始', value: 'raw' },
                              { label: '事实', value: 'fact' },
                              { label: '读模型', value: 'read_model' },
                              { label: '迁移', value: 'legacy' },
                            ]}
                          />
                        }
                      >
                        <Table<ArchitectureTable>
                          size="small"
                          rowKey="name"
                          columns={sharedTableColumns}
                          dataSource={sharedTables}
                          pagination={{ defaultPageSize: 15, showSizeChanger: true, pageSizeOptions: ['15', '30', '50'] }}
                          scroll={{ x: 1100 }}
                          onRow={(row) => ({ onClick: () => setSelectedTable(row.name), style: { cursor: 'pointer' } })}
                        />
                      </Card>
                    )}
                    {table && <TableDetail table={table} data={data} />}
                  </Space>
                ),
              },
              {
                key: 'graph',
                label: '全景图',
                children: (
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    <Space wrap>
                      <Select
                        allowClear
                        showSearch
                        style={{ minWidth: 280 }}
                        placeholder="聚焦某个页面（默认全部）"
                        options={pageOptions}
                        value={focusPage || undefined}
                        onChange={(value) => setFocusPage(value ?? '')}
                      />
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        箭头：页面 → 接口 → 表；定时器 → 表。拖拽/缩放查看；悬停高亮相邻节点
                      </Typography.Text>
                    </Space>
                    {graph ? <ThemedECharts option={graph} style={{ height: 780 }} notMerge /> : <Empty />}
                  </Space>
                ),
              },
              {
                key: 'pipelines',
                label: '定时器 / 链路',
                children: (
                  <Collapse
                    items={data.pipelines.map((pipeline) => ({
                      key: pipeline.id,
                      label: (
                        <Space size={8} wrap>
                          <Typography.Text strong>{pipeline.name}</Typography.Text>
                          <Tag color="orange">{pipeline.schedule}</Tag>
                          <Tag>{pipeline.trigger}</Tag>
                        </Space>
                      ),
                      children: <PipelinePanel pipeline={pipeline} />,
                    }))}
                  />
                ),
              },
              {
                key: 'pages',
                label: '页面',
                children: (
                  <Table<ArchitecturePage>
                    size="small"
                    rowKey="route"
                    columns={pageColumns}
                    dataSource={data.pages}
                    pagination={false}
                    scroll={{ x: 900 }}
                    expandable={{
                      expandRowByClick: true,
                      expandedRowRender: (row) => (
                        <Space direction="vertical" size={8} style={{ width: '100%' }}>
                          <Typography.Text strong>调用的接口</Typography.Text>
                          <Space size={[4, 4]} wrap>
                            {row.api_details.map((api) => <Tag key={api.id} color="blue">{api.id}</Tag>)}
                          </Space>
                          <Typography.Text strong>读取的表</Typography.Text>
                          <Space size={[4, 4]} wrap>
                            {row.tables.map((name) => <Tag key={name}>{name}</Tag>)}
                          </Space>
                        </Space>
                      ),
                    }}
                  />
                ),
              },
            ]}
          />
        )}
      </Card>
    </Space>
  );
}
