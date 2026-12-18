export function selectSample(codes: readonly Uint8Array[], expected: string) {
  if (codes.length === 0) return "missing";
  if (codes.length !== 1) return "multiple";
  const code = codes[0];
  return code &&
    code.length === expected.length &&
    code.every((byte, i) => byte === expected.charCodeAt(i))
    ? "match"
    : "other";
}
