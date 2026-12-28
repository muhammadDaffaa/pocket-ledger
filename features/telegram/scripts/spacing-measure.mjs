// Dev-only spacing/alignment measurement (V3). Same TEST dummy
// interception as screenshots.mjs; asserts TEST badge, then reports
// element-box geometry (centers, paddings, gaps) as JSON per width.
// Usage: node scripts/spacing-measure.mjs [baseUrl] [widthsCsv]
import { chromium } from 'playwright'

const base = process.argv[2] ?? 'http://127.0.0.1:4173/miniapp/'
const widths = (process.argv[3] ?? '390,320').split(',').map(Number)
const period = { id: 1, start_date: '2026-12-25', end_date: '2027-01-24', overall_limit: 9000000, is_current: true }
const budget = { period, parents: [
  { id: 11, name: 'Core Living TEST', ceiling: 3000000, actual: 1234567, expense_actual: 1234567, allocation_actual: 0, remaining: 1765433, utilization: 41.2, allocated: 3000000, unallocated: 0,
    children: [{ id: 111, name: 'Groceries TEST', allocated: 1500000, actual: 765432 }, { id: 112, name: 'Transport TEST', allocated: 1500000, actual: 469135 }] },
  { id: 12, name: 'Baby Needs TEST', ceiling: 1000000, actual: 456789, expense_actual: 456789, allocation_actual: 0, remaining: 543211, utilization: 45.7, allocated: 1000000, unallocated: 0,
    children: [{ id: 121, name: 'Milk TEST', allocated: 1000000, actual: 456789 }] }] }
const recent = [
  { id: 1, tx_type: 'expense', tx_date: '2026-12-28', description: 'Groceries TEST dummy', category_id: 111, movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -123456 }] },
  { id: 2, tx_type: 'income', tx_date: '2026-12-27', description: 'Salary TEST dummy', category_id: null, movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 11111111 }] }]
