export type Fields = Record<string, string>;
export type Doc = {
  digest: string;
  name: string;
  method: string;
  rows: {
    raw: Fields;
    excluded?: boolean;
    edited?: Fields;
    quote: string;
    where: string;
  }[];
};
export type RecordRow = {
  id: string;
  kind: string;
  bills: string[];
  refs: string[];
  currency: string;
  amount: number;
  date: string;
  payer: string;
  receipt: string;
  type: string;
};
export type Link = {
  receipt: string;
  refs: string[];
  cash: Record<string, number>;
  documents: string[];
  net: number;
  applied: number;
  fee: number;
  discount: number;
  score: number;
  explicit: boolean;
};
export type Case = {
  id: string;
  title: string;
  buyer: string;
  version: string;
  demo: boolean;
  decision: string;
  request: string;
  docs: Doc[];
  records: RecordRow[];
  events: { at: string; role: string; text: string }[];
  result: {
    status: string;
    action: string;
    currency: string;
    base: string;
    net: number;
    gross: number;
    fee: number;
    discount: number;
    gap: number;
    explained: number;
    unapplied: number;
    outstanding: number;
    unused: string[];
    links: Link[];
    alternatives: { links: Link[]; score: number }[];
    missing: string[];
    flags: string[];
    notes: string[];
  };
};
export type State = { cases: Case[]; ocr: boolean; fields: Fields };
export type Mutate = (action: string, extra?: object) => Promise<void>;
export const amount = (n: number) =>
  Math.floor(n / 100).toLocaleString("en-US") +
  "." +
  String(n % 100).padStart(2, "0");
export const money = (v: number, c = "USD") => c + " " + amount(v);
export const receipts = (c: Case) =>
  c.records.filter((i) => i.kind === "receipt");
export const ready = "Ready for review";
export const waiting = (c: Case) =>
  c.decision !== "Confirmed" && c.result.status !== ready;
export const url = (c: Case) => "/api/cases/" + c.id;
export const download = (c: Case, d: Doc) => url(c) + "/evidence/" + d.digest;
export async function api(path: string, body?: object) {
  const res = await fetch(
    "/api/" + path,
    body
      ? body instanceof FormData
        ? { method: "POST", body }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
      : undefined,
  );
  if (!res.ok)
    throw Error((await res.json()).detail || "Could not process request");
  return res.json();
}
