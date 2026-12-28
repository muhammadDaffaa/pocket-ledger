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
  ],
}
const recent = [
  { id: 1, tx_type: 'expense', tx_date: '2026-12-28', description: 'Groceries TEST dummy', category_id: 111, movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -123456 }] },
  { id: 2, tx_type: 'income', tx_date: '2026-12-27', description: 'Salary TEST dummy', category_id: null, movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 11111111 }] },
  { id: 3, tx_type: 'expense', tx_date: '2026-12-26', description: 'Coffee TEST dummy', category_id: 111, movements: [{ account_id: 3, account: 'Cash TEST', balance_delta: -34567 }] },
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
  reimbursement: null,
  dividend: {
    year: 2026, received_ytd_idr: 1250000, expected_total_idr: 750000,
    target_idr: 2000000, target_percent: 63, estimate_monthly_idr: 166667,
    estimate_inputs: { received_ytd_idr: 1250000, expected_total_idr: 750000, months: 12 },
    yield_status: 'MISSING', received_count: 3,
    next: [{ id: 9, ticker: 'TEST', amount_idr: 750000, cum_date: '2027-01-10', pay_date: '2027-01-24', status: 'EXPECTED' }],
    journey: { total_received_idr: 1250000, received_count: 3, months_active: 3,
      monthly: [
        { month: '2026-10', amount_idr: 300000, cumulative_idr: 300000 },
        { month: '2026-11', amount_idr: 400000, cumulative_idr: 700000 },
        { month: '2026-12', amount_idr: 550000, cumulative_idr: 1250000 },
      ],
      first_received: { date: '2026-10-15', ticker: 'TEST', amount_idr: 300000 },
      best_month: { month: '2026-12', amount_idr: 550000 } },
    savings: { items: [], totals: {}, count: 0 },
    holdings: { groups: [], count: 0 },
  },
  recent, recent_total: 3,
}
const formData = {
  environment: 'test', writes_enabled: true, budget_period_id: 1,
  budget_periods: [period],
  categories: [
    { id: 11, name: 'Core Living TEST', tx_type: 'expense', parent_category_id: null, active: true },
    { id: 111, name: 'Groceries TEST', tx_type: 'expense', parent_category_id: 11, active: true },
    { id: 112, name: 'Transport TEST', tx_type: 'expense', parent_category_id: 11, active: true },
    { id: 13, name: 'Salary TEST', tx_type: 'income', parent_category_id: null, active: true },
  ],
}

const browser = await chromium.launch()
const widths = (process.argv[5] ?? '320,375,390,430,768,1440').split(',').map(Number)
let overflowFails = 0
for (const width of widths) {
  const page = await browser.newPage({ viewport: { width, height: 844 }, deviceScaleFactor: 2 })
  await page.addInitScript(() => {
    window.Telegram = { WebApp: { colorScheme: 'light', themeParams: {}, initData: 'dummy-test-init-data', ready() {}, expand() {} } }
    localStorage.setItem('pl-theme', 'light')
  })
  await page.route('https://telegram.org/**', (r) => r.abort())
  await page.route('**/api/miniapp/**', async (route) => {
    const url = route.request().url()
    const json = (body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (url.includes('/insights/cashflow')) return json({ buckets: summary.monthly.map((m) => ({ label: m.label, income: m.income, expense: m.expense, net: m.surplus, is_partial: !!m.is_partial })) })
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
  console.log(`${width}px badge=${badge.trim()} bodyFont=${font}`)
  const shot = async (name) => {
    await page.waitForTimeout(350)
    const ov = await page.evaluate(() => {
      const de = document.documentElement
      const bad = [...document.querySelectorAll('body *')]
        .filter((el) => !el.closest('.pl-ins-tablewrap'))
        .filter((el) => { const r = el.getBoundingClientRect()
          return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1) })
        .slice(0, 5).map((el) => `${el.tagName}.${el.className}`)
      return { scrollW: de.scrollWidth, innerW: innerWidth, bad }
    })
    const ok = ov.scrollW <= ov.innerW + 1 && ov.bad.length === 0
    if (!ok) overflowFails++
    console.log(`  ${prefix}-${name}-${width}.png overflow=${ok ? 'OK' : JSON.stringify(ov)}`)
    await page.screenshot({ path: `${outDir}/${prefix}-${name}-${width}.png` })
  }
  await shot('home')
  await page.getByRole('button', { name: /Budget/ }).click(); await shot('budget')
  await page.getByRole('button', { name: 'Add transaction' }).click(); await shot('add')
  await page.getByRole('button', { name: /Transactions/ }).click(); await shot('transactions')
  await page.getByRole('button', { name: /Settings/ }).click(); await shot('settings')
  await page.getByRole('button', { name: /Home/ }).click()
  await page.getByRole('button', { name: /Insights/ }).click(); await shot('insights')
  await page.getByRole('button', { name: /Back to Home/ }).click()
  await page.getByRole('button', { name: /Open Journey page/ }).click(); await shot('journey')
  await page.close()
}
await browser.close()
console.log(`done overflowFails=${overflowFails}`)
if (overflowFails) process.exit(1)
