// Dev-only UI v2 screenshot harness (Fase 3-5). Dummy TEST data only,
// intercepted /api/miniapp/*; TEST badge asserted before any shot.
// Usage: node scripts/screenshots-v2.mjs <outDir> <prefix> [baseUrl]
// Env: PL_SHOT_THEME=light|dark PL_SHOT_VARIANT=normal|empty|long
//      PL_SHOT_WIDTH=390
import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'

const outDir = process.argv[2] ?? 'screenshots-v2'
const prefix = process.argv[3] ?? 'v2'
const base = process.argv[4] ?? 'http://127.0.0.1:4173/miniapp/'
const theme = process.env.PL_SHOT_THEME ?? 'light'
const variant = process.env.PL_SHOT_VARIANT ?? 'normal'
const width = Number(process.env.PL_SHOT_WIDTH ?? 390)
await mkdir(outDir, { recursive: true })

const long = variant === 'long'
const empty = variant === 'empty'
const period = { id: 1, start_date: '2026-12-25', end_date: '2027-01-24', overall_limit: 9000000, is_current: true }
const budget = {
  period,
  parents: empty ? [] : [
    { id: 11, name: long ? 'Core Living TEST With A Very Long Category Name' : 'Core Living TEST', ceiling: 3000000, actual: long ? 3456789012 : 1234567, expense_actual: 1234567, allocation_actual: 0, remaining: long ? -3453789012 : 1765433, utilization: long ? 115226 : 41.2, allocated: 3000000, unallocated: 0,
      children: [{ id: 111, name: 'Groceries TEST', allocated: 1500000, actual: 765432 }] },
    { id: 12, name: 'Baby Needs TEST', ceiling: 0, actual: 456789, expense_actual: 456789, allocation_actual: 0, remaining: 0, utilization: null, allocated: 0, unallocated: 0, children: [] },
  ],
}
const recent = empty ? [] : [
  { id: 1, tx_type: 'EXPENSE', tx_date: '2026-12-29', description: long ? 'Groceries TEST dummy with an extremely long transaction title that must clamp to two lines maximum in the list' : 'Groceries TEST dummy', category_id: 111, items: [{ category_id: 111, category: 'Groceries TEST', amount: 123456 }], movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -123456 }] },
  { id: 2, tx_type: 'INCOME', tx_date: '2026-12-29', description: 'Salary TEST dummy', category_id: 13, items: [{ category_id: 13, category: 'Salary TEST', amount: 11111111 }], movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 11111111 }] },
  { id: 3, tx_type: 'EXPENSE', tx_date: '2026-12-28', description: 'Coffee TEST dummy', category_id: 111, items: [{ category_id: 111, category: 'Groceries TEST', amount: 34567 }], movements: [{ account_id: 3, account: 'Cash TEST', balance_delta: -34567 }] },
  { id: 4, tx_type: 'TRANSFER', tx_date: '2026-12-28', description: 'Move TEST dummy', category_id: null, items: [], movements: [
    { account_id: 1, account: 'Bank TEST', balance_delta: -500000 },
    { account_id: 3, account: 'Cash TEST', balance_delta: 500000 }] },
]
const summary = {
  environment: 'test', user: { first_name: 'TEST Dummy' },
  position: {
    available_balance: empty ? 0 : long ? -123456789012 : 4567890,
    tracked_assets: empty ? 0 : 5567890,
    tracked_liabilities: empty ? 0 : 1234567,
    tracked_net_worth: empty ? 0 : long ? -123456789012 : 4333323,
    asset_accounts: empty ? [] : [
      { account_id: 1, name: long ? 'Bank TEST With A Very Long Account Name' : 'Bank TEST', subtype: 'SAVINGS', balance_as_of: long ? -123456789012 : 3456789, currency: 'IDR', active: true },
      { account_id: 3, name: 'Cash TEST', subtype: 'CASH', balance_as_of: 1111101, currency: 'IDR', active: true },
      { account_id: 4, name: 'Reserved TEST', subtype: 'SAVINGS', balance_as_of: 1000000, currency: 'IDR', reserved: true, active: true },
      { account_id: 7, name: 'USD TEST', subtype: 'BROKERAGE', balance_as_of: 12345, currency: 'USD', active: true },
    ],
    liability_accounts: empty ? [] : [
      { account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD', balance_as_of: 1234567, currency: 'IDR', active: true, credit_limit: 7000000, utilization_pct: 17.6, available_limit: 5765433 },
      { account_id: 5, name: 'Car Loan TEST', subtype: 'LOAN', balance_as_of: 11556000, currency: 'IDR', active: true },
    ],
    fx_estimate: null,
  },
  budget: empty ? null : budget, budgets: empty ? [] : [budget],
  budget_periods: empty ? [] : [{ ...period, tx_count: 3 }],
  budget_planning: { has_active: !empty, future_count: 0, max_future: 1, can_create_next: !empty, next_start_date: '2027-01-25', next_end_date: '2027-02-24', active_start_date: period.start_date, active_end_date: period.end_date },
  budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
  goals: empty ? [] : [{ id: 21, name: 'Education TEST', target_amount: 50000000, current_saved: 1234567, current_amount: 1234567, progress_percent: 2.5, account_id: 4, account_name: 'Reserved TEST' }],
  monthly: empty ? [] : [
    { label: 'Nov 2026', income: 11111111, expense: 7654321, surplus: 3456790 },
    { label: 'Dec 2026', income: 11111111, expense: 5432109, surplus: 5679002, is_partial: true },
  ],
  recurring: (() => { const cal = { today: '2026-12-29', period_start: '2026-12-25', period_end: '2027-01-24', total_period: 0, total_remaining: 0, remaining_count: 0, items: [], remaining_items: [], overdue: [], global_next_due: null }; return { ...cal, views: { calendar: cal, payday: cal } } })(),
  reimbursement: null,
  debt_health: empty ? null : {
    cc_owed: 1234567, other_debt: 11556000, total_debt: 13090667,
    wife_reimburse_owed: 0, wife_reimburse_claim_count: 0,
    monthly_income: 11111111, income_period: '25 Dec 2026 - 24 Jan 2027',
    income_is_current_cycle: true, fixed_debt_service: 3210000,
    cc_debt_service: 123457, cc_service_basis: 'estimate_10pct',
    monthly_debt_service: 3333457, debt_service_ratio_pct: 30.0,
    dsr_status: 'watch', total_debt_income_multiple: 1.2,
    multiple_status: 'light',
    debt_remaining: { owed_with_basis: 11556000,
      recorded_principal: 15408000, paid_recorded: 3852000,
      remaining_pct: 75.0, paid_pct: 25.0,
      basis_coverage_pct: 88.3, total_debt: 13090667 },
    debt_items: [
      { account_id: 5, name: 'Car Installment TEST', subtype: 'LOAN', owed: 11556000, share_pct: 88.3, credit_limit: null, utilization_pct: null, available_limit: null, recorded_principal: 15408000, paid_recorded: 3852000, remaining_pct: 75.0, installment: { amount: 3210000, due_day: 5, remaining_count: 4, window_total: null, next_due: '2027-01-05' } },
      { account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD', owed: 1234567, share_pct: 9.4, credit_limit: 7000000, utilization_pct: 17.6, available_limit: 5765433, recorded_principal: null, paid_recorded: null, remaining_pct: null, installment: null },
    ],
  },
  dividend: null,
  recent, recent_total: recent.length,
}
const formData = {
  environment: 'test', writes_enabled: true, budget_period_id: 1,
  budget_periods: [period],
  categories: [
    { id: 11, name: 'Core Living TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 111, name: 'Groceries TEST', tx_type: 'EXPENSE', parent_category_id: 11, active: true },
    { id: 13, name: 'Salary TEST', tx_type: 'INCOME', parent_category_id: null, active: true },
    { id: 14, name: 'Savings Allocation TEST', tx_type: 'ALLOCATION', parent_category_id: null, active: true },
  ],
}
const periodComparison = {
  as_of: '2026-12-29', has_current: !empty, has_previous: !empty,
  periods: empty ? [] : [
    { budget_period_id: 0, label: '25 Oct 2026 – 24 Nov 2026', short_label: '25 Oct', period_start: '2026-10-25', period_end: '2026-11-24', is_current: false, is_partial: false, income: 10000000, expense: 8000000, net: 2000000 },
    { budget_period_id: 9, label: '25 Nov 2026 – 24 Dec 2026', short_label: '25 Nov', period_start: '2026-11-25', period_end: '2026-12-24', is_current: false, is_partial: false, income: 11111111, expense: 7654321, net: 3456790 },
    { budget_period_id: 1, label: '25 Dec 2026 – 24 Jan 2027', short_label: '25 Dec', period_start: '2026-12-25', period_end: '2027-01-24', is_current: true, is_partial: true, income: 11111111, expense: long ? 3456789012 : 1800000, net: 9311111 },
  ],
  comparison: empty ? null : {
    day_n: 5, current_period_id: 1, current_start: '2026-12-25', current_end: '2027-01-24',
    current_expense: long ? 3456789012 : 1800000, previous_period_id: 9,
    previous_start: '2026-11-25', previous_window_end: '2026-11-29',
    previous_expense: 1500000, delta: 300000, delta_pct: 20,
    categories: [
      { category_id: 11, name: 'Core Living TEST', current: 1600000, previous: 1000000, delta: 600000, direction: 'up' },
      { category_id: 12, name: 'Baby Needs TEST', current: 200000, previous: 500000, delta: -300000, direction: 'down' },
    ],
  },
}
const accountTrend = {
  as_of: '2026-12-29', range: 'cycles', accounts: [], selected_account: null,
  excluded_currencies: [{ currency: 'USD', account_count: 1 }],
  buckets: empty ? [] : [
    { key: 'a', label: '25 Nov 2026 – 24 Dec 2026', short_label: '25 Nov', period_start: '2026-11-25', period_end: '2026-12-24', snapshot_date: '2026-12-24', budget_period_id: 9, is_partial: false, available: 3000000, total_assets: 5000000, debt: 2000000, account_balance: null, balance_corrections: 0 },
    { key: 'b', label: '25 Dec 2026 – 24 Jan 2027', short_label: '25 Dec', period_start: '2026-12-25', period_end: '2027-01-24', snapshot_date: '2026-12-29', budget_period_id: 1, is_partial: true, available: long ? -123456789 : 4567890, total_assets: 5567890, debt: 1234567, account_balance: null, balance_corrections: 0 },
  ],
}

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width, height: 844 }, deviceScaleFactor: 2 })
await page.addInitScript((t) => {
  window.Telegram = { WebApp: { colorScheme: t, themeParams: {}, initData: 'dummy-test-init-data', ready() {}, expand() {} } }
  localStorage.setItem('pl-theme', t)
}, theme)
await page.route('https://telegram.org/**', (r) => r.abort())
await page.route('**/api/miniapp/**', async (route) => {
  const url = route.request().url()
  const json = (body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  if (url.includes('/insights/period-comparison')) return json(periodComparison)
  if (url.includes('/insights/account-trend')) return json(accountTrend)
  if (url.includes('/summary')) return json(summary)
  if (url.includes('/form-data')) return json(formData)
  if (url.includes('/transactions/history')) {
    const u = new URL(url)
    const q = (u.searchParams.get('q') ?? '').toLowerCase()
    const type = u.searchParams.get('tx_type')
    const accountId = u.searchParams.get('account_id')
    const categoryId = u.searchParams.get('category_id')
    let items = recent
    if (q) items = items.filter((t) => (t.description ?? '').toLowerCase().includes(q))
    if (type) items = items.filter((t) => t.tx_type === type)
    if (accountId) items = items.filter((t) => t.movements.some((m) => m.account_id === Number(accountId)))
    if (categoryId) items = items.filter((t) => (t.items ?? []).some((i) => i.category_id === Number(categoryId)) || t.category_id === Number(categoryId))
    const daily = {}
    for (const t of items) {
      daily[t.tx_date] ??= { tx_date: t.tx_date, income: 0, expense: 0, net: 0 }
      const tot = (t.items ?? []).reduce((a, i) => a + i.amount, 0)
      if (t.tx_type === 'INCOME') daily[t.tx_date].income += tot
      if (t.tx_type === 'EXPENSE') daily[t.tx_date].expense += tot
      daily[t.tx_date].net = daily[t.tx_date].income - daily[t.tx_date].expense
    }
    return json({ items, total: items.length, page: 1, page_size: 20, pages: 1, daily_subtotals: Object.values(daily) })
  }
  if (url.includes('/reimbursement')) return json({ claims: [] })
  return json({})
})
await page.goto(base, { waitUntil: 'networkidle' })
await page.getByText('TEST', { exact: false }).first().waitFor()
const badge = await page.locator('.pl-environment').innerText()
if (!badge.includes('TEST')) throw new Error(`badge not TEST: ${badge}`)

let overflowFails = 0
const shot = async (name) => {
  await page.waitForTimeout(350)
  const ov = await page.evaluate(() => {
    const de = document.documentElement
    const bad = [...document.querySelectorAll('body *')]
      .filter((el) => { const r = el.getBoundingClientRect()
        return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1) })
      .slice(0, 5).map((el) => { const r = el.getBoundingClientRect(); return `${el.tagName}.${el.className} [${Math.round(r.left)}..${Math.round(r.right)}] ${(el.textContent ?? '').slice(0, 60)}` })
    return { scrollW: de.scrollWidth, innerW: innerWidth, bad }
  })
  const ok = ov.scrollW <= ov.innerW + 1 && ov.bad.length === 0
  if (!ok) overflowFails++
  console.log(`  ${prefix}-${name}-${variant}-${theme}-${width}.png overflow=${ok ? 'OK' : JSON.stringify(ov)}`)
  await page.screenshot({ path: `${outDir}/${prefix}-${name}-${variant}-${theme}-${width}.png` })
}