const summary = { environment: 'test', user: { first_name: 'TEST Dummy' },
  position: { available_balance: 4567890, tracked_assets: 5567890, tracked_liabilities: 1234567, tracked_net_worth: 4333323,
    asset_accounts: [
      { account_id: 1, name: 'Bank TEST', subtype: 'SAVINGS', balance_as_of: 3456789, currency: 'IDR', active: true },
      { account_id: 3, name: 'Cash TEST', subtype: 'CASH', balance_as_of: 1111101, currency: 'IDR', active: true },
      { account_id: 4, name: 'Reserved TEST', subtype: 'SAVINGS', balance_as_of: 1000000, currency: 'IDR', reserved: true, active: true }],
    liability_accounts: [{ account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD', balance_as_of: 1234567, currency: 'IDR', active: true, credit_limit: 7000000, utilization_pct: 17.6, available_limit: 5765433 }],
    fx_estimate: null },
  budget, budgets: [budget], budget_periods: [{ ...period, tx_count: 3 }],
  budget_planning: { has_active: true, future_count: 0, max_future: 1, can_create_next: true, next_start_date: '2027-01-25', next_end_date: '2027-02-24', active_start_date: period.start_date, active_end_date: period.end_date },
  budget_config: { cycle_type: 'payday', payday_anchor: 25 },
  goals: [{ id: 21, name: 'Education TEST', target_amount: 50000000, current_saved: 1234567, current_amount: 1234567, progress_percent: 2.5, account_id: 4, account_name: 'Reserved TEST' }],
  monthly: [{ label: 'Oct 2026', income: 11111111, expense: 6543210, surplus: 4567901 }, { label: 'Nov 2026', income: 11111111, expense: 7654321, surplus: 3456790 }, { label: 'Dec 2026', income: 11111111, expense: 5432109, surplus: 5679002, is_partial: true }],
  reimbursement: null, dividend: null, recent, recent_total: 2 }
const formData = { environment: 'test', writes_enabled: true, budget_period_id: 1, budget_periods: [period],
  categories: [
    { id: 11, name: 'Core Living TEST', tx_type: 'expense', parent_category_id: null, active: true },
    { id: 111, name: 'Groceries TEST', tx_type: 'expense', parent_category_id: 11, active: true },
    { id: 13, name: 'Salary TEST', tx_type: 'income', parent_category_id: null, active: true }] }

const browser = await chromium.launch()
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
    if (url.includes('/summary')) return json(summary)
    if (url.includes('/form-data')) return json(formData)
    if (url.includes('/transactions/history')) return json({ items: recent, total: 2, page: 1, page_size: 5, pages: 1 })
    if (url.includes('/reimbursement')) return json({ claims: [] })
    return json({})
  })
  await page.goto(base, { waitUntil: 'networkidle' })
  const badge = await page.locator('.pl-environment').innerText()
  if (!badge.includes('TEST')) throw new Error(`badge bukan TEST: ${badge}`)
  await page.waitForTimeout(350)
  const m = await page.evaluate(() => {
    const r2 = (n) => Math.round(n * 100) / 100
    const rect = (el) => { const r = el.getBoundingClientRect(); return { l: r2(r.left), r: r2(r.right), t: r2(r.top), b: r2(r.bottom), w: r2(r.width), h: r2(r.height), cx: r2(r.left + r.width / 2), cy: r2(r.top + r.height / 2) } }
    const cs = (el) => getComputedStyle(el)
    const q = (s) => document.querySelector(s)
    const qa = (s) => [...document.querySelectorAll(s)]
    const shell = q('.pl-shell'), header = q('.pl-header'), hero = q('.pl-home-hero')
    const cards = qa('.pl-tabpane .pl-card, .pl-tabpane > .pl-home-hero')
    const gaps = []
    for (let i = 1; i < cards.length; i++) gaps.push(r2(cards[i].getBoundingClientRect().top - cards[i - 1].getBoundingClientRect().bottom))
    const headerKids = qa('.pl-header > *, .pl-header-actions > *').map((el) => ({ cls: el.className, ...rect(el) }))
    const tabBtns = qa('.pl-tabbar > button').map((b) => {
      const icon = b.querySelector('.pl-tab-icon, .pl-tab-add-plus')
      const label = b.querySelector('span:last-child')
      return { btn: rect(b), iconDx: icon ? r2(rect(icon).cx - rect(b).cx) : null,
        labelDx: label ? r2(rect(label).cx - rect(b).cx) : null }
    })
    const rows = qa('.pl-row').slice(0, 12).map((row) => {
      const v = row.querySelector('.pl-row-value')
      const lead = row.querySelector('.pl-row-leading')
      const main = row.querySelector('.pl-row-main')
      return { padY: cs(row).paddingTop, gap: cs(row).columnGap, h: rect(row).h,
        valueRight: v ? rect(v).r : null,
        leadDy: lead && main ? r2(rect(lead).cy - rect(main).cy) : null }
    })
    const pills = qa('.pl-pill, .pl-environment, .pl-title-swap').slice(0, 8).map((p) => {
      const range = document.createRange(); range.selectNodeContents(p)
      const tr = range.getBoundingClientRect(), pr = p.getBoundingClientRect()
      return { cls: p.className, pad: `${cs(p).paddingTop}/${cs(p).paddingLeft}`,
        textDy: r2((tr.top + tr.height / 2) - (pr.top + pr.height / 2)),
        textDx: r2((tr.left + tr.width / 2) - (pr.left + pr.width / 2)) }
    })
    return {
      innerW: innerWidth, scrollW: document.documentElement.scrollWidth,
      shellPad: `${cs(shell).paddingTop} ${cs(shell).paddingRight} ${cs(shell).paddingBottom} ${cs(shell).paddingLeft}`,
      header: rect(header), headerKids,
      heroPad: hero ? `${cs(hero).paddingTop} ${cs(hero).paddingRight}` : null,
      heroBox: hero ? rect(hero) : null,
      cardPads: [...new Set(qa('.pl-card').map((c) => `${cs(c).paddingTop}/${cs(c).paddingLeft}`))],
      cardLefts: [...new Set(cards.map((c) => rect(c).l))],
      cardRights: [...new Set(cards.map((c) => rect(c).r))],
      sectionGaps: gaps,
      contentGap: cs(q('.pl-content')).rowGap, paneGap: q('.pl-tabpane') ? cs(q('.pl-tabpane')).rowGap : null,
      rows, pills, tabBtns,
      tabbarPad: `${cs(q('.pl-tabbar')).paddingTop} ${cs(q('.pl-tabbar')).paddingRight} ${cs(q('.pl-tabbar')).paddingBottom}`,
      iconToggles: qa('.pl-icon-toggle').map((el) => rect(el)),
    }
  })
  console.log(`WIDTH ${width} ${JSON.stringify(m, null, 1)}`)
  await page.close()
}
await browser.close()
