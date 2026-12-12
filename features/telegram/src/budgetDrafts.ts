// Unsaved budget numbers (ceiling + subcategory allocations per
// period+category, overall limit per period) kept as a local draft so a
// session-expired Mini App (initData older than the backend auth window)
// can be closed and reopened without losing the numbers Alex typed.
//
// localStorage, not sessionStorage: closing the Telegram Mini App webview
// may drop sessionStorage, while localStorage survives close/reopen for
// the same origin. Only plain numbers + period/category ids are stored —
// never initData, tokens, or secrets. Trade-off: the draft amounts sit in
// plaintext in the webview profile on the device until saved or expired
// (7 days), readable by anyone with the unlocked device. Drafts are
// cleared per item right after a successful save.

export type PlanDraft = {
  ceiling: string
  allocations: Record<string, string>
  savedAt: number
}
export type OverallDraft = { value: string; savedAt: number }

type DraftStore = {
  plans: Record<string, PlanDraft>
  overall: Record<string, OverallDraft>
}

const STORAGE_KEY = 'pl-budget-drafts-v1'
const MAX_DRAFT_AGE_MS = 7 * 24 * 60 * 60 * 1000

const digits = (v: unknown) => String(v ?? '').replace(/\D/g, '').slice(0, 12)

export function periodDraftKey(
  period: { id?: number; start_date: string } | null | undefined,
): string {
  if (!period) return 'none'
  return period.id != null ? `id-${period.id}` : period.start_date
}

function planKey(env: string, periodKey: string, categoryId: number) {
  return `${env}:${periodKey}:${categoryId}`
}
function overallKey(env: string, periodKey: string) {
  return `${env}:${periodKey}`
}

function loadStore(now = Date.now()): DraftStore {
  const empty: DraftStore = { plans: {}, overall: {} }
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return empty
    const parsed = JSON.parse(raw) as Partial<DraftStore>
    const fresh = (savedAt: unknown) =>
      typeof savedAt === 'number' && now - savedAt <= MAX_DRAFT_AGE_MS
    for (const [k, v] of Object.entries(parsed.plans ?? {})) {
      if (v && fresh(v.savedAt)) {
        empty.plans[k] = {
          ceiling: digits(v.ceiling),
          allocations: Object.fromEntries(
            Object.entries(v.allocations ?? {}).map(([id, amt]) => [id, digits(amt)]),
          ),
          savedAt: v.savedAt,
        }
      }
    }
    for (const [k, v] of Object.entries(parsed.overall ?? {})) {
      if (v && fresh(v.savedAt)) {
        empty.overall[k] = { value: digits(v.value), savedAt: v.savedAt }
      }
    }
    return empty
  } catch {
    return empty
  }
}

function saveStore(store: DraftStore) {
  try {
    if (Object.keys(store.plans).length === 0
        && Object.keys(store.overall).length === 0) {
      localStorage.removeItem(STORAGE_KEY)
    } else {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store))
    }
  } catch { /* private mode / storage full: draft simply does not persist */ }
}

export function getPlanDraft(
  env: string, periodKey: string, categoryId: number,
): PlanDraft | null {
  return loadStore().plans[planKey(env, periodKey, categoryId)] ?? null
}

export function savePlanDraft(
  env: string, periodKey: string, categoryId: number,
  ceiling: string, allocations: Record<number, string>,
) {
  const store = loadStore()
  store.plans[planKey(env, periodKey, categoryId)] = {
    ceiling: digits(ceiling),
    allocations: Object.fromEntries(
      Object.entries(allocations).map(([id, amt]) => [id, digits(amt)]),
    ),
    savedAt: Date.now(),
  }
  saveStore(store)
}

export function clearPlanDraft(env: string, periodKey: string, categoryId: number) {
  const store = loadStore()
  delete store.plans[planKey(env, periodKey, categoryId)]
  saveStore(store)
}

export function getOverallDraft(env: string, periodKey: string): OverallDraft | null {
  return loadStore().overall[overallKey(env, periodKey)] ?? null
}

export function saveOverallDraft(env: string, periodKey: string, value: string) {
  const store = loadStore()
  store.overall[overallKey(env, periodKey)] = {
    value: digits(value), savedAt: Date.now(),
  }
  saveStore(store)
}

export function clearOverallDraft(env: string, periodKey: string) {
  const store = loadStore()
  delete store.overall[overallKey(env, periodKey)]
  saveStore(store)
}

/** Draft plan keys (category ids) stored for one period. */
export function planDraftCategoryIds(env: string, periodKey: string): number[] {
  const prefix = `${env}:${periodKey}:`
  return Object.keys(loadStore().plans)
    .filter((k) => k.startsWith(prefix))
    .map((k) => Number(k.slice(prefix.length)))
    .filter((n) => Number.isFinite(n))
}
