const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export const money = (cents: number) => currency.format(cents / 100);

// Stable pastel colour per product, used for the product tile.
export function hueFor(id: string) {
  let hash = 0;
  for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) % 360;
  return (hash * 47) % 360; // spread ids like p-1, p-2 across the wheel
}

export const errorMessage = (error: unknown) => (error instanceof Error ? error.message : String(error));
