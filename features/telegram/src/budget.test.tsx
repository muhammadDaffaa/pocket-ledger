import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { ToastProvider } from './toast'
import {
  clearOverallDraft, getOverallDraft, getPlanDraft, saveOverallDraft,
  savePlanDraft,
} from './budgetDrafts'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
  localStorage.clear()
  delete window.Telegram
})

const futureOnlySummary = {
  environment: 'test',
  user: { first_name: 'Alex' },
  position: {
    available_balance: 0, tracked_assets: 0, tracked_liabilities: 0,
    tracked_net_worth: 0, asset_accounts: [], liability_accounts: [],
  },
  budget: null,
  budgets: [{
    period: {
      id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
      overall_limit: 6000000, is_current: false,
    },
    parents: [
      {
        id: 10, name: 'Food', ceiling: 500000, actual: 125000,
        remaining: 375000, utilization: 25, allocated: 200000,
        unallocated: 300000,
        children: [{ id: 11, name: 'Groceries', allocated: 200000, actual: 125000 }],
      },
      {
        id: 12, name: 'Baby Needs', ceiling: 0, actual: 0,
        remaining: 0, utilization: null, allocated: 0, unallocated: 0,
        children: [],
      },
    ],
  }],
  budget_periods: [{
    id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
    overall_limit: 6000000, is_current: false, tx_count: 0,
  }],
  budget_planning: {
    has_active: false, future_count: 1, max_future: 3,
    can_create_next: true,
    next_start_date: '2027-01-25', next_end_date: '2027-02-24',
    active_start_date: '2026-11-25', active_end_date: '2026-12-24',
  },
  budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
  goals: [],
  monthly: [],
  recent: [],
}

describe('budget tab from a future-only state', () => {
  it('shows budget vs actual, create buttons, collapsed categories, one save', async () => {
    window.Telegram = {
      WebApp: {
        colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
        ready: () => {}, expand: () => {},
      },
    }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify(futureOnlySummary),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )))
    render(<ToastProvider><App /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /^Insight$/ }))
    fireEvent.click(await screen.findByRole('tab', { name: 'Budget' }))
    fireEvent.click(await screen.findByRole('button', { name: /Set up budget/ }))

    // L1 remaining visible; breakdown behind Details (V2.2 Phase B).
    expect(await screen.findByText(/^Remaining$/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /^Details/ }))
    expect(await screen.findByText(/Overall limit/)).toBeInTheDocument()
    expect(screen.getByText(/Category ceilings \(1\/2\)/)).toBeInTheDocument()
    expect(screen.getByText(/Spent/)).toBeInTheDocument()
    expect(screen.getByText(/^Remaining$/)).toBeInTheDocument()
    expect(screen.getAllByText(/planned/i).length).toBeGreaterThan(0)

    // Both unblock buttons are at the top with exact dates + count.
    expect(screen.getByRole('button', { name: /Create active period 25 Nov 2026/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create next payday cycle 25 Jan 2027.*planning 1\/3/ })).toBeInTheDocument()

    // Filled period: category list stays collapsed by default, but the
    // CTA + header make the tap target obvious.
    const cta = screen.getByRole('button', { name: /Edit category ceilings \(1\/2 filled\)/ })
    expect(cta).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByRole('button', { name: /Categories · 1\/2 ceilings.*Open/ }))
      .toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(/Groceries/)).not.toBeInTheDocument()
    fireEvent.click(cta)
    // CTA hides once open (no duplicate open action); header stays.
    expect(screen.queryByRole('button', { name: /Edit category ceilings/ }))
      .not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Categories · 1\/2 ceilings.*Close/ }))
      .toHaveAttribute('aria-expanded', 'true')
    expect(await screen.findByText(/Rp375\.000 left/)).toBeInTheDocument()
    expect(screen.getByText(/spent Rp125\.000 of Rp500\.000 · 25% used/)).toBeInTheDocument()

    // Expanding a category shows exactly one atomic save button.
    fireEvent.click(screen.getByRole('button', { name: /▸ Food/ }))
    expect(await screen.findByRole('button', { name: /Save Ceiling \+ Allocations/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Save Ceiling$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save Subcategory Allocations/ })).not.toBeInTheDocument()
  })
})

