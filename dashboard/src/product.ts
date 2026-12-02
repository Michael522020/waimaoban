/** 登录时选择的工作台。同一账号可以在两侧之间切换，选择记在本机。 */

export type ProductLine = "trade" | "kuajing"

const STORAGE_KEY = "waimaoban.product"

export function readProduct(): ProductLine | null {
  const value = localStorage.getItem(STORAGE_KEY)
  if (value === "trade" || value === "kuajing") {
    return value
  }
  return null
}

export function writeProduct(line: ProductLine): void {
  localStorage.setItem(STORAGE_KEY, line)
}

export function clearProduct(): void {
  localStorage.removeItem(STORAGE_KEY)
}

export function homePath(line: ProductLine): string {
  return line === "trade" ? "/trade" : "/kuajing"
}

export function productTitle(line: ProductLine): string {
  return line === "trade" ? "外贸伴" : "跨境伴"
}

export function productLabel(line: ProductLine): string {
  return line === "trade" ? "外贸工作台" : "跨境电商工作台"
}

export function skillMatchesProduct(
  line: string | null | undefined,
  product: ProductLine | null,
): boolean {
  if (!product || !line) {
    return true
  }
  return line === product
}

export function personaCategories(line: ProductLine | null): string[] {
  if (line === "kuajing") {
    return ["通用", "跨境"]
  }
  if (line === "trade") {
    return ["通用", "外贸"]
  }
  return ["通用", "外贸", "跨境"]
}