await shot('home')
await page.getByRole('button', { name: /^Budget/ }).click()
await shot('budget')
await page.getByRole('tab', { name: 'Insight' }).click()
await shot('insight')
await page.evaluate(() => window.scrollBy(0, 700))
await shot('insight-trend')
await page.getByRole('tab', { name: 'Utilization' }).click()
await shot('utilization')
await page.evaluate(() => window.scrollBy(0, 900))
await shot('utilization-2')
await page.getByRole('button', { name: 'Add transaction' }).click()
await shot('add')
await page.getByRole('button', { name: 'Close add transaction' }).click()
await page.getByRole('button', { name: /^Transactions/ }).click()
await shot('transactions')
await page.getByRole('button', { name: /^Settings/ }).click()
await shot('settings')
const accountsHead = page.getByRole('button', { name: /My Accounts|Accounts/ }).first()
if (await accountsHead.count()) { await accountsHead.click(); await shot('settings-accounts') }
const bank = page.locator('[aria-label="Account actions for Bank TEST"]')
if (await bank.count()) {
  await bank.first().click()
  await shot('settings-account-actions')
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.waitForTimeout(400)
}
const catHead = page.getByRole('button', { name: /My Categories/ }).first()
if (await catHead.count()) {
  await catHead.click()
  await page.waitForTimeout(400)
  const expand = page.locator('[aria-label^="Expand subcategories"]')
  if (await expand.count()) {
    await expand.first().click()
    await page.waitForTimeout(400)
  }
  await shot('settings-categories')
}
await browser.close()
console.log(`done variant=${variant} theme=${theme} overflowFails=${overflowFails}`)
if (overflowFails) process.exit(1)
