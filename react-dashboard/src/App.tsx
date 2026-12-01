import {useMemo, useState} from 'react';
import {
  Layout,
  LayoutHeader,
  LayoutContent,
  LayoutPanel,
  VStack,
  HStack,
  StackItem,
  Card,
} from '@astryxdesign/core/Layout';
import {Grid} from '@astryxdesign/core/Grid';
import {Heading, Text} from '@astryxdesign/core/Text';
import {Badge} from '@astryxdesign/core/Badge';
import {Button} from '@astryxdesign/core/Button';
import {TextInput} from '@astryxdesign/core/TextInput';
import {
  Table,
  pixel,
  proportional,
  useTableSortable,
  useTableSortableState,
} from '@astryxdesign/core/Table';
import type {TableColumn, TableSortComparator} from '@astryxdesign/core/Table';
import {TabList, Tab} from '@astryxdesign/core/TabList';
import {
  SegmentedControl,
  SegmentedControlItem,
} from '@astryxdesign/core/SegmentedControl';
import {Banner} from '@astryxdesign/core/Banner';
import {Divider} from '@astryxdesign/core/Divider';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import type {StatusDotVariant} from '@astryxdesign/core/StatusDot';
import {Token} from '@astryxdesign/core/Token';
import {List, ListItem} from '@astryxdesign/core/List';
import {Icon} from '@astryxdesign/core/Icon';
import {useToast} from '@astryxdesign/core/Toast';
import {useMediaQuery} from '@astryxdesign/core/hooks';
import {
  ArrowDownTrayIcon as DownloadIcon,
  BellAlertIcon as BellIcon,
  MagnifyingGlassIcon as SearchIcon,
  MoonIcon,
  ShieldExclamationIcon as ShieldIcon,
  SunIcon,
} from '@heroicons/react/24/outline';

import snapshot from './data/financeSnapshot.json';

type ActiveTab = 'reconciliation' | 'ageing' | 'payrun' | 'audit';

interface MatchRow extends Record<string, unknown> {
  bank_name: string;
  txn_date: string;
  ref_no: string;
  description: string;
  txn_type: string;
  credit_amount: string;
  debit_amount: string;
  match_status: string;
  matched_invoices: string;
  customer_code: string;
  customer_name: string;
  invoice_gross_total: string;
  credit_note_applied: string;
  tds_or_discount_deducted: string;
  expected_net_amount: string;
  variance_amount: string;
  match_rule: string;
  audit_notes: string;
  recommended_action: string;
}

interface AgeingRow extends Record<string, unknown> {
  customer_code: string;
  customer_name: string;
  invoice_no: string;
  invoice_date: string;
  due_date: string;
  credit_days: number;
  days_overdue: number;
  ageing_bucket: string;
  invoice_total: string;
  approved_credit_note: string;
  verified_paid: string;
  open_balance_strict: string;
  pending_review_receipt: string;
  net_open_after_review: string;
  review_status: string;
  stop_supply_flag: string;
  source: string;
}

interface PayRunRow extends Record<string, unknown> {
  bill_no: string;
  vendor_code: string;
  vendor_name: string;
  msme_udyam: string;
  vendor_invoice_no: string;
  bill_date: string;
  due_date: string;
  approved_by: string;
  gross_bill_amount: string;
  discount_or_grn_hold: string;
  recommended_friday_payout: string;
  action_status: string;
  payout_account_guardrail: string;
  rationale: string;
}

interface AuditRow extends Record<string, unknown> {
  category: string;
  reference: string;
  severity: string;
  detail: string;
}

const MATCH_ROWS = snapshot.matches as MatchRow[];
const AGEING_ROWS = snapshot.ageing as AgeingRow[];
const PAYRUN_ROWS = snapshot.friday_payment_run as PayRunRow[];
const AUDIT_ROWS = snapshot.audit_events as AuditRow[];

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatInr(value: number | string): string {
  const num = typeof value === 'number' ? value : Number(value || 0);
  return inrFormatter.format(Number.isFinite(num) ? num : 0);
}

