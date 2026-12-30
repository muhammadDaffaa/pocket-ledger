import { describe, expect, it } from "vitest"
import { computeLadder } from "./DividendCard"
describe("journey ladder", () => {
  it("capital x yield, steps, shortfall", () => {
    const r = computeLadder(10_000_000, 5, 20_000_000)
    expect(r.map(x=>x.step)).toEqual([100000,1000000,10000000,20000000])
    expect(r[0].estAnnual).toBe(500000); expect(r[0].reached).toBe(true)
    expect(r[1].progress).toBe(50); expect(r[1].shortfall).toBe(10_000_000)
  })
})
