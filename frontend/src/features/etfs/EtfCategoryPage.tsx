import { useMemo, useState, type Key } from 'react';
import {
  Alert,
  App as AntdApp,
  Button,
  Card,
  Col,
  Empty,
  Grid,
  Input,
  InputNumber,
  Modal,
  Row,
  Segmented,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  theme,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { Link, useLocation } from 'react-router-dom';
import type { EtfCategoryRule, EtfCategoryRow, EtfCategoryValue } from '@/api/types';
import {
  useDeleteEtfCategoryRule,
  useEtfCategories,
  useSaveEtfCategories,
  useSaveEtfCategoryRule,
} from '@/features/etfs/useEtfCategories';

type StateFilter = 'unmarked' | 'confirmed' | 'all';

const STATE_OPTIONS = [
  { label: '待标记', value: 'unmarked' },
  { label: '已确认', value: 'confirmed' },
  { label: '全部', value: 'all' },
];

const TAG_COLOR: Record<EtfCategoryValue, string> = {
  industry_theme: 'blue',
  broad: 'geekblue',
  style: 'purple',
  cross_border: 'cyan',
  bond: 'gold',
  other: 'default',
};

const RULE_FIELD_LABEL: Record<EtfCategoryRule['field'], string> = {
  name: '名称',
  fund_type: '基金类型',
};

const RULE_MATCH_LABEL: Record<EtfCategoryRule['match_type'], string> = {
  contains: '包含',
  equals: '等于',
};

export default function EtfCategoryPage() {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;
  const { message } = AntdApp.useApp();
  const location = useLocation();
  const saveCategories = useSaveEtfCategories();
  const saveRule = useSaveEtfCategoryRule();
  const deleteRule = useDeleteEtfCategoryRule();

  const [stateFilter, setStateFilter] = useState<StateFilter>('unmarked');
  const [categoryFilter, setCategoryFilter] = useState<'all' | EtfCategoryValue>('all');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);

  const { data, isLoading, error } = useEtfCategories({
    state: stateFilter,
    category: categoryFilter === 'all' ? undefined : categoryFilter,
    q: keyword.trim() || undefined,
    page,
    page_size: pageSize,
  });
  const [selectedCodes, setSelectedCodes] = useState<Key[]>([]);
  const [batchCategory, setBatchCategory] = useState<EtfCategoryValue | undefined>();
  const [rulesOpen, setRulesOpen] = useState(false);
  const [ruleField, setRuleField] = useState<EtfCategoryRule['field']>('name');
  const [ruleMatchType, setRuleMatchType] = useState<EtfCategoryRule['match_type']>('contains');
  const [rulePattern, setRulePattern] = useState('');
  const [ruleCategory, setRuleCategory] = useState<EtfCategoryValue>('broad');
  const [rulePriority, setRulePriority] = useState(100);
  const [ruleNote, setRuleNote] = useState('');

  const summary = data?.summary;
  const categories = useMemo(() => data?.categories ?? [], [data]);
  const rules = useMemo(() => data?.rules ?? [], [data]);
  const rows = useMemo(() => data?.rows ?? [], [data]);
  const total = data?.total ?? 0;
  const categoryOptions = useMemo(
    () => categories.map((item) => ({ value: item.value, label: item.label })),
    [categories],
  );
  const labelOf = (value: EtfCategoryValue | null | undefined) =>
    categories.find((item) => item.value === value)?.label ?? value ?? '未标记';

  const selectedSet = useMemo(() => new Set(selectedCodes.map(String)), [selectedCodes]);
  const selectedRows = useMemo(
    () => rows.filter((row) => selectedSet.has(row.code)),
    [rows, selectedSet],
  );

  const handleClassify = (row: EtfCategoryRow, category: EtfCategoryValue) => {
    if (row.category === category) return;
    saveCategories.mutate([{ code: row.code, category }], {
      onSuccess: () => {
        message.success(`${row.code} 已标记为「${labelOf(category)}」`);
        setSelectedCodes((keys) => keys.filter((key) => String(key) !== row.code));
      },
      onError: (err) => message.error(`保存失败：${String(err)}`),
    });
  };

  const confirmSelectedBySuggestion = () => {
    const items = selectedRows
      .filter((row) => !row.category)
      .map((row) => ({
        code: row.code,
        category: row.suggested_category,
        note: '采纳规则建议',
      }));
    if (!items.length) {
      message.info('所选 ETF 没有可用的规则建议');
      return;
    }
    saveCategories.mutate(items, {
      onSuccess: (res) => {
        message.success(`已确认 ${res.updated} 只 ETF`);
        setSelectedCodes([]);
      },
      onError: (err) => message.error(`批量确认失败：${String(err)}`),
    });
  };

  const confirmSelectedBatch = () => {
    if (!batchCategory) return;
    const items = selectedRows
      .filter((row) => !row.category)
      .map((row) => ({ code: row.code, category: batchCategory }));
    if (!items.length) return;
    saveCategories.mutate(items, {
      onSuccess: (res) => {
        message.success(`已确认 ${res.updated} 只 ETF 为「${labelOf(batchCategory)}」`);
        setSelectedCodes([]);
        setBatchCategory(undefined);
      },
      onError: (err) => message.error(`批量确认失败：${String(err)}`),
    });
  };

  const addRule = () => {
    if (!rulePattern.trim()) {
      message.warning('请填写名称关键词或基金类型');
      return;
    }
    saveRule.mutate(
      {
        priority: rulePriority,
        field: ruleField,
        match_type: ruleMatchType,
        pattern: rulePattern.trim(),
        category: ruleCategory,
        enabled: true,
        note: ruleNote.trim() || null,
      },
      {
        onSuccess: () => {
          message.success('规则已新增，待标记列表的建议会立即更新');
          setRulePattern('');
          setRuleNote('');
        },
        onError: (err) => message.error(`规则保存失败：${String(err)}`),
      },
    );
  };

  const columns: ColumnsType<EtfCategoryRow> = [
    {
      title: '代码',
      dataIndex: 'code',
      width: 92,
      fixed: 'left',
      render: (code: string) => (
        <Link
          to={`/etf/${code}`}
          state={{ from: location.pathname + location.search }}
          onClick={(event) => event.stopPropagation()}
        >
          {code}
        </Link>
      ),
    },
    {
      title: '名称',
      dataIndex: 'name',
      width: 244,
      render: (name: string, row) => (
        <Space direction="vertical" size={2}>
          <Typography.Text strong ellipsis={{ tooltip: name }} style={{ maxWidth: 226 }}>
            {name}
          </Typography.Text>
          <Space size={4} wrap>
            <Tag>{row.fund_type ?? '类型未知'}</Tag>
            {row.status === 'delisted' && <Tag color="red">退市</Tag>}
            {row.list_date && (
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                上市 {row.list_date}
              </Typography.Text>
            )}
          </Space>
        </Space>
      ),
    },
    {
      title: '规则建议',
      key: 'suggest',
      width: 204,
      render: (_, row) => (
        <Space direction="vertical" size={2}>
          <Tag color={TAG_COLOR[row.suggested_category]}>{labelOf(row.suggested_category)}</Tag>
          {row.suggested_pattern ? (
            <Tooltip title={row.suggested_note}>
              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                命中「{row.suggested_pattern}」
              </Typography.Text>
            </Tooltip>
          ) : (
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              未命中规则，默认其他
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: '当前分类',
      key: 'category',
      width: 190,
      render: (_, row) => (
        <Space size={6} wrap>
          <Select<EtfCategoryValue>
            size="small"
            style={{ width: 112 }}
            value={row.category ?? undefined}
            placeholder="未标记"
            options={categoryOptions}
            loading={saveCategories.isPending}
            disabled={saveCategories.isPending}
            onChange={(value) => handleClassify(row, value)}
          />
          {row.source_label && (
            <Tag color={row.source === 'manual' ? 'green' : row.source === 'rule' ? 'blue' : 'default'}>
              {row.source_label}
            </Tag>
          )}
        </Space>
      ),
    },
    {
      title: '确认时间',
      dataIndex: 'confirmed_at',
      width: 152,
      render: (value: string | null) =>
        value ? (
          <Typography.Text style={{ fontSize: 12 }}>{value}</Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: '备注',
      dataIndex: 'note',
      width: 140,
      ellipsis: true,
      render: (value: string | null) => value || <Typography.Text type="secondary">—</Typography.Text>,
    },
    {
      title: '操作',
      key: 'action',
      width: 92,
      render: (_, row) =>
        row.category ? null : (
          <Button
            type="link"
            size="small"
            style={{ padding: 0 }}
            disabled={saveCategories.isPending}
            onClick={() => handleClassify(row, row.suggested_category)}
          >
            采纳建议
          </Button>
        ),
    },
  ];

  const ruleColumns: ColumnsType<EtfCategoryRule> = [
    {
      title: '优先级',
      dataIndex: 'priority',
      width: 72,
      sorter: (a, b) => a.priority - b.priority,
    },
    {
      title: '字段',
      dataIndex: 'field',
      width: 88,
      render: (value: EtfCategoryRule['field']) => RULE_FIELD_LABEL[value] ?? value,
    },
    {
      title: '匹配',
      dataIndex: 'match_type',
      width: 68,
      render: (value: EtfCategoryRule['match_type']) => RULE_MATCH_LABEL[value] ?? value,
    },
    { title: '模式', dataIndex: 'pattern', width: 150, ellipsis: true },
    {
      title: '分类',
      dataIndex: 'category',
      width: 98,
      render: (value: EtfCategoryValue) => <Tag color={TAG_COLOR[value]}>{labelOf(value)}</Tag>,
    },
    {
      title: '备注',
      dataIndex: 'note',
      ellipsis: true,
      render: (value: string | null) => value || <Typography.Text type="secondary">—</Typography.Text>,
    },
    {
      title: '启用',
      dataIndex: 'enabled',
      width: 68,
      render: (enabled: boolean, rule) => (
        <Switch
          size="small"
          checked={enabled}
          loading={saveRule.isPending}
          onChange={(checked) =>
            saveRule.mutate(
              {
                id: rule.id,
                priority: rule.priority,
                field: rule.field,
                match_type: rule.match_type,
                pattern: rule.pattern,
                category: rule.category,
                enabled: checked,
                note: rule.note,
              },
              {
                onSuccess: () => message.success(`规则已${checked ? '启用' : '停用'}`),
                onError: (err) => message.error(`规则更新失败：${String(err)}`),
              },
            )
          }
        />
      ),
    },
    {
      title: '操作',
      key: 'delete',
      width: 64,
      render: (_, rule) => (
        <Button
          type="link"
          danger
          size="small"
          style={{ padding: 0 }}
          loading={deleteRule.isPending}
          onClick={() =>
            deleteRule.mutate(rule.id, {
              onSuccess: () => message.success('规则已删除'),
              onError: (err) => message.error(`规则删除失败：${String(err)}`),
            })
          }
        >
          删除
        </Button>
      ),
    },
  ];

  if (error) {
    return <Alert type="error" showIcon message="ETF 分类加载失败" description={String(error)} />;
  }

  const unmarked = summary?.unmarked ?? 0;
  const unmarkedActive = summary?.unmarked_active ?? 0;
  const categoryCounts = summary?.category_counts;

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        type={unmarked > 0 ? 'warning' : 'success'}
        showIcon
        message={
          unmarked > 0
            ? `有 ${unmarked} 只 ETF 尚未确认分类（在册 ${unmarkedActive} 只）`
            : '所有 ETF 都已完成分类确认'
        }
        description={
          unmarked > 0
            ? '新同步的 ETF 不会自动进入行业主题池，确认后才会参与主题份额过热因子；规则建议仅供参考。分类变更会影响历史乘数，需要重建全天候历史才会反映。'
            : '主题过热因子只使用已确认的「行业主题」ETF；分类变更后需要重建全天候历史才会反映。'
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="待标记"
              value={unmarked}
              suffix={`/ ${summary?.total ?? 0}`}
              valueStyle={{ color: unmarked > 0 ? token.colorWarning : undefined }}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="已确认" value={summary?.confirmed ?? 0} suffix={`/ ${summary?.total ?? 0}`} />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="行业主题（进入因子池）"
              value={categoryCounts?.industry_theme ?? 0}
              valueStyle={{ color: token.colorPrimary }}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="其他分类"
              value={[
                `宽基 ${categoryCounts?.broad ?? 0}`,
                `风格 ${categoryCounts?.style ?? 0}`,
                `跨境 ${categoryCounts?.cross_border ?? 0}`,
                `债券 ${categoryCounts?.bond ?? 0}`,
              ].join(' · ')}
              valueStyle={{ fontSize: 13, lineHeight: 1.5 }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        size="small"
        title="分类清单"
        extra={
          <Button size="small" onClick={() => setRulesOpen(true)}>
            分类规则（{rules.length}）
          </Button>
        }
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap size={[8, 8]}>
            <Segmented
              options={STATE_OPTIONS}
              value={stateFilter}
              onChange={(value) => {
                setStateFilter(value as StateFilter);
                setPage(1);
                setSelectedCodes([]);
              }}
            />
            <Select
              style={{ width: 168 }}
              value={categoryFilter}
              onChange={(value) => {
                setCategoryFilter(value);
                setPage(1);
                setSelectedCodes([]);
              }}
              options={[
                { value: 'all', label: '全部分类' },
                ...categoryOptions,
              ]}
            />
            <Input.Search
              allowClear
              placeholder="搜索代码或名称"
              style={{ width: isMobile ? '100%' : 240 }}
              onSearch={(value) => {
                setKeyword(value);
                setPage(1);
                setSelectedCodes([]);
              }}
              onChange={(event) => {
                setKeyword(event.target.value);
                setPage(1);
                setSelectedCodes([]);
              }}
            />
            <Typography.Text type="secondary">共 {total} 只</Typography.Text>
          </Space>

          {selectedCodes.length > 0 && (
            <Card size="small" bodyStyle={{ padding: '8px 12px' }}>
              <Space wrap size={[8, 8]}>
                <Tag color="blue">已选 {selectedCodes.length} 只</Tag>
                <Button
                  type="primary"
                  size="small"
                  loading={saveCategories.isPending}
                  onClick={confirmSelectedBySuggestion}
                >
                  按建议确认
                </Button>
                <Select
                  size="small"
                  style={{ width: 140 }}
                  placeholder="批量设为..."
                  value={batchCategory}
                  options={categoryOptions}
                  onChange={setBatchCategory}
                />
                <Button
                  size="small"
                  disabled={!batchCategory}
                  loading={saveCategories.isPending}
                  onClick={confirmSelectedBatch}
                >
                  批量确认
                </Button>
              </Space>
            </Card>
          )}

          <Table<EtfCategoryRow>
            size="small"
            rowKey="code"
            loading={isLoading}
            columns={columns}
            dataSource={rows}
            rowSelection={{
              selectedRowKeys: selectedCodes,
              onChange: setSelectedCodes,
              getCheckboxProps: (record) => ({ disabled: Boolean(record.category) }),
            }}
            pagination={{
              current: page,
              pageSize,
              total,
              showSizeChanger: true,
              pageSizeOptions: ['20', '50', '100', '200'],
              showTotal: (count) => `共 ${count} 只`,
              onChange: (nextPage, nextSize) => {
                setPage(nextSize === pageSize ? nextPage : 1);
                setPageSize(nextSize);
                setSelectedCodes([]);
              },
            }}
            scroll={{ x: 1120 }}
            locale={{ emptyText: <Empty description="无匹配标的" /> }}
          />
        </Space>
      </Card>

      <Modal
        title="分类规则（数据库管理）"
        open={rulesOpen}
        onCancel={() => setRulesOpen(false)}
        footer={null}
        width={isMobile ? '100%' : 900}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="info"
            showIcon
            message="规则只生成待标记清单里的分类建议，不会自动改写已确认分类。"
            description="按优先级从小到大匹配，命中第一条即停止；没有命中的 ETF 建议归为「其他」。"
          />
          <Card size="small" title="新增规则">
            <Space wrap size={[8, 8]}>
              <Select
                size="small"
                style={{ width: 116 }}
                value={ruleField}
                options={[
                  { value: 'name', label: '字段：名称' },
                  { value: 'fund_type', label: '字段：基金类型' },
                ]}
                onChange={setRuleField}
              />
              <Select
                size="small"
                style={{ width: 96 }}
                value={ruleMatchType}
                options={[
                  { value: 'contains', label: '包含' },
                  { value: 'equals', label: '等于' },
                ]}
                onChange={setRuleMatchType}
              />
              <Input
                size="small"
                style={{ width: 180 }}
                placeholder="关键词或完整类型"
                value={rulePattern}
                onChange={(event) => setRulePattern(event.target.value)}
              />
              <Select
                size="small"
                style={{ width: 128 }}
                value={ruleCategory}
                options={categoryOptions}
                onChange={setRuleCategory}
              />
              <InputNumber
                size="small"
                min={0}
                max={9999}
                value={rulePriority}
                onChange={(value) => setRulePriority(Number(value ?? 100))}
              />
              <Input
                size="small"
                style={{ width: 150 }}
                placeholder="备注（可选）"
                value={ruleNote}
                onChange={(event) => setRuleNote(event.target.value)}
              />
              <Button
                type="primary"
                size="small"
                loading={saveRule.isPending}
                onClick={addRule}
              >
                添加规则
              </Button>
            </Space>
          </Card>
          <Table<EtfCategoryRule>
            size="small"
            rowKey="id"
            columns={ruleColumns}
            dataSource={rules}
            pagination={{ pageSize: 10, showSizeChanger: false, size: 'small' }}
            scroll={{ x: 760 }}
          />
        </Space>
      </Modal>
    </Space>
  );
}