const jsonOk = (body: unknown) => new Response(JSON.stringify(body),
  { status: 200, headers: { 'Content-Type': 'application/json' } })

function stubTelegram() {
  window.Telegram = {
    WebApp: {
      colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    },
  }
}

function parent(id: number, name: string, ceiling = 0) {
  return {
    id, name, ceiling, actual: 0, remaining: ceiling,
    utilization: ceiling ? 0 : null, allocated: 0, unallocated: ceiling,
    children: id === 10
      ? [{ id: 11, name: 'Groceries', allocated: 0, actual: 0 }] : [],
  }
}

function summaryWith(budgets: unknown[], extra: Record<string, unknown> = {}) {
  return {
    ...futureOnlySummary,
    budget: (budgets as { period: { is_current?: boolean } }[])
      .find((b) => b.period.is_current) ?? null,
    budgets,
    ...extra,
  }
}

async function openBudgetTab() {
  fireEvent.click(await screen.findByRole('button', { name: /^Insight$/ }))
  fireEvent.click(await screen.findByRole('tab', { name: 'Budget' }))
  fireEvent.click(await screen.findByRole('button', { name: /Set up budget/ }))
}

describe('categories affordance + budget drafts', () => {
  it('auto-opens Categories when ceilings are empty; manual close is respected on remount; CTA reopens', async () => {
    stubTelegram()
    const parents = Array.from({ length: 11 }, (_, i) =>
      parent(10 + i, i === 0 ? 'Food' : `Category ${i + 1}`))
    const summary = summaryWith([{
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 6000000, is_current: false },
      parents,
    }])
    vi.stubGlobal('fetch', vi.fn(async () => jsonOk(summary)))
    const first = render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()

    // Auto-open: CTA hidden (no duplicate), header shows Close.
    expect(screen.queryByRole('button',
      { name: /Set category ceilings \(0\/11 filled\)/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Categories · 0\/11 ceilings.*Close/ }))
      .toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: /▸ Food/ })).toBeInTheDocument()

    // Manual close, then remount (close/reopen Mini App): stays closed.
    fireEvent.click(screen.getByRole('button', { name: /Categories · 0\/11 ceilings/ }))
    expect(screen.queryByRole('button', { name: /▸ Food/ })).not.toBeInTheDocument()
    first.unmount()
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    const cta2 = await screen.findByRole('button',
      { name: /Set category ceilings \(0\/11 filled\)/ })
    expect(cta2).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: /▸ Food/ })).not.toBeInTheDocument()

    fireEvent.click(cta2)
    expect(await screen.findByRole('button', { name: /▸ Food/ })).toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: /Set category ceilings \(0\/11 filled\)/ })).not.toBeInTheDocument()
  })

  it('switching to an empty-ceiling period auto-opens; manual close per period is kept', async () => {
    stubTelegram()
    const active = {
      period: { id: 2, start_date: '2026-11-25', end_date: '2026-12-24',
        overall_limit: 0, is_current: true },
      parents: [parent(10, 'Food', 500000), parent(12, 'Baby Needs')],
    }
    const planning = {
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 6000000, is_current: false },
      parents: [parent(10, 'Food'), parent(12, 'Baby Needs')],
    }
    vi.stubGlobal('fetch', vi.fn(async () => jsonOk(summaryWith(
      [active, planning],
      { budget_planning: { has_active: true, future_count: 1, max_future: 3,
          can_create_next: true, next_start_date: '2027-01-25',
          next_end_date: '2027-02-24', active_start_date: '2026-11-25',
          active_end_date: '2026-12-24' } },
    ))))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    // Active period has a ceiling: collapsed (old behaviour).
    expect(await screen.findByRole('button',
      { name: /Edit category ceilings \(1\/2 filled\)/ }))
      .toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: /▸ Food/ })).not.toBeInTheDocument()

    const select = screen.getByLabelText(/Budget period/)
    fireEvent.change(select, { target: { value: '1' } })
    expect(await screen.findByRole('button',
      { name: /Categories · 0\/2 ceilings.*Close/ }))
      .toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: /▸ Food/ })).toBeInTheDocument()

    // Close manually, switch away and back: still closed for that period.
    fireEvent.click(screen.getByRole('button', { name: /Categories · 0\/2 ceilings/ }))
    fireEvent.change(select, { target: { value: '2' } })
    fireEvent.change(select, { target: { value: '1' } })
    expect(screen.getByRole('button',
      { name: /Set category ceilings \(0\/2 filled\)/ }))
      .toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: /▸ Food/ })).not.toBeInTheDocument()
  })

  it('restores ceiling/allocation + overall drafts and tells the user', async () => {
    stubTelegram()
    savePlanDraft('test', 'id-1', 10, '750000', { 11: '300000' })
    saveOverallDraft('test', 'id-1', '9000000')
    const summary = summaryWith([{
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 6000000, is_current: false },
      parents: [parent(10, 'Food'), parent(12, 'Baby Needs')],
    }])
    vi.stubGlobal('fetch', vi.fn(async () => jsonOk(summary)))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    expect(await screen.findByText(/Draft restored for 1 category/))
      .toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /▸ Food/ }))
    expect(await screen.findByLabelText(/Ceiling Food/)).toHaveValue('300000')
    expect(screen.getByLabelText(/Ceiling Food/)).toBeDisabled()
    expect(screen.getAllByDisplayValue('300000')).toHaveLength(2)
    expect(screen.getByText(/Draft Food restored/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Budget Cycle/ }))
    expect(await screen.findByLabelText(/Overall limit for/)).toHaveValue('9000000')
    expect(screen.getByText(/Draft restored — tap Save Budget Config/)).toBeInTheDocument()
  })

  it('typing saves a draft; successful save clears it (plan + overall)', async () => {
    stubTelegram()
    const summary = summaryWith([{
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 6000000, is_current: false },
      parents: [parent(10, 'Food'), parent(12, 'Baby Needs')],
    }])
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      jsonOk(String(url).includes('/summary') ? summary : { ok: true })))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()

    fireEvent.click(await screen.findByRole('button', { name: /▸ Food/ }))
    fireEvent.change(await screen.findByLabelText(/Ceiling Food/),
      { target: { value: '750000' } })
    expect(getPlanDraft('test', 'id-1', 10)?.ceiling).toBe('750000')
    // A different category/period has no draft: keys do not collide.
    expect(getPlanDraft('test', 'id-1', 12)).toBeNull()
    expect(getPlanDraft('test', 'id-2', 10)).toBeNull()

    fireEvent.click(screen.getByRole('button',
      { name: /Save Ceiling \+ Allocations/ }))
    await waitFor(() => expect(getPlanDraft('test', 'id-1', 10)).toBeNull())

    fireEvent.click(screen.getByRole('button', { name: /Budget Cycle/ }))
    const overall = await screen.findByLabelText(/Overall limit for/)
    fireEvent.change(overall, { target: { value: '9000000' } })
    expect(getOverallDraft('test', 'id-1')?.value).toBe('9000000')
    expect(getOverallDraft('test', 'id-2')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Save Budget Config/ }))
    await waitFor(() => expect(getOverallDraft('test', 'id-1')).toBeNull())
    clearOverallDraft('test', 'id-1')
  })
})

