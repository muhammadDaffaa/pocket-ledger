// Dev-only screenshot harness (V2.3 Phase 2). Playwright is a
// devDependency; nothing here ships in the Mini App bundle.
// Serves the built dist via `vite preview` (started by caller) and
// intercepts every /api/miniapp/* call with TEST dummy data, so a
// screenshot can never contain production data. The TEST badge and
// dummy account names are asserted before any shot is taken.
// Usage: node scripts/screenshots.mjs <outDir> <prefix> [baseUrl]
import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'

const outDir = process.argv[2] ?? 'screenshots'
const prefix = process.argv[3] ?? 'shot'
const base = process.argv[4] ?? 'http://127.0.0.1:4173/miniapp/'
await mkdir(outDir, { recursive: true })

const period = { id: 1, start_date: '2026-12-25', end_date: '2027-01-24', overall_limit: 9000000, is_current: true }
const budget = {
  period,
  parents: [
    { id: 11, name: 'Core Living TEST', ceiling: 3000000, actual: 1234567, expense_actual: 1234567, allocation_actual: 0, remaining: 1765433, utilization: 41.2, allocated: 3000000, unallocated: 0,
      children: [{ id: 111, name: 'Groceries TEST', allocated: 1500000, actual: 765432 }, { id: 112, name: 'Transport TEST', allocated: 1500000, actual: 469135 }] },
    { id: 12, name: 'Baby Needs TEST', ceiling: 1000000, actual: 456789, expense_actual: 456789, allocation_actual: 0, remaining: 543211, utilization: 45.7, allocated: 1000000, unallocated: 0,
      children: [{ id: 121, name: 'Milk TEST', allocated: 1000000, actual: 456789 }] },
    { id: 13, name: 'Financial Allocation TEST Long Name', ceiling: 2500000, actual: 900000, expense_actual: 0, allocation_actual: 900000, remaining: 1600000, utilization: 36, allocated: 2500000, unallocated: 0, children: [] },
    { id: 14, name: 'Transport TEST', ceiling: 800000, actual: 300000, expense_actual: 300000, allocation_actual: 0, remaining: 500000, utilization: 37.5, allocated: 800000, unallocated: 0, children: [] },
    { id: 15, name: 'Health TEST', ceiling: 600000, actual: 100000, expense_actual: 100000, allocation_actual: 0, remaining: 500000, utilization: 16.7, allocated: 600000, unallocated: 0, children: [] },
    { id: 16, name: 'Charity TEST', ceiling: 400000, actual: 50000, expense_actual: 50000, allocation_actual: 0, remaining: 350000, utilization: 12.5, allocated: 400000, unallocated: 0, children: [] },
    { id: 17, name: 'Lifestyle TEST', ceiling: 0, actual: 210000, expense_actual: 210000, allocation_actual: 0, remaining: 0, utilization: null, allocated: 0, unallocated: 0, children: [] },
  ],
}
const recent = [
  { id: 1, tx_type: 'EXPENSE', tx_date: '2026-12-28', description: 'Groceries TEST dummy', category_id: 111, items: [{ category_id: 111, category: 'Groceries TEST', amount: 123456 }], movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -123456 }] },
  { id: 2, tx_type: 'INCOME', tx_date: '2026-12-27', description: 'Salary TEST dummy', category_id: null, movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 11111111 }] },
  { id: 3, tx_type: 'EXPENSE', tx_date: '2026-12-26', description: 'Coffee TEST dummy', category_id: 111, items: [{ category_id: 111, category: 'Food TEST', amount: 34567 }], movements: [{ account_id: 3, account: 'Cash TEST', balance_delta: -34567 }] },
]
const summary = {
  environment: 'test', user: { first_name: 'TEST Dummy' },
  position: {
    available_balance: 4567890, tracked_assets: 5567890,
    tracked_liabilities: 1234567, tracked_net_worth: 4333323,
    asset_accounts: [
      { account_id: 1, name: 'Bank TEST', subtype: 'SAVINGS', balance_as_of: 3456789, currency: 'IDR', active: true },
      { account_id: 3, name: 'Cash TEST', subtype: 'CASH', balance_as_of: 1111101, currency: 'IDR', active: true },
      { account_id: 4, name: 'Reserved TEST', subtype: 'SAVINGS', balance_as_of: 1000000, currency: 'IDR', reserved: true, active: true },
    ],
    liability_accounts: [
      { account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD', balance_as_of: 1234567, currency: 'IDR', active: true, credit_limit: 7000000, utilization_pct: 17.6, available_limit: 5765433 },
    ],
    fx_estimate: null,
  },
  budget, budgets: [budget],
  budget_periods: [{ ...period, tx_count: 3 }],
  budget_planning: { has_active: true, future_count: 0, max_future: 1, can_create_next: true, next_start_date: '2027-01-25', next_end_date: '2027-02-24', active_start_date: period.start_date, active_end_date: period.end_date },
  budget_config: { cycle_type: 'payday', payday_anchor: 25 },
  goals: [{ id: 21, name: 'Education TEST', target_amount: 50000000, current_saved: 1234567, current_amount: 1234567, progress_percent: 2.5, account_id: 4, account_name: 'Reserved TEST' }],
  monthly: [
    { label: 'Oct 2026', income: 11111111, expense: 6543210, surplus: 4567901 },
    { label: 'Nov 2026', income: 11111111, expense: 7654321, surplus: 3456790 },
    { label: 'Dec 2026', income: 11111111, expense: 5432109, surplus: 5679002, is_partial: true },
  ],
  reimbursement: { label: 'Wife reimbursement TEST', amount: 300000, claim_count: 1 },
  debt_health: {
    cc_owed: 1234567, other_debt: 11556000, total_debt: 13090667,
    wife_reimburse_owed: 300000, wife_reimburse_claim_count: 1,
    monthly_income: 11111111, income_period: '25 Dec 2026 - 24 Jan 2027',
    income_is_current_cycle: true,
    fixed_debt_service: 3210000, cc_debt_service: 123457,
    cc_service_basis: 'estimate_10pct', monthly_debt_service: 3333457,
    debt_service_ratio_pct: 30.0, dsr_status: 'watch',
    total_debt_income_multiple: 1.2, multiple_status: 'light',
    debt_items: [
      { account_id: 5, name: 'Car Installment TEST Long Name', subtype: 'LOAN',
        owed: 11556000, share_pct: 88.3, credit_limit: null,
        utilization_pct: null, available_limit: null,
        recorded_principal: 15408000, paid_recorded: 3852000,
        remaining_pct: 75.0,
        installment: { amount: 3210000, due_day: 5, remaining_count: 4,
          window_total: null, next_due: '2027-01-05' } },
      { account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD',
        owed: 1234567, share_pct: 9.4, credit_limit: 7000000,
        utilization_pct: 17.6, available_limit: 5765433,
        recorded_principal: null, paid_recorded: null,
        remaining_pct: null, installment: null },
      { account_id: null, name: 'Reimburse istri', subtype: 'WIFE_REIMBURSE',
        owed: 300000, share_pct: 2.3, credit_limit: null,
        utilization_pct: null, available_limit: null,
        recorded_principal: 500000, paid_recorded: 200000,
        remaining_pct: 60.0, installment: null },
    ],
  },
  dividend: {
    year: 2026, received_ytd_idr: 1250000, expected_total_idr: 750000,
    target_idr: 2000000, target_percent: 63, estimate_monthly_idr: 166667,
    estimate_inputs: { received_ytd_idr: 1250000, expected_total_idr: 750000, months: 12 },
    yield_status: 'MISSING', received_count: 3,
    next: [{ id: 9, ticker: 'TEST', amount_idr: 750000, cum_date: '2027-01-10', pay_date: '2027-01-24', status: 'EXPECTED' }],
    journey: { total_received_idr: 1250000, received_count: 5, months_active: 3,
      monthly: [
        { month: '2026-10', amount_idr: 300000, cumulative_idr: 300000,
          segments: [{ ticker: 'TESTA', amount_idr: 200000 }, { ticker: 'TESTB', amount_idr: 100000 }] },
        { month: '2026-11', amount_idr: 400000, cumulative_idr: 700000,
          segments: [{ ticker: 'TESTA', amount_idr: 150000 }, { ticker: 'TESTC', amount_idr: 250000 }] },
        { month: '2026-12', amount_idr: 550000, cumulative_idr: 1250000,
          segments: [{ ticker: 'TESTB', amount_idr: 350000 }, { ticker: 'TESTC', amount_idr: 200000 }] },
      ],
      tickers: [
        { ticker: 'TESTC', total_idr: 450000 },
        { ticker: 'TESTB', total_idr: 450000 },
        { ticker: 'TESTA', total_idr: 350000 },
      ],
      first_received: { date: '2026-10-15', ticker: 'TEST', amount_idr: 300000 },
      best_month: { month: '2026-12', amount_idr: 550000 } },
    next_dividend: { id: 9, ticker: 'TEST', amount_idr: 750000,
      cum_date: '2027-01-10', pay_date: '2027-01-24',
      received_date: null, note: null, status: 'EXPECTED',
      days_until_cum: 12, days_until_pay: 26, overdue: false },
    calendar: { undated_expected_count: 0,
      months: [
        { month: '2026-12', expected_idr: 0, expected_count: 0,
          received_idr: 550000, received_count: 2, expected: [],
          received: [{ id: 5, ticker: 'TESTB', amount_idr: 350000,
            status: 'RECEIVED', cum_date: null, pay_date: null,
            received_date: '2026-12-10', note: null }] },
        { month: '2027-01', expected_idr: 750000, expected_count: 1,
          received_idr: 0, received_count: 0, received: [],
          expected: [{ id: 9, ticker: 'TEST', amount_idr: 750000,
            status: 'EXPECTED', cum_date: '2027-01-10',
            pay_date: '2027-01-24', received_date: null,
            note: null }] },
      ],
      projection: { status: 'ESTIMATE',
        basis: 'Announced EXPECTED dividends with a pay date in '
          + 'the next 12 months, spread over 12 months. '
          + 'Not received, not a promise.',
        next_12m_expected_idr: 750000, announced_count: 1,
        monthly_idr: 62500 } },
    savings: { items: [
      { name: 'Stocks TEST', label: 'IDX TEST', currency: 'IDR', balance: 3600000 },
      { name: 'RDPU TEST', label: 'RDPU TEST', currency: 'IDR', balance: 1800000 },
      { name: 'RDN TEST', label: 'settlement TEST', currency: 'IDR', balance: 600000 },
    ], totals: {}, count: 3 },
    holdings: { count: 1, groups: [{ currency: 'IDR',
      priced_cost_basis: 1000000, priced_market_value: 1200000,
      growth: 200000, growth_percent: 20, dividend_received: 50000,
      priced_dividend_received: 50000, total_return: 250000,
      total_return_percent: 25, missing_dividend_count: 0,
      snapshot_date: '2026-12-23', unpriced_cost_basis: 0,
      missing_price_count: 0,
      items: [{ ticker: 'TESTA', market: 'IDX', currency: 'IDR',
        quantity: 1000, avg_cost: 1000, cost_basis: 1000000,
        last_price: 1200, price_date: '2026-12-23',
        market_value: 1200000, growth: 200000, growth_percent: 20,
        dividend_received: 50000,
        dividend_yield_on_cost_percent: 5, total_return: 250000,
        total_return_percent: 25, allocation_percent: 100,
        source_note: 'TEST dummy snapshot' }] }] },
  },
  recurring: {
    period_start: '2026-12-25', period_end: '2027-01-24',
    today: '2026-12-30', total_period: 900000, total_remaining: 600000,
    remaining_count: 2, items: [], remaining_items: [], days: [],
    global_next_due: null, overdue: [],
    bill_statuses: [
      { obligation_id: 31, name: 'Internet TEST', date: '2027-01-03',
        amount: 300000, paid_amount: 0, actual_paid_amount: 0,
        savings_amount: 0, remaining_amount: 300000,
        payment_status: 'unpaid', status: 'upcoming', overdue: false,
        days_late: 0, category_id: 11, account_id: null,
        pay_type: 'EXPENSE', paid_date: null, paid_early_days: 0,
        next_due_date: null },
      { obligation_id: 32, name: 'Electricity TEST', date: '2027-01-05',
        amount: 500000, paid_amount: 488660, actual_paid_amount: 488660,
        savings_amount: 11340, remaining_amount: 0,
        payment_status: 'paid', status: 'upcoming', overdue: false,
        days_late: 0, category_id: 11, account_id: null,
        pay_type: 'EXPENSE', paid_date: '2026-12-28',
        paid_early_days: 8, next_due_date: '2027-02-05' },
      { obligation_id: 33, name: 'Water TEST', date: '2026-12-28',
        amount: 100000, paid_amount: 0, actual_paid_amount: 0,
        savings_amount: 0, remaining_amount: 100000,
        payment_status: 'unpaid', status: 'past', overdue: true,
        days_late: 2, category_id: 11, account_id: null,
        pay_type: 'EXPENSE', paid_date: null, paid_early_days: 0,
        next_due_date: null },
    ],
  },
  recent, recent_total: 3,
}
const formData = {
  environment: 'test', writes_enabled: true, budget_period_id: 1,
  budget_periods: [period],
  categories: [
    { id: 11, name: 'Core Living TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 111, name: 'Groceries TEST', tx_type: 'EXPENSE', parent_category_id: 11, active: true },
    { id: 112, name: 'Transport TEST', tx_type: 'EXPENSE', parent_category_id: 11, active: true },
    { id: 13, name: 'Salary TEST', tx_type: 'INCOME', parent_category_id: null, active: true },
    { id: 21, name: 'Food TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 22, name: 'Transport TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 23, name: 'Shopping TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 24, name: 'Bills TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 25, name: 'Health TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 26, name: 'Education TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 27, name: 'Entertainment TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 28, name: 'Baby Needs TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
  ],
}

const expenseCats = [
  { category_id: 11, name: 'Core Living TEST', total: 36000000 },
  { category_id: 13, name: 'Financial Allocation TEST Long Name', total: 18000000 },
  { category_id: 12, name: 'Baby Needs TEST', total: 9000000 },
  { category_id: 14, name: 'Transport TEST', total: 6000000 },
  { category_id: 15, name: 'Health TEST', total: 3000000 },
  { category_id: null, name: 'Other', total: 2400000 },
]
const expenseByCategory = (mode) => {
  const buckets = mode === 'cycle'
    ? [
        { key: 'cycle-2', month: 'cycle-2', label: '25 Nov 2026 \u2013 24 Dec 2026', short_label: '25 Nov', budget_period_id: 2, period_start: '2026-11-25', period_end: '2026-12-24', is_partial: false },
        { key: 'cycle-1', month: 'cycle-1', label: '25 Dec 2026 \u2013 24 Jan 2027', short_label: '25 Dec', budget_period_id: 1, period_start: '2026-12-25', period_end: '2027-01-24', is_partial: true },
      ]
    : Array.from({ length: 12 }, (_, i) => {
        const d = new Date(2026, i, 1)
        return {
          key: `2026-${String(i + 1).padStart(2, '0')}`,
          month: `2026-${String(i + 1).padStart(2, '0')}`,
          label: d.toLocaleDateString('en-GB', { month: 'short', year: 'numeric' }),
          short_label: d.toLocaleDateString('en-GB', { month: 'short' }),
          budget_period_id: null,
          period_start: `2026-${String(i + 1).padStart(2, '0')}-01`,
          period_end: `2026-${String(i + 1).padStart(2, '0')}-28`,
          is_partial: i === 11,
        }
      })
  const withSegments = buckets.map((b, i) => {
    const scale = mode === 'cycle' ? (i === 0 ? 0 : 0.9) : 0.6 + (i % 5) * 0.18
    const segments = expenseCats.map((c) => ({
      category_id: c.category_id, name: c.name,
      amount: Math.round((c.total / 12) * scale),
    }))
    return { ...b, total: segments.reduce((a, x) => a + x.amount, 0), segments }
  })
  const total = withSegments.reduce((a, b) => a + b.total, 0)
  const active = withSegments.filter((b) => b.total > 0).length
  return {
    as_of: '2026-12-29', mode, months: 12, cycles: 6,
    bucket_count: withSegments.length, active_buckets: active,
    avg_per_active_bucket: active ? Math.round(total / active) : 0,
    total,
    categories: expenseCats.map((c) => ({
      ...c,
      total: withSegments.reduce((a, b) => a + (b.segments
        .find((seg) => seg.name === c.name)?.amount ?? 0), 0),
    })),
    buckets: withSegments,
  }
}
const accountTrend = (url) => {
  const cycles = url.includes('range=cycles')
  const accountId = /account_id=(\d+)/.exec(url)?.[1]
  const selected = accountId
    ? { id: Number(accountId), name: accountId === '7' ? 'USD TEST' : 'Bank TEST', kind: 'ASSET', currency: accountId === '7' ? 'USD' : 'IDR' }
    : null
  const days = cycles ? 2 : 30
  const buckets = Array.from({ length: days }, (_, i) => {
    const seeding = cycles ? i === 0 : i === 16
    const available = 2000000 + i * 90000 + (seeding || i > 16 ? 1500000 : 0)
    return {
      key: cycles ? `cycle-${i + 1}` : `2026-12-${String(i + 1).padStart(2, '0')}`,
      label: cycles
        ? (i === 0 ? '25 Nov 2026 \u2013 24 Dec 2026' : '25 Dec 2026 \u2013 24 Jan 2027')
        : `${i + 1} Dec 2026`,
      short_label: cycles ? (i === 0 ? '25 Nov' : '25 Dec') : `${i + 1} Dec`,
      period_start: '2026-12-01', period_end: '2026-12-29',
      snapshot_date: '2026-12-29', budget_period_id: cycles ? i + 1 : null,
      is_partial: i === days - 1,
      available, total_assets: available + 1700000,
      debt: 4200000 - i * 40000,
      account_balance: selected
        ? (selected.currency === 'USD' ? 5000 : available - 500000)
        : null,
      balance_corrections: seeding ? 9 : 0,
    }
  })
  return {
    as_of: '2026-12-29', range: cycles ? 'cycles' : '30d',
    accounts: [
      { id: 1, name: 'Bank TEST', kind: 'ASSET', subtype: 'BANK', currency: 'IDR', reserved: false, included_in_idr_totals: true },
      { id: 7, name: 'USD TEST', kind: 'ASSET', subtype: 'BROKERAGE', currency: 'USD', reserved: true, included_in_idr_totals: false },
      { id: 2, name: 'CC TEST', kind: 'LIABILITY', subtype: 'CREDIT_CARD', currency: 'IDR', reserved: false, included_in_idr_totals: true },
    ],
    selected_account: selected,
    excluded_currencies: [{ currency: 'USD', account_count: 1 }],
    buckets,
  }
}
const browser = await chromium.launch()
const widths = (process.argv[5] ?? '320,360,390').split(',').map(Number)
const theme = process.argv[6] ?? 'light'
let overflowFails = 0
for (const width of widths) {
  const page = await browser.newPage({ viewport: { width, height: 844 }, deviceScaleFactor: 2, hasTouch: true })
  await page.addInitScript((t) => {
    window.Telegram = { WebApp: { colorScheme: t, themeParams: {}, initData: 'dummy-test-init-data', ready() {}, expand() {} } }
    localStorage.setItem('pl-theme', t)
  }, theme)
  await page.route('https://telegram.org/**', (r) => r.abort())
  await page.route('**/api/miniapp/**', async (route) => {
    const url = route.request().url()
    const json = (body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (url.includes('/insights/expense-by-category')) return json(expenseByCategory(url.includes('mode=month') ? 'month' : 'cycle'))
    if (url.includes('/insights/account-trend')) return json(accountTrend(url))
    if (url.includes('/insights/period-comparison')) return json({ as_of: '2026-12-30', has_current: true, has_previous: true, periods: [
      { budget_period_id: 2, label: '25 Nov TEST', short_label: '25 Nov', period_start: '2026-11-25', period_end: '2026-12-24', is_current: false, is_partial: false, income: 11111111, expense: 7654321, net: 3456790 },
      { budget_period_id: 1, label: '25 Dec TEST', short_label: '25 Dec', period_start: '2026-12-25', period_end: '2027-01-24', is_current: true, is_partial: true, income: 11111111, expense: 2141356, net: 8969755 } ],
      comparison: { day_n: 6, current_period_id: 1, current_start: '2026-12-25', current_end: '2027-01-24', current_expense: 2141356, previous_period_id: 2, previous_start: '2026-11-25', previous_window_end: '2026-11-30', previous_expense: 2500000, delta: -358644, delta_pct: -14.3, categories: [] } })
    if (url.includes('/insights/account-breakdown')) return json({ budget_period_id: 1, period_start: '2026-12-25', period_end: '2027-01-24', total: 2141356, items: [
      { account_id: 1, name: 'Bank TEST', amount: 1800000 }, { account_id: 3, name: 'Cash TEST', amount: 341356 } ] })
    if (url.includes('/insights/custom-range')) return json({ start: '2026-12-01', end: '2026-12-30', income: 11111111, expense: 2141356, net: 8969755, segments: expenseCats.map((c) => ({ category_id: c.category_id, name: c.name, amount: Math.round(c.total / 12) })), accounts: [{ account_id: 1, name: 'Bank TEST', amount: 1800000 }], available: 4567890, total_assets: 5567890, debt: 1234567 })
    if (url.includes('/insights/cashflow')) return json({ buckets: Array.from({ length: 30 }, (_, i) => {
      const d = new Date(Date.UTC(2026, 11, 1 + i))
      const iso = d.toISOString().slice(0, 10)
      const income = iso === '2026-12-27' ? 11111111 : 0
      const expense = iso >= '2026-12-25' ? [420000, 380000, 510000, 290000, 340000, 201356][i - 24] ?? 0 : 120000
      return { label: iso, period_start: iso, income, expense, net: income - expense, is_partial: i === 29 }
    }) })
    if (url.includes('/summary')) return json(summary)
    if (url.includes('/form-data')) return json(formData)
    if (url.includes('/transactions/history')) return json({ items: recent, total: 3, page: 1, page_size: 5, pages: 1 })
    if (url.includes('/reimbursement')) return json({ claims: [] })
    return json({})
  })
  await page.goto(base, { waitUntil: 'networkidle' })
  await page.getByText('TEST', { exact: false }).first().waitFor()
  const badge = await page.locator('.pl-environment').innerText()
  if (!badge.includes('TEST')) throw new Error(`badge bukan TEST: ${badge}`)
  const bodyText = await page.locator('body').innerText()
  if (!bodyText.includes('TEST')) throw new Error('data dummy TEST tidak tampil')
  const font = await page.evaluate(() => getComputedStyle(document.body).fontFamily)
  console.log(`${width}px ${theme} badge=${badge.trim()} bodyFont=${font}`)
  const shot = async (name) => {
    await page.waitForTimeout(950)
    const ov = await page.evaluate(() => {
      const de = document.documentElement
      const bad = [...document.querySelectorAll('body *')]
        .filter((el) => !el.closest('.pl-ins-tablewrap'))
        .filter((el) => { const r = el.getBoundingClientRect()
          return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1) })
        .slice(0, 5).map((el) => { const r = el.getBoundingClientRect(); return `${el.tagName}.${el.className} [${Math.round(r.left)}..${Math.round(r.right)}] ${(el.textContent ?? '').slice(0, 60)}` })
      return { scrollW: de.scrollWidth, innerW: innerWidth, bad }
    })
    const ok = ov.scrollW <= ov.innerW + 1 && ov.bad.length === 0
    if (!ok) overflowFails++
    console.log(`  ${prefix}-${name}-${width}.png overflow=${ok ? 'OK' : JSON.stringify(ov)}`)
    await page.screenshot({ path: `${outDir}/${prefix}-${name}-${width}.png` })
  }
  await shot('home')
  // Weekly tooltip: tap W1 (mobile path), assert exact range +
  // amounts, screenshot, tap again to close.
  const w1 = page.getByRole('button', { name: /^W1, 25 Dec 2026/ })
  await w1.scrollIntoViewIfNeeded()
  await w1.tap()
  const tip = page.getByRole('tooltip')
  await tip.waitFor()
  const tipText = await tip.innerText()
  if (!tipText.includes('25 Dec 2026') || !tipText.includes('Income')
      || !tipText.includes('Expense')) {
    throw new Error(`tooltip tidak lengkap: ${tipText}`)
  }
  console.log(`  tooltip ${theme}: ${tipText.replace(/\n/g, ' | ')}`)
  await shot('home-tooltip')
  await w1.tap()
  // Contrast audit: hero/muted computed colours per theme.
  const colors = await page.evaluate(() => {
    const pick = (sel) => {
      const el = document.querySelector(sel)
      return el ? getComputedStyle(el).color : 'MISSING'
    }
    return {
      heroLabel: pick('.v3-hero small'),
      heroBig: pick('.v3-hero .v3-big'),
      muted: pick('.qw-flow-legend small'),
      tabInactive: pick('.pl-tabbar button:not(.on)'),
    }
  })
  console.log(`  colors ${theme}: ${JSON.stringify(colors)}`)
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await shot('home-accounts')
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.getByRole('button', { name: 'See details' }).first().click()
  await page.getByRole('heading', { name: 'Analytics' }).waitFor()
  await shot('analytics')
  // Bars + trendline overlay present; tap W1 (selected state)
  // and assert NO selected-column box (Alex 30 Dec 2026):
  // computed outline/box-shadow/border/background all empty.
  const trendLines = await page.locator(
    '[data-trend-line] polyline').count()
  console.log(`  trendline polylines=${trendLines}`)
  if (trendLines < 2) throw new Error('trendline overlay missing')
  const aw1 = page.getByRole('button', { name: /^W1, 25 Dec 2026/ })
  await aw1.scrollIntoViewIfNeeded()
  await aw1.tap()
  await page.getByRole('tooltip').first().waitFor()
  const box = await aw1.evaluate((el) => {
    const cs = getComputedStyle(el)
    return { outline: cs.outlineStyle, shadow: cs.boxShadow,
      border: cs.borderTopWidth, bg: cs.backgroundColor,
      expanded: el.getAttribute('aria-expanded') }
  })
  console.log(`  W1 selected computed=${JSON.stringify(box)}`)
  if (box.expanded !== 'true' || box.outline !== 'none'
      || box.shadow !== 'none' || box.border !== '0px'
      || !/rgba\(0, 0, 0, 0\)|transparent/.test(box.bg)) {
    throw new Error(`selected column box still visible: ${JSON.stringify(box)}`)
  }
  await shot('analytics-selected')
  await aw1.tap()
  await page.evaluate(() => window.scrollBy(0, 700))
  await shot('analytics-burn')
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.getByRole('button', { name: /Back/ }).first().click()
  await page.getByRole('button', { name: /^Transactions$/ }).click()
  await shot('transactions')
  await page.getByRole('button', { name: 'Add transaction' }).click()
  await shot('add')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: /^Budget$/ }).click()
  await shot('budget')
  await page.getByRole('tab', { name: 'Debt & goals' }).click()
  await shot('budget-debt-goals')
  await page.getByRole('button', { name: /^Perjalanan$/ }).click()
  await page.getByRole('heading', { name: /Perjalanan/ }).waitFor()
  await shot('perjalanan')
  await page.evaluate(() => window.scrollBy(0, 700))
  await shot('perjalanan-2')
  await page.getByRole('button', { name: 'Accounts and settings' }).click()
  await shot('accounts-settings')
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await page.getByRole('button', { name: /Settings/ }).last().click()
  await shot('settings')
  await page.evaluate(() => window.scrollBy(0, 800))
  await shot('settings-2')
  await page.getByRole('button', { name: /^Budget$/ }).click()
  await page.getByRole('button', { name: /Set up budget/ }).click()
  await shot('budget-categories')
  await page.evaluate(() => window.scrollBy(0, 800))
  await shot('budget-categories-2')
  await page.getByRole('button', { name: /Categories ·/ }).click()
  await page.evaluate(() => window.scrollBy(0, 400))
  await shot('budget-categories-open')
  await page.evaluate(() => window.scrollBy(0, 900))
  await shot('budget-categories-open-2')
  await page.getByRole('button', { name: /^Perjalanan$/ }).click()
  await page.locator('summary', { hasText: 'Per-stock detail' }).click()
  await page.locator('summary', { hasText: 'Portfolio composition' }).click()
  await page.evaluate(() => {
    document.querySelector('.j3-holding')
      ?.scrollIntoView({ block: 'center' }) })
  await shot('perjalanan-holdings')
  await page.close()
}
await browser.close()
console.log(`done overflowFails=${overflowFails}`)
if (overflowFails) process.exit(1)
