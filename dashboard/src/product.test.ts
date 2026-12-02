import { describe, expect, it } from "vitest"

import { skillMatchesProduct } from "./product"

describe("技能按工作台显示", () => {
  it("当前侧保留本侧和通用技能", () => {
    expect(skillMatchesProduct("kuajing", "kuajing")).toBe(true)
    expect(skillMatchesProduct("trade", "kuajing")).toBe(false)
    expect(skillMatchesProduct("", "kuajing")).toBe(true)
    expect(skillMatchesProduct(undefined, "trade")).toBe(true)
    expect(skillMatchesProduct("trade", null)).toBe(true)
  })
})
