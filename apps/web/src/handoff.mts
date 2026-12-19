export type Visit = {
  ref: string;
  team: string;
  state: "PENDING" | "ISSUED" | "ARRIVED";
  created: number;
  issued: number | null;
  arrived: number | null;
  lastContact: number | null;
  checked: number;
  fresh: boolean;
};
export type Context = { site: string; shift: string; ticket: string };
export function merge(previous: Visit[], rows: Visit[]): Visit[] {
  const byRef = new Map(previous.map((r) => [r.ref, r]));
  for (const r of rows) {
    const old = byRef.get(r.ref);
    if (
      !old ||
      (r.checked >= old.checked &&
        !(old.arrived !== null && r.arrived === null) &&
        !(old.issued !== null && r.issued === null))
    )
      byRef.set(r.ref, r);
  }
  return [...byRef.values()].sort(
    (a, b) =>
      Number(a.arrived !== null) - Number(b.arrived !== null) ||
      a.created - b.created,
  );
}
export function overdue(row: Visit, minutes: number) {
  return row.arrived === null && row.checked - row.created >= 60 * minutes;
}
export function requestId(
  scope: string,
  store: Pick<Storage, "getItem" | "setItem">,
) {
  const key = "ember.request." + scope;
  const found = store.getItem(key);
  if (found) return found;
  const id = crypto.randomUUID();
  store.setItem(key, id);
  return id;
}
export function receiptMatches(code: string, ctx: Context) {
  if (code.length > 512 || !/^[-_a-zA-Z0-9]+\.[-_a-zA-Z0-9]+$/.test(code))
    return false;
  try {
    const body = atob(
      code
        .slice(0, code.indexOf("."))
        .replaceAll("-", "+")
        .replaceAll("_", "/"),
    );
    return (
      body === JSON.stringify(["A1", ctx.site, ctx.shift, "R1", ctx.ticket])
    );
  } catch {
    return false;
  }
}
export function acknowledged(
  value: unknown,
  ctx: Context,
): value is { arrivedAt: number } {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.site === ctx.site &&
    row.shift === ctx.shift &&
    row.slot === "R1" &&
    row.ticket === ctx.ticket &&
    row.state === "ARRIVED" &&
    typeof row.arrivedAt === "number" &&
    Number.isSafeInteger(row.arrivedAt) &&
    row.arrivedAt > 0
  );
}
export function backoff(failures: number) {
  return Math.min(60000, 5000 * 2 ** Math.min(failures, 4));
}