describe("auto ceiling (filled subcategories lock ceiling to their total)", () => {
  const emptySummary = () => summaryWith([{
    period: { id: 1, start_date: "2026-12-25", end_date: "2027-01-24",
      overall_limit: 6500000, is_current: false },
    parents: [parent(10, "Food"), parent(12, "Baby Needs")],
  }])

  it("shows live auto helper, saves subcategories only, toast names auto ceiling", async () => {
    stubTelegram()
    const calls: { url: string; body: any }[] = []
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: any) => {
      if (String(url).includes("/budget-plan")) {
        calls.push({ url: String(url), body: JSON.parse(init.body) })
        return jsonOk({ category_id: 10, ceiling: 400000, ceiling_auto: true,
          allocated: 400000, unallocated: 0, budget_period_id: 1 })
      }
      return jsonOk(emptySummary())
    }))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    fireEvent.click(await screen.findByRole("button", { name: /▸ Food/ }))
    fireEvent.change(await screen.findByPlaceholderText("0"),
      { target: { value: "400000" } })
    expect(await screen.findByText(/Ceiling = subcategory total/)).toBeInTheDocument()
    expect(screen.getAllByText(/Rp400\.000/).length).toBeGreaterThan(0)
    expect(screen.getByLabelText(/Ceiling Food/)).toHaveValue("400000")
    expect(screen.getByLabelText(/Ceiling Food/)).toBeDisabled()

    fireEvent.click(screen.getByRole("button",
      { name: /Save Ceiling \+ Allocations/ }))
    expect(await screen.findByText(
      /Ceiling Food Rp400\.000 set from subcategory allocations/))
      .toBeInTheDocument()
    expect(calls).toHaveLength(1)
    expect(calls[0].body.ceiling).toBe(400000)
    expect(calls[0].body.allocations).toEqual({ "11": 400000 })
  })

  it("filling a subcategory locks the manual ceiling to the total; clearing unlocks it", async () => {
    stubTelegram()
    vi.stubGlobal("fetch", vi.fn(async () => jsonOk(emptySummary())))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    fireEvent.click(await screen.findByRole("button", { name: /▸ Food/ }))
    fireEvent.change(await screen.findByLabelText(/Ceiling Food/),
      { target: { value: "100000" } })
    fireEvent.change(screen.getByPlaceholderText("0"),
      { target: { value: "400000" } })
    expect(await screen.findByText(/Ceiling = subcategory total/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Ceiling Food/)).toHaveValue("400000")
    expect(screen.getByLabelText(/Ceiling Food/)).toBeDisabled()
    fireEvent.change(screen.getByPlaceholderText("0"),
      { target: { value: "" } })
    expect(screen.getByLabelText(/Ceiling Food/)).not.toBeDisabled()
    expect(screen.getByLabelText(/Ceiling Food/)).toHaveValue("100000")
  })

  it("restored draft with blank ceiling shows the auto helper", async () => {
    stubTelegram()
    savePlanDraft("test", "id-1", 10, "", { 11: "300000" })
    vi.stubGlobal("fetch", vi.fn(async () => jsonOk(emptySummary())))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    fireEvent.click(await screen.findByRole("button", { name: /▸ Food/ }))
    expect(await screen.findByText(/Draft Food restored/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Ceiling Food/)).toHaveValue("300000")
    expect(screen.getByLabelText(/Ceiling Food/)).toBeDisabled()
    expect(await screen.findByText(/Ceiling = subcategory total/)).toBeInTheDocument()
    expect(screen.getAllByText(/Rp300\.000/).length).toBeGreaterThan(0)
  })
})

describe('remaining-first rows + Set ceiling pill (P0 phase 2)', () => {
  it('spending with no ceiling shows pill that opens the existing editor', async () => {
    stubTelegram()
    const food = { ...parent(10, 'Food'), actual: 80000 }
    const summary = summaryWith([{
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 0, is_current: false },
      parents: [food, parent(12, 'Baby Needs', 100000)],
    }])
    vi.stubGlobal('fetch', vi.fn(async () => jsonOk(summary)))
    render(<ToastProvider><App /></ToastProvider>)
    await openBudgetTab()
    fireEvent.click(await screen.findByRole('button',
      { name: /Edit category ceilings \(1\/2 filled\)/ }))
    expect(await screen.findByText(/spent Rp80\.000 with no ceiling set/))
      .toBeInTheDocument()
    expect(screen.getByText(/Rp100\.000 left/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: /Set ceiling for Food/ }))
    expect(await screen.findByLabelText(/Ceiling Food/)).toBeInTheDocument()
    expect(screen.getByRole('button',
      { name: /Save Ceiling \+ Allocations/ })).toBeInTheDocument()
  })
})