function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (rows.length === 0) {
    return;
  }
  const headers = Object.keys(rows[0]);
  const escape = (v: unknown) => {
    const s = String(v ?? '');
    return s.includes(',') || s.includes('"') || s.includes('\n')
      ? `"${s.replaceAll('"', '""')}"`
      : s;
  };
  const csv = [
    headers.join(','),
    ...rows.map(r => headers.map(h => escape(r[h])).join(',')),
  ].join('\n');
  const blob = new Blob([csv], {type: 'text/csv;charset=utf-8;'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function matchStatusTokenColor(
  status: string,
): 'green' | 'yellow' | 'gray' {
  if (status === 'AUTO_MATCHED') {
    return 'green';
  }
  if (status === 'NEEDS_REVIEW') {
    return 'yellow';
  }
  return 'gray';
}

function payActionTokenColor(
  status: string,
): 'green' | 'blue' | 'yellow' | 'red' | 'gray' {
  if (status === 'PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY') {
    return 'blue';
  }
  if (status.startsWith('PAY_FRIDAY')) {
    return 'green';
  }
  if (status.startsWith('HOLD')) {
    return 'red';
  }
  if (status === 'SCHEDULE_LATER') {
    return 'yellow';
  }
  return 'gray';
}

function auditSeverityDot(severity: string): StatusDotVariant {
  if (severity === 'CRITICAL' || severity === 'ERROR') {
    return 'error';
  }
  if (severity === 'WARNING') {
    return 'warning';
  }
  return 'accent';
}

function KpiCard({
  label,
  value,
  subtext,
  status,
  countBadge,
}: {
  label: string;
  value: string;
  subtext: string;
  status: StatusDotVariant;
  countBadge?: number;
}) {
  return (
    <Card padding={4}>
      <VStack gap={2}>
        <HStack gap={2} vAlign="center" hAlign="between">
          <HStack gap={2} vAlign="center">
            <StatusDot variant={status} label={label} />
            <Text type="label" color="secondary">
              {label}
            </Text>
          </HStack>
          {countBadge !== undefined && (
            <Badge label={countBadge} variant="neutral" />
          )}
        </HStack>
        <Heading level={2}>{value}</Heading>
        <Text type="supporting" color="secondary">
          {subtext}
        </Text>
      </VStack>
    </Card>
  );
}

function TriageRail({
  onInspectBec,
  onJumpToStopSupply,
}: {
  onInspectBec: () => void;
  onJumpToStopSupply: () => void;
}) {
  const needsReviewCount = MATCH_ROWS.filter(
    r => r.match_status === 'NEEDS_REVIEW',
  ).length;
  const stopSupplyCount = snapshot.stop_supply_list.length;

  return (
    <VStack gap={4} padding={4}>
      <HStack gap={2} vAlign="center" hAlign="between">
        <HStack gap={2} vAlign="center">
          <Icon icon={ShieldIcon} size="sm" color="error" />
          <Heading level={3}>Control Guardrails</Heading>
        </HStack>
        <Badge label={needsReviewCount + stopSupplyCount + 1} variant="error" />
      </HStack>
      <Text type="supporting" color="secondary">
        Read-only decision support · As-of {snapshot.as_of_date}
      </Text>
      <Divider />

      <VStack gap={2}>
        <HStack gap={2} vAlign="center" hAlign="between">
          <Text type="label" color="secondary">
            BEC SECURITY QUARANTINE
          </Text>
          <Badge label={1} variant="error" />
        </HStack>
        <List density="compact" hasDividers>
          <ListItem
            label="V02 Sharma Packaging · B-506"
            description="Spoofed accounts@sharma-packagng.in tried diverting ₹1,64,000 to A/c 9921. Pay old A/c 4410 only."
            startContent={
              <StatusDot
                variant="error"
                label="BEC Alert"
                isPulsing
              />
            }
            endContent={
              <Button
                label="Verify"
                size="sm"
                variant="primary"
                onClick={onInspectBec}
              />
            }
          />
        </List>
      </VStack>

      <Divider />

      <VStack gap={2}>
        <HStack gap={2} vAlign="center" hAlign="between">
          <Text type="label" color="secondary">
            MONDAY STOP-SUPPLY LIST
          </Text>
          <Badge label={stopSupplyCount} variant="warning" />
        </HStack>
        <List density="compact" hasDividers>
          <ListItem
            label="Wardha Kirana Stores · NGP-0090"
            description="₹21,000.00 · 14-char GSTIN 27AABFW1234K1Z · missing from customer master."
            startContent={<StatusDot variant="warning" label="KYC Hold" />}
            endContent={
              <Button
                label="View"
                size="sm"
                variant="secondary"
                onClick={onJumpToStopSupply}
              />
            }
          />
          <ListItem
            label="Metro FreshMart · INV-0995"
            description="Cleared to ₹0.00 via CFO-approved CN-0042 (₹1,05,000). Removed from Stop-Supply."
            startContent={<StatusDot variant="success" label="Cleared" />}
          />
        </List>
      </VStack>

      <Divider />

      <VStack gap={2}>
        <HStack gap={2} vAlign="center" hAlign="between">
          <Text type="label" color="secondary">
            CFO 16:45 EMAIL DELTA
          </Text>
          <Badge label={4} variant="info" />
        </HStack>
        <MetadataList orientation="vertical" label={{position: 'start'}}>
          <MetadataListItem label="CN-0042 Approved">
            {formatInr(105000)}
          </MetadataListItem>
          <MetadataListItem label="Total Approved CNs">
            {formatInr(snapshot.kpis.approved_credit_notes_total)}
          </MetadataListItem>
          <MetadataListItem label="Nagpur Unposted PDFs">
            {formatInr(snapshot.kpis.nagpur_invoices_total)}
          </MetadataListItem>
          <MetadataListItem label="Northstar Floor Buffer">
            {formatInr(snapshot.kpis.northstar_buffer_above_floor)}
          </MetadataListItem>
        </MetadataList>
      </VStack>
    </VStack>
  );
}

export default function App({
  colorMode,
  onToggleColorMode,
}: {
  colorMode: 'light' | 'dark';
  onToggleColorMode: () => void;
}) {
  const showToast = useToast();
  const isNarrow = useMediaQuery('(max-width: 1120px)');

  const [activeTab, setActiveTab] = useState<ActiveTab>('reconciliation');
  const [searchQuery, setSearchQuery] = useState('');
  const [reconFilter, setReconFilter] = useState('ALL');
  const [ageingFilter, setAgeingFilter] = useState('ALL');
  const [payrunFilter, setPayrunFilter] = useState('ALL');
  const [auditFilter, setAuditFilter] = useState('ALL');
  const [showRail, setShowRail] = useState(true);

  const resetFilters = () => {
    setSearchQuery('');
    setReconFilter('ALL');
    setAgeingFilter('ALL');
    setPayrunFilter('ALL');
    setAuditFilter('ALL');
  };

  // Filtered datasets
  const q = searchQuery.trim().toLowerCase();

  const filteredMatches = useMemo(() => {
    return MATCH_ROWS.filter(row => {
      if (reconFilter !== 'ALL' && row.match_status !== reconFilter) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        row.ref_no.toLowerCase().includes(q) ||
        row.description.toLowerCase().includes(q) ||
        row.customer_name.toLowerCase().includes(q) ||
        row.matched_invoices.toLowerCase().includes(q) ||
        row.match_rule.toLowerCase().includes(q)
      );
    });
  }, [reconFilter, q]);

  const filteredAgeing = useMemo(() => {
    return AGEING_ROWS.filter(row => {
      if (ageingFilter === 'OVERDUE' && row.days_overdue <= 0) {
        return false;
      }
      if (ageingFilter === 'NOT_DUE' && row.days_overdue > 0) {
        return false;
      }
      if (
        ageingFilter === 'STOP_SUPPLY' &&
        !row.stop_supply_flag.startsWith('YES')
      ) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        row.invoice_no.toLowerCase().includes(q) ||
        row.customer_name.toLowerCase().includes(q) ||
        row.ageing_bucket.toLowerCase().includes(q) ||
        row.stop_supply_flag.toLowerCase().includes(q)
      );
    });
  }, [ageingFilter, q]);

  const filteredPayrun = useMemo(() => {
    return PAYRUN_ROWS.filter(row => {
      const payout = Number(row.recommended_friday_payout || 0);
      if (payrunFilter === 'PAY' && payout <= 0) {
        return false;
      }
      if (payrunFilter === 'HOLD_EXCLUDE' && payout > 0) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        row.bill_no.toLowerCase().includes(q) ||
        row.vendor_name.toLowerCase().includes(q) ||
        row.vendor_invoice_no.toLowerCase().includes(q) ||
        row.action_status.toLowerCase().includes(q) ||
        row.rationale.toLowerCase().includes(q)
      );
    });
  }, [payrunFilter, q]);

  const filteredAudit = useMemo(() => {
    return AUDIT_ROWS.filter(row => {
      if (
        auditFilter === 'ALERTS' &&
        row.severity !== 'CRITICAL' &&
        row.severity !== 'WARNING' &&
        row.severity !== 'ERROR'
      ) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        row.category.toLowerCase().includes(q) ||
        row.reference.toLowerCase().includes(q) ||
        row.detail.toLowerCase().includes(q)
      );
    });
  }, [auditFilter, q]);

  // Sortable Table states
  const matchComparators = useMemo<
    Partial<Record<string, TableSortComparator<MatchRow>>>
  >(
    () => ({
      txn_date: (a, b) => a.txn_date.localeCompare(b.txn_date),
      ref_no: (a, b) => a.ref_no.localeCompare(b.ref_no),
      credit_amount: (a, b) =>
        Number(a.credit_amount) - Number(b.credit_amount),
      match_status: (a, b) => a.match_status.localeCompare(b.match_status),
    }),
    [],
  );
  const {sortedData: sortedMatches, sortConfig: matchSortConfig} =
    useTableSortableState<MatchRow>({
      data: filteredMatches,
      comparators: matchComparators,
    });
  const matchSortPlugin = useTableSortable<MatchRow>(matchSortConfig);

  const ageingComparators = useMemo<
    Partial<Record<string, TableSortComparator<AgeingRow>>>
  >(
    () => ({
      invoice_no: (a, b) => a.invoice_no.localeCompare(b.invoice_no),
      customer_name: (a, b) => a.customer_name.localeCompare(b.customer_name),
      days_overdue: (a, b) => a.days_overdue - b.days_overdue,
      open_balance_strict: (a, b) =>
        Number(a.open_balance_strict) - Number(b.open_balance_strict),
    }),
    [],
  );
  const {sortedData: sortedAgeing, sortConfig: ageingSortConfig} =
    useTableSortableState<AgeingRow>({
      data: filteredAgeing,
      comparators: ageingComparators,
    });
  const ageingSortPlugin = useTableSortable<AgeingRow>(ageingSortConfig);

  const payComparators = useMemo<
    Partial<Record<string, TableSortComparator<PayRunRow>>>
  >(
    () => ({
      bill_no: (a, b) => a.bill_no.localeCompare(b.bill_no),
      vendor_name: (a, b) => a.vendor_name.localeCompare(b.vendor_name),
      gross_bill_amount: (a, b) =>
        Number(a.gross_bill_amount) - Number(b.gross_bill_amount),
      recommended_friday_payout: (a, b) =>
        Number(a.recommended_friday_payout) -
        Number(b.recommended_friday_payout),
    }),
    [],
  );
  const {sortedData: sortedPayrun, sortConfig: paySortConfig} =
    useTableSortableState<PayRunRow>({
      data: filteredPayrun,
      comparators: payComparators,
    });
  const paySortPlugin = useTableSortable<PayRunRow>(paySortConfig);

  // Table column definitions
  const matchColumns = useMemo<TableColumn<MatchRow>[]>(
    () => [
      {
        key: 'ref_no',
        header: 'Ref',
        width: pixel(104),
        sortable: true,
        renderCell: item => (
          <Text weight="semibold" hasTabularNumbers>
            {item.ref_no}
          </Text>
        ),
      },
      {
        key: 'txn_date',
        header: 'Date',
        width: pixel(112),
        sortable: true,
        renderCell: item => (
          <Text hasTabularNumbers color="secondary">
            {item.txn_date}
          </Text>
        ),
      },
      {
        key: 'bank_name',
        header: 'Bank',
        width: pixel(130),
        renderCell: item => <Text>{item.bank_name}</Text>,
      },
      {
        key: 'customer_name',
        header: 'Customer / Narration',
        width: proportional(2),
        renderCell: item => (
          <VStack gap={0.5}>
            <Text weight="medium" maxLines={1}>
              {item.customer_name || item.description}
            </Text>
            <Text type="supporting" color="secondary" maxLines={1}>
              {item.matched_invoices
                ? `${item.matched_invoices} · ${item.match_rule}`
                : item.match_rule}
            </Text>
          </VStack>
        ),
      },
      {
        key: 'credit_amount',
        header: 'Amount',
        width: pixel(140),
        align: 'end',
        sortable: true,
        renderCell: item => {
          const amt =
            Number(item.credit_amount) > 0
              ? item.credit_amount
              : item.debit_amount;
          return (
            <Text hasTabularNumbers weight="semibold">
              {formatInr(amt)}
            </Text>
          );
        },
      },
      {
        key: 'match_status',
        header: 'Status',
        width: pixel(145),
        sortable: true,
        renderCell: item => (
          <Token
            size="sm"
            color={matchStatusTokenColor(item.match_status)}
            label={item.match_status}
          />
        ),
      },
      {
        key: 'action',
        header: 'Action',
        width: pixel(105),
        align: 'end',
        renderCell: item => (
          <Button
            label={item.match_status === 'NEEDS_REVIEW' ? 'Review' : 'Inspect'}
            size="sm"
            variant={
              item.match_status === 'NEEDS_REVIEW' ? 'primary' : 'secondary'
            }
            onClick={() =>
              showToast({
                body: `${item.ref_no}: ${item.audit_notes} (${item.recommended_action})`,
                uniqueID: `match-${item.ref_no}`,
              })
            }
          />
        ),
      },
    ],
    [showToast],
  );

  const ageingColumns = useMemo<TableColumn<AgeingRow>[]>(
    () => [
      {
        key: 'invoice_no',
        header: 'Invoice',
        width: pixel(108),
        sortable: true,
        renderCell: item => (
          <Text weight="semibold" hasTabularNumbers>
            {item.invoice_no}
          </Text>
        ),
      },
      {
        key: 'customer_name',
        header: 'Customer',
        width: proportional(2),
        sortable: true,
        renderCell: item => (
          <VStack gap={0.5}>
            <Text weight="medium" maxLines={1}>
              {item.customer_name}
            </Text>
            <Text type="supporting" color="secondary" maxLines={1}>
              Due {item.due_date} · {item.source}
            </Text>
          </VStack>
        ),
      },
      {
        key: 'ageing_bucket',
        header: 'Bucket',
        width: pixel(160),
        renderCell: item => (
          <Token
            size="sm"
            color={
              item.days_overdue > 30
                ? 'red'
                : item.days_overdue > 0
                  ? 'yellow'
                  : 'blue'
            }
            label={item.ageing_bucket}
          />
        ),
      },
      {
        key: 'days_overdue',
        header: 'Overdue',
        width: pixel(96),
        align: 'end',
        sortable: true,
        renderCell: item => (
          <Text hasTabularNumbers>{item.days_overdue}d</Text>
        ),
      },
      {
        key: 'open_balance_strict',
        header: 'Open (Strict)',
        width: pixel(140),
        align: 'end',
        sortable: true,
        renderCell: item => (
          <Text hasTabularNumbers weight="semibold">
            {formatInr(item.open_balance_strict)}
          </Text>
        ),
      },
      {
        key: 'stop_supply_flag',
        header: 'Stop-Supply',
        width: pixel(175),
        renderCell: item => (
          <Token
            size="sm"
            color={item.stop_supply_flag.startsWith('YES') ? 'red' : 'gray'}
            label={item.stop_supply_flag}
          />
        ),
      },
    ],
    [],
  );

  const payrunColumns = useMemo<TableColumn<PayRunRow>[]>(
    () => [
      {
        key: 'bill_no',
        header: 'Bill',
        width: pixel(86),
        sortable: true,
        renderCell: item => (
          <Text weight="semibold" hasTabularNumbers>
            {item.bill_no}
          </Text>
        ),
      },
      {
        key: 'vendor_name',
        header: 'Vendor & Guardrail',
        width: proportional(2),
        sortable: true,
        renderCell: item => (
          <VStack gap={0.5}>
            <Text weight="medium" maxLines={1}>
              {item.vendor_name} ({item.vendor_invoice_no})
            </Text>
            <Text type="supporting" color="secondary" maxLines={1}>
              {item.payout_account_guardrail} · MSME: {item.msme_udyam}
            </Text>
          </VStack>
        ),
      },
      {
        key: 'gross_bill_amount',
        header: 'Gross Bill',
        width: pixel(135),
        align: 'end',
        sortable: true,
        renderCell: item => (
          <Text hasTabularNumbers color="secondary">
            {formatInr(item.gross_bill_amount)}
          </Text>
        ),
      },
      {
        key: 'recommended_friday_payout',
        header: 'Friday Payout',
        width: pixel(145),
        align: 'end',
        sortable: true,
        renderCell: item => (
          <Text hasTabularNumbers weight="semibold">
            {formatInr(item.recommended_friday_payout)}
          </Text>
        ),
      },
      {
        key: 'action_status',
        header: 'Decision',
        width: pixel(215),
        renderCell: item => (
          <Token
            size="sm"
            color={payActionTokenColor(item.action_status)}
            label={item.action_status}
          />
        ),
      },
      {
        key: 'inspect',
        header: 'Details',
        width: pixel(105),
        align: 'end',
        renderCell: item => (
          <Button
            label="Stage Info"
            size="sm"
            variant={
              item.bill_no === 'B-506' ? 'primary' : 'secondary'
            }
            onClick={() =>
              showToast({
                type: item.bill_no === 'B-506' ? 'error' : 'info',
                body: `${item.bill_no} (${item.vendor_name}): ${item.rationale}`,
                uniqueID: `bill-${item.bill_no}`,
              })
            }
          />
        ),
      },
    ],
    [showToast],
  );

  const auditColumns = useMemo<TableColumn<AuditRow>[]>(
    () => [
      {
        key: 'category',
        header: 'Category',
        width: pixel(190),
        renderCell: item => (
          <HStack gap={2} vAlign="center">
            <StatusDot
              variant={auditSeverityDot(item.severity)}
              label={item.severity}
            />
            <Text weight="semibold" maxLines={1}>
              {item.category}
            </Text>
          </HStack>
        ),
      },
      {
        key: 'reference',
        header: 'Reference',
        width: pixel(140),
        renderCell: item => <Text weight="medium">{item.reference}</Text>,
      },
      {
        key: 'detail',
        header: 'Audit Detail',
        width: proportional(3),
        renderCell: item => <Text>{item.detail}</Text>,
      },
    ],
    [],
  );

  const needsReviewCount = snapshot.kpis.match_counts.NEEDS_REVIEW;
  const activeAlertCount =
    needsReviewCount + snapshot.stop_supply_list.length + 1;

  const visibleRowCount =
    activeTab === 'reconciliation'
      ? filteredMatches.length
      : activeTab === 'ageing'
        ? filteredAgeing.length
        : activeTab === 'payrun'
          ? filteredPayrun.length
          : filteredAudit.length;

  const visibleTotalInr = useMemo(() => {
    if (activeTab === 'reconciliation') {
      return filteredMatches.reduce(
        (sum, r) => sum + Number(r.credit_amount || 0),
        0,
      );
    }
    if (activeTab === 'ageing') {
      return filteredAgeing.reduce(
        (sum, r) => sum + Number(r.open_balance_strict || 0),
        0,
      );
    }
    if (activeTab === 'payrun') {
      return filteredPayrun.reduce(
        (sum, r) => sum + Number(r.recommended_friday_payout || 0),
        0,
      );
    }
    return snapshot.kpis.nagpur_invoices_total;
  }, [activeTab, filteredMatches, filteredAgeing, filteredPayrun]);

  const handleExportActiveCsv = () => {
    if (activeTab === 'reconciliation') {
      downloadCsv('matches.csv', filteredMatches);
    } else if (activeTab === 'ageing') {
      downloadCsv('ageing.csv', filteredAgeing);
    } else if (activeTab === 'payrun') {
      downloadCsv('friday_payment_run.csv', filteredPayrun);
    } else {
      downloadCsv('audit_events.csv', filteredAudit);
    }
    showToast({
      body: `Exported ${visibleRowCount} rows from ${activeTab} view.`,
      uniqueID: 'export-csv',
    });
  };

  return (
    <Layout
      height="fill"
      header={
        <LayoutHeader padding={6} hasDivider>
          <HStack gap={4} vAlign="center" hAlign="between" wrap="wrap">
            <VStack gap={1}>
              <HStack gap={2} vAlign="center" wrap="wrap">
                <Heading level={1}>Saffron Valley Foods</Heading>
                <Badge label={activeAlertCount} variant="error" />
              </HStack>
              <HStack gap={2} vAlign="center" wrap="wrap">
                <StatusDot
                  variant="accent"
                  label="Strictly Read-Only"
                  isPulsing
                />
                <Text type="supporting" color="secondary">
                  Read-only decision support · As-of {snapshot.as_of_date} ·
                  Friday Run {snapshot.friday_run_date} · Northstar Floor{' '}
                  {formatInr(1000000)}
                </Text>
              </HStack>
            </VStack>

            <HStack gap={2} vAlign="center" wrap="wrap">
              <Button
                label={colorMode === 'light' ? 'Dark' : 'Light'}
                variant="secondary"
                icon={
                  <Icon
                    icon={colorMode === 'light' ? MoonIcon : SunIcon}
                    size="sm"
                  />
                }
                onClick={onToggleColorMode}
              />
              <Button
                label="Guardrails"
                variant="secondary"
                icon={<Icon icon={BellIcon} size="sm" />}
                endContent={<Badge label={activeAlertCount} variant="error" />}
                onClick={() => setShowRail(prev => !prev)}
              />
              <Button
                label="Export CSV"
                variant="primary"
                icon={<Icon icon={DownloadIcon} size="sm" />}
                endContent={<Badge label={visibleRowCount} variant="info" />}
                onClick={handleExportActiveCsv}
              />
            </HStack>
          </HStack>
        </LayoutHeader>
      }
      end={
        !isNarrow && showRail ? (
          <LayoutPanel width={380} hasDivider isScrollable>
            <TriageRail
              onInspectBec={() => {
                setActiveTab('payrun');
                setPayrunFilter('PAY');
                showToast({
                  type: 'error',
                  body: 'BEC BLOCK: Never pay A/c 9921 (accounts@sharma-packagng.in). Stage B-506 to verified old A/c 4410 only.',
                  uniqueID: 'bec-inspect',
                });
              }}
              onJumpToStopSupply={() => {
                setActiveTab('ageing');
                setAgeingFilter('STOP_SUPPLY');
              }}
            />
          </LayoutPanel>
        ) : undefined
      }
      content={
        <LayoutContent role="main" padding={6} isScrollable>
          <VStack gap={6}>
            {/* KPI Summary Row */}
            <Grid columns={{minWidth: 220, max: 4}} gap={4}>
              <KpiCard
                label="Northstar Closing (30-Nov)"
                value={formatInr(snapshot.kpis.northstar_closing_balance)}
                subtext={`Coastal: ${formatInr(snapshot.kpis.coastal_closing_balance)}`}
                status="success"
              />
              <KpiCard
                label="Friday Run (04-Dec)"
                value={formatInr(snapshot.kpis.friday_payment_run_total)}
                subtext="Includes B-506 strictly on Old A/c 4410"
                status="accent"
                countBadge={
                  PAYRUN_ROWS.filter(
                    r => Number(r.recommended_friday_payout) > 0,
                  ).length
                }
              />
              <KpiCard
                label="Post-Run Balance"
                value={formatInr(snapshot.kpis.northstar_post_run_balance)}
                subtext={`Buffer above ₹10L floor: +${formatInr(snapshot.kpis.northstar_buffer_above_floor)}`}
                status="success"
              />
              <KpiCard
                label="Nagpur Unposted PDFs"
                value={formatInr(snapshot.kpis.nagpur_invoices_total)}
                subtext={`Approved CNs: ${formatInr(snapshot.kpis.approved_credit_notes_total)}`}
                status="warning"
                countBadge={snapshot.kpis.nagpur_invoice_count}
              />
            </Grid>

            {/* Guardrail Banners */}
            <Banner
              status="error"
              title="BEC Security Guardrail Active — V02 Sharma Packaging (B-506, ₹1,64,000.00)"
              description="Bank change to A/c 9921 arrived from lookalike domain accounts@sharma-packagng.in (missing 'i'). Strictly block A/c 9921; stage B-506 as PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY after callback verification."
              endContent={
                <Button
                  label="Open Payment Run"
                  variant="secondary"
                  size="sm"
                  onClick={() => setActiveTab('payrun')}
                />
              }
            />

            {/* Primary Navigation Tabs with Astryx Badge Counts */}
            <TabList
              value={activeTab}
              onChange={val => setActiveTab(val as ActiveTab)}
              hasDivider
              role="tablist">
              <Tab
                value="reconciliation"
                label="Bank Reconciliation"
                endContent={
                  <Badge
                    label={MATCH_ROWS.length}
                    variant={needsReviewCount > 0 ? 'warning' : 'info'}
                  />
                }
              />
              <Tab
                value="ageing"
                label="AR Ageing & Stop-Supply"
                endContent={
                  <Badge label={AGEING_ROWS.length} variant="info" />
                }
              />
              <Tab
                value="payrun"
                label="Friday Payment Run"
                endContent={
                  <Badge label={PAYRUN_ROWS.length} variant="success" />
                }
              />
              <Tab
                value="audit"
                label="Audit & Nagpur PDFs"
                endContent={
                  <Badge label={AUDIT_ROWS.length} variant="neutral" />
                }
              />
            </TabList>

            {/* Toolbar: Scope Filter + Astryx Search Input + Reset Button */}
            <HStack gap={3} vAlign="center" hAlign="between" wrap="wrap">
              {activeTab === 'reconciliation' && (
                <SegmentedControl
                  label="Filter reconciliation status"
                  value={reconFilter}
                  onChange={setReconFilter}>
                  <SegmentedControlItem value="ALL" label="All" />
                  <SegmentedControlItem
                    value="AUTO_MATCHED"
                    label="Auto-Matched"
                  />
                  <SegmentedControlItem
                    value="NEEDS_REVIEW"
                    label="Needs Review"
                  />
                  <SegmentedControlItem value="EXCLUDED" label="Excluded" />
                </SegmentedControl>
              )}
              {activeTab === 'ageing' && (
                <SegmentedControl
                  label="Filter AR ageing"
                  value={ageingFilter}
                  onChange={setAgeingFilter}>
                  <SegmentedControlItem value="ALL" label="All Open" />
                  <SegmentedControlItem value="OVERDUE" label="Overdue" />
                  <SegmentedControlItem value="NOT_DUE" label="Not Due" />
                  <SegmentedControlItem
                    value="STOP_SUPPLY"
                    label="Stop-Supply"
                  />
                </SegmentedControl>
              )}
              {activeTab === 'payrun' && (
                <SegmentedControl
                  label="Filter payment run"
                  value={payrunFilter}
                  onChange={setPayrunFilter}>
                  <SegmentedControlItem value="ALL" label="All Bills" />
                  <SegmentedControlItem value="PAY" label="Pay Friday" />
                  <SegmentedControlItem
                    value="HOLD_EXCLUDE"
                    label="Hold / Exclude"
                  />
                </SegmentedControl>
              )}
              {activeTab === 'audit' && (
                <SegmentedControl
                  label="Filter audit events"
                  value={auditFilter}
                  onChange={setAuditFilter}>
                  <SegmentedControlItem value="ALL" label="All Events" />
                  <SegmentedControlItem
                    value="ALERTS"
                    label="Critical & Warning"
                  />
                </SegmentedControl>
              )}

              <HStack gap={2} vAlign="center" wrap="wrap">
                <VStack width={320}>
                  <TextInput
                    type="search"
                    label="Search finance records"
                    isLabelHidden
                    value={searchQuery}
                    onChange={setSearchQuery}
                    placeholder="Search ref, invoice, customer, vendor…"
                    startIcon={<Icon icon={SearchIcon} size="sm" />}
                    hasClear
                  />
                </VStack>
                <Button
                  label="Reset"
                  variant="ghost"
                  onClick={resetFilters}
                />
              </HStack>
            </HStack>

            {/* Active Data Table */}
            {visibleRowCount === 0 ? (
              <EmptyState
                title="No matching records"
                description="Try clearing your search term or switching the status filter."
                actions={
                  <Button
                    label="Clear filters"
                    variant="primary"
                    onClick={resetFilters}
                  />
                }
              />
            ) : (
              <VStack gap={4}>
                {activeTab === 'reconciliation' && (
                  <Table<MatchRow>
                    data={sortedMatches}
                    columns={matchColumns}
                    idKey="ref_no"
                    density="balanced"
                    dividers="rows"
                    isStriped
                    hasHover
                    textOverflow="truncate"
                    plugins={{sort: matchSortPlugin}}
                  />
                )}
                {activeTab === 'ageing' && (
                  <Table<AgeingRow>
                    data={sortedAgeing}
                    columns={ageingColumns}
                    idKey="invoice_no"
                    density="balanced"
                    dividers="rows"
                    isStriped
                    hasHover
                    textOverflow="truncate"
                    plugins={{sort: ageingSortPlugin}}
                  />
                )}
                {activeTab === 'payrun' && (
                  <Table<PayRunRow>
                    data={sortedPayrun}
                    columns={payrunColumns}
                    idKey="bill_no"
                    density="balanced"
                    dividers="rows"
                    isStriped
                    hasHover
                    textOverflow="truncate"
                    plugins={{sort: paySortPlugin}}
                  />
                )}
                {activeTab === 'audit' && (
                  <Table<AuditRow>
                    data={filteredAudit}
                    columns={auditColumns}
                    idKey={item => `${item.category}-${item.reference}`}
                    density="balanced"
                    dividers="rows"
                    isStriped
                    hasHover
                    textOverflow="wrap"
                  />
                )}

                <Divider />
                <HStack gap={4} vAlign="center" hAlign="between" wrap="wrap">
                  <HStack gap={2} vAlign="center">
                    <Text type="supporting" color="secondary">
                      Visible rows:
                    </Text>
                    <Badge label={visibleRowCount} variant="neutral" />
                  </HStack>
                  <StackItem size="static">
                    <HStack gap={2} vAlign="center">
                      <Text type="supporting" color="secondary">
                        Visible total:
                      </Text>
                      <Text weight="semibold" hasTabularNumbers>
                        {formatInr(visibleTotalInr)}
                      </Text>
                    </HStack>
                  </StackItem>
                </HStack>
              </VStack>
            )}

            {/* Narrow-screen fallback for Guardrails */}
            {isNarrow && showRail && (
              <Card padding={2}>
                <TriageRail
                  onInspectBec={() => {
                    setActiveTab('payrun');
                    setPayrunFilter('PAY');
                  }}
                  onJumpToStopSupply={() => {
                    setActiveTab('ageing');
                    setAgeingFilter('STOP_SUPPLY');
                  }}
                />
              </Card>
            )}
          </VStack>
        </LayoutContent>
      }
    />
  );
}
