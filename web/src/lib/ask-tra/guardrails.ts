import { DEFAULT_PRICE, MODEL_PRICES } from "./config";

/**
 * SHA-256 (hex) implemented in pure TypeScript.
 * The edge runtime build cannot resolve Node's crypto module, and the only
 * hashing this module needs is visitorKey below — so it is computed here
 * instead. Output matches Node's createHash("sha256") hex digest exactly.
 */
const SHA256_K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function sha256Hex(text: string): string {
  const bytes = new TextEncoder().encode(text);
  const bitLen = bytes.length * 8;
  const padded = new Uint8Array((((bytes.length + 8) >> 6) + 1) << 6);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 4, bitLen >>> 0);
  view.setUint32(padded.length - 8, Math.floor(bitLen / 0x100000000));
  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Int32Array(64);
  const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));
  for (let block = 0; block < padded.length; block += 64) {
    for (let t = 0; t < 16; t++) w[t] = view.getInt32(block + t * 4);
    for (let t = 16; t < 64; t++) {
      const s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3);
      const s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10);
      w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let t = 0; t < 64; t++) {
      const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + s1 + ch + SHA256_K[t] + w[t]) | 0;
      const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (s0 + maj) | 0;
      h = g; g = f; f = e; e = (d + temp1) | 0;
      d = c; c = b; b = a; a = (temp1 + temp2) | 0;
    }
    h0 = (h0 + a) | 0; h1 = (h1 + b) | 0; h2 = (h2 + c) | 0; h3 = (h3 + d) | 0;
    h4 = (h4 + e) | 0; h5 = (h5 + f) | 0; h6 = (h6 + g) | 0; h7 = (h7 + h) | 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((x) => (x >>> 0).toString(16).padStart(8, "0"))
    .join("");
}

/**
 * Ask TRA guardrails — pure functions, unit-tested in web/tests/ask-tra.
 *
 * Two layers protect the chat:
 *  1. This deterministic pre-flight check runs BEFORE the model is called.
 *     If a visitor pastes what looks like real employee/candidate data, the
 *     request never reaches the model and nothing is echoed back.
 *  2. The system prompt (prompt.ts) instructs the model to refuse anything
 *     that slips through and to never repeat personal data.
 */

export interface SensitiveHit {
  kind: string;
  detail: string;
}

const SSN_RE = /\b\d{3}-\d{2}-\d{4}\b/;
const DOB_RE =
  /\b(date of birth|dob|birthdate)\b[^0-9]{0,6}\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b/i;
const SSN_WORD_RE = /\b(social security|ssn)\b/i;
const CURRENCY_RE = /\$\s?\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\$\s?\d{4,}(?:\.\d{2})?/;
const NAME_PAIR_RE =
  /\b[A-Z][a-z]{1,20}\s+(?:[A-Z]\.\s+)?[A-Z][a-z]{1,20}\b/;
const DATA_HEADER_RE =
  /\b(employee|candidate|worker)\s*(id|name|#)\b|\b(salary|base pay|annual pay)\b.*\b(midpoint|range|hire date)\b/i;

/** Luhn check so ordinary long numbers (years, counts) don't false-positive. */
function looksLikeCardNumber(text: string): boolean {
  const candidates = text.match(/\b(?:\d[ -]?){13,19}\b/g) || [];
  for (const raw of candidates) {
    const digits = raw.replace(/[^\d]/g, "");
    if (digits.length < 13 || digits.length > 19) continue;
    let sum = 0;
    let dbl = false;
    for (let i = digits.length - 1; i >= 0; i--) {
      let d = digits.charCodeAt(i) - 48;
      if (dbl) {
        d *= 2;
        if (d > 9) d -= 9;
      }
      sum += d;
      dbl = !dbl;
    }
    if (sum % 10 === 0) return true;
  }
  return false;
}

/**
 * Returns a hit when the text looks like real personal / employee data.
 * Deliberately conservative: a single salary figure for a hypothetical offer
 * (normal Closer talk) does NOT trip this — bulk rows, identifier+pay pairings,
 * and hard identifiers (SSN, card numbers, labelled DOB) do.
 */
export function detectSensitiveData(text: string): SensitiveHit | null {
  if (SSN_RE.test(text)) {
    return { kind: "ssn", detail: "Looks like a Social Security number." };
  }
  if (SSN_WORD_RE.test(text) && /\d/.test(text)) {
    return { kind: "ssn", detail: "Mentions a Social Security number." };
  }
  if (looksLikeCardNumber(text)) {
    return { kind: "card", detail: "Looks like a payment card number." };
  }
  if (DOB_RE.test(text)) {
    return { kind: "dob", detail: "Includes a labelled date of birth." };
  }

  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);

  // Bulk data: several lines that each carry a money figure read as pasted rows.
  const moneyLines = lines.filter((l) => CURRENCY_RE.test(l));
  if (moneyLines.length >= 4) {
    return {
      kind: "bulk-pay-data",
      detail: `${moneyLines.length} lines carry pay figures — that reads as pasted employee data.`,
    };
  }

  // CSV-shaped dump: many comma rows, especially with HR headers.
  const csvLines = lines.filter((l) => (l.match(/,/g) || []).length >= 4);
  if (csvLines.length >= 5 || (csvLines.length >= 3 && DATA_HEADER_RE.test(text))) {
    return { kind: "bulk-rows", detail: "Looks like pasted spreadsheet rows." };
  }
  if (DATA_HEADER_RE.test(text) && moneyLines.length >= 1) {
    return { kind: "bulk-rows", detail: "HR column headers plus pay figures." };
  }

  // A person's name on the same line as their pay, on more than one line —
  // one hypothetical ("Jane Smith at $120k") can be a sample question, a list
  // of them is real data.
  const namePayLines = moneyLines.filter((l) => NAME_PAIR_RE.test(l));
  if (namePayLines.length >= 2) {
    return {
      kind: "named-pay",
      detail: "Multiple names paired with pay figures.",
    };
  }

  return null;
}

/** The exact refusal copy. Never includes any of the visitor's text. */
export const SENSITIVE_REFUSAL =
  "Stop there — that looks like real employee or candidate data, and I can't take it in. " +
  "Please don't paste real people's information into this chat or the public demo. " +
  "If you want to see how the tools work, the demo runs on a built-in sample file with fictional people. " +
  "If you were asking a general question, rephrase it without names or anyone's pay and I'll answer it.";

/** Rough USD estimate for one answered question, from token usage. */
export function estimateCostUsd(
  model: string,
  usage: { inputTokens?: number; outputTokens?: number } | undefined
): number {
  const price = MODEL_PRICES[model] || DEFAULT_PRICE;
  const input = usage?.inputTokens ?? 0;
  const output = usage?.outputTokens ?? 0;
  return (input / 1_000_000) * price.inputPerM + (output / 1_000_000) * price.outputPerM;
}

/** Privacy-preserving visitor key: raw IPs are never stored or logged. */
export function visitorKey(ip: string | null | undefined): string {
  return sha256Hex(`ask-tra:${ip || "unknown"}`).slice(0, 32);
}
