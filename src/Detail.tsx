import { useState } from "react";
import {
  ReactFlow,
  Controls,
  Background,
  Position,
  Node,
  Edge,
} from "@xyflow/react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Download,
  FileText,
  GitFork,
  History,
  Link2,
  MailPlus,
  RefreshCw,
  Table2,
  Upload,
  X,
} from "lucide-react";
import {
  Case,
  Doc,
  Link,
  Mutate,
  money,
  amount,
  receipts,
  url,
  download,
  ready,
} from "./model";
import { Badge } from "./Badge";

function Graph({ c, inspect }: { c: Case; inspect: (ids: string[]) => void }) {
  const r = c.result;
  const [table, toggle] = useState(matchMedia("(max-width: 750px)").matches);
  const inv = c.records.filter((e) => e.kind === "invoice"),
    pay = receipts(c);
  const nodes: Node[] = [],
    edges: Edge[] = [];
  const paths = new Map<string, string[]>();
  const committed = c.decision === "Confirmed";
  const drawn: { o: Link; options: number[] }[] = r.links.map((o) => ({
    o,
    options: [],
  }));
  // One link can belong to several options. Draw it once and name them all.
  const seen = new Map<string, number[]>();
  r.alternatives.forEach((a, n) =>
    a.links.forEach((o) => {
      const key = o.receipt + ">" + o.refs.join("+");
      if (seen.has(key)) seen.get(key)!.push(n + 1);
      else {
        seen.set(key, [n + 1]);
        drawn.push({ o, options: seen.get(key)! });
      }
    }),
  );
  const title = (options: number[]) =>
    options.length
      ? "Option " + options.join(", ")
      : committed
        ? "Confirmed"
        : c.decision || "Proposed";
  const h = Math.max(inv.length, pay.length, drawn.length, 1) * 105;
  for (const [side, rows] of [inv, pay].entries())
    rows.forEach((e, i) => {
      let sub = side
        ? "Bank credit"
        : e.bills
            .map((b) => b + (r.absent.includes(b) ? " missing" : ""))
            .join(", ");
      nodes.push({
        id: side + e.id,
        position: { x: side * 530, y: ((i + 0.5) * h) / rows.length - 39 },
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        className: side ? "payment" : "invoice",
        data: {
          label: (
            <>
              <b>{e.id}</b>
              <span>{money(e.amount, e.currency)}</span>
              <small>{sub || "Invoice"}</small>
            </>
          ),
        },
      });
      paths.set(side + e.id, [e.id, ...e.bills]);
    });
  drawn.forEach(({ o, options }, n) => {
    const mid = "m" + n;
    const alt = options.length > 0;
    const label = title(options);
    const y = ((n + 0.5) * h) / drawn.length - 34;
    const ids = [...o.documents, ...o.refs, o.receipt];
    paths.set(mid, ids);
    nodes.push({
      id: mid,
      position: { x: 257, y },
      targetPosition: Position.Left,
      sourcePosition: Position.Right,
      className: "groupnode" + (alt ? " option" : ""),
      ariaLabel: `${label} · ${o.receipt} to ${o.refs.join(" and ")}. Open evidence`,
      data: {
        label: (
          <>
            <b>{label}</b>
            <span>{money(o.applied, r.currency)}</span>
            <small>
              {o.fee
                ? " + " + amount(o.fee) + " fee"
                : o.discount
                  ? " + " + amount(o.discount) + " discount"
                  : o.cash && Object.keys(o.cash).length
                    ? "Cash allocated"
                    : o.interchangeable
                      ? "Any order"
                      : "Group only"}
            </small>
          </>
        ),
      },
    });
    function add(source: string, target: string, label?: string) {
      const id = source + "_" + target;
      paths.set(id, ids);
      edges.push({
        id,
        source,
        target,
        label,
        interactionWidth: 24,
        ariaLabel: `${title(options)} link. Open evidence for ${o.receipt}`,
        style: alt
          ? { stroke: "#b9741a", strokeWidth: 2, strokeDasharray: "2 5" }
          : committed
            ? { stroke: "#088678", strokeWidth: 2.5 }
            : { stroke: "#6d63d8", strokeWidth: 2, strokeDasharray: "8 4" },
        labelStyle: { fontSize: 11 },
      });
    }
    o.refs.forEach((i) =>
      add(
        "0" + i,
        mid,
        o.cash[i] && o.refs.length > 1 ? amount(o.cash[i]) : undefined,
      ),
    );
    add(mid, "1" + o.receipt);
  });
  return (
    <section className="graph">
      <div className="sectionhead">
        <h2>Payment map</h2>
        <button onClick={() => toggle(!table)}>
          {table ? <GitFork /> : <Table2 />}
          {table ? "Graph" : "Table"}
        </button>
      </div>
      {table ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Record</th>
                <th>Links</th>
                <th>Amount</th>
              </tr>
            </thead>
            <tbody>
              {[...inv, ...pay].map((e) => (
                <tr key={e.kind + e.id}>
                  <td>
                    <button onClick={() => inspect([e.id])}>{e.id}</button>
                  </td>
                  <td>
                    {e.kind === "invoice"
                      ? e.bills
                          .map(
                            (b) => b + (r.absent.includes(b) ? " missing" : ""),
                          )
                          .join(", ")
                      : drawn.some(({ o }) => o.receipt === e.id)
                        ? drawn
                            .filter(({ o }) => o.receipt === e.id)
                            .map(({ o, options }) => (
                              <button
                                className="linkrow"
                                key={o.refs.join()}
                                onClick={() =>
                                  inspect([
                                    ...o.documents,
                                    ...o.refs,
                                    o.receipt,
                                  ])
                                }
                              >
                                {title(options)} ·{" "}
                                {o.refs
                                  .map(
                                    (i) =>
                                      i +
                                      (o.cash[i]
                                        ? " (" + amount(o.cash[i]) + ")"
                                        : ""),
                                  )
                                  .join(" + ")}
                              </button>
                            ))
                        : "Unmatched"}
                  </td>
                  <td>{money(e.amount, e.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          className="flow"
          onKeyDown={(e) => {
            const id = (e.target as Element)
              .closest?.("[data-id]")
              ?.getAttribute("data-id");
            if (id && paths.has(id) && (e.key === "Enter" || e.key === " ")) {
              e.preventDefault();
              inspect(paths.get(id) || []);
            }
          }}
        >
          <ReactFlow
            key={c.version}
            nodes={nodes}
            edges={edges}
            onNodeClick={(_, n) => inspect(paths.get(n.id) || [])}
            onEdgeClick={(_, e) => inspect(paths.get(e.id) || [])}
            fitView
            fitViewOptions={{ padding: 0.09, maxZoom: 1.15 }}
            minZoom={0.1}
            nodesDraggable={false}
            nodesConnectable={false}
            zoomOnScroll={false}
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={17} color="#d5dbe7" />
            <Controls
              position="top-right"
              orientation="horizontal"
              showInteractive={false}
            />
          </ReactFlow>
        </div>
      )}
      <footer>
        {[
          r.links.length > 0 &&
            (committed
              ? "Solid green · confirmed locally"
              : "Dashed purple · " + (c.decision || "proposed").toLowerCase()),
          r.alternatives.length > 0 && "Dotted amber · option, not selected",
        ]
          .filter(Boolean)
          .join(". ") || "No links"}
        . Select a record or link to inspect evidence.
      </footer>
    </section>
  );
}

type Row = Doc["rows"][number];
const rowId = (row: Row) => (row.edited || row.raw).id?.toUpperCase() || "";
const origins = {
  source: "Read from the document",
  found: "Typed, and the document states it",
  changed: "Changed",
  missing: "Not in the document",
  chosen: "Chosen by the analyst",
};
/** Values that prove a deduction. */
const PROOF = ["amount", "currency", "receipt", "source", "type"];

/** Mark the exact characters a value was read from. */
function marked(row: Row, fee: boolean) {
  const spans = Object.entries(row.marks || {})
    .filter(([k]) => fee && PROOF.includes(k))
    .flatMap(([, v]) => v)
    .sort((a, b) => a[0] - b[0]);
  const out = [];
  let at = 0;
  for (const [begin, end] of spans) {
    if (begin < at) continue;
    out.push(row.quote.slice(at, begin));
    out.push(<mark key={begin}>{row.quote.slice(begin, end)}</mark>);
    at = end;
  }
  return [...out, row.quote.slice(at)];
}

function Quote({
  row,
  fee,
  locked,
  busy,
  act,
}: {
  row: Row;
  fee: boolean;
  locked: boolean;
  busy: boolean;
  act: (action: string, note?: string) => Promise<boolean>;
}) {
  const [how, explain] = useState("");
  const used = row.edited || row.raw,
    origin = row.origin || {};
  const typed = Object.keys(origin).some((k) => origin[k] !== "source"),
    unproven = Object.keys(origin).some((k) =>
      ["changed", "missing"].includes(origin[k]),
    );
  return (
    <div className="quote">
      <div className="sectionhead">
        <small>
          {row.where}
          {row.excluded ? " · excluded from reconciliation" : ""}
        </small>
        {!locked && (
          <button
            disabled={busy}
            onClick={() => act(row.excluded ? "restore" : "exclude")}
          >
            {row.excluded ? "Restore row" : "Exclude row"}
          </button>
        )}
      </div>
      <pre>
        {row.quote
          ? marked(row, fee && !row.excluded)
          : "No text was found in this document."}
      </pre>
      {typed && (
        <div className="scroll">
          <table className="origins">
            <thead>
              <tr>
                <th>Field</th>
                <th>Value in use</th>
                <th>Where it comes from</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(origin).map(([k, o]) => (
                <tr key={k} className={o}>
                  <td>{k}</td>
                  <td>{used[k] || "blank"}</td>
                  <td>
                    {origins[o]}
                    {o === "changed" &&
                      " · document says " + (row.raw[k] || "nothing")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {unproven && !row.excluded && (
        <div className="request">
          {row.vouched ? (
            "An analyst vouched for the values the document does not show. See the timeline for the reason."
          ) : (
            <>
              The document does not show every value in use. Correct the fields,
              exclude the row, or state how you checked them.
              {!locked && (
                <>
                  <textarea
                    aria-label="How you checked these values"
                    placeholder="How did you check these values?"
                    maxLength={250}
                    value={how}
                    onChange={(e) => explain(e.target.value)}
                  />
                  <button
                    disabled={busy || !how.trim()}
                    onClick={async () => {
                      if (await act("vouch", how)) explain("");
                    }}
                  >
                    Vouch for these values
                  </button>
                </>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function Detail({
  c,
  mutate,
  upload,
  busy,
}: {
  c: Case;
  mutate: Mutate;
  upload: (d?: Doc) => void;
  busy: boolean;
}) {
  const [tab, set] = useState(0),
    [focus, select] = useState<string[]>([]),
    [note, reason] = useState(""),
    [open, accept] = useState(false);
  const r = c.result,
    fmt = (v: number) => money(v, r.currency),
    isReady = r.status === ready;
  const feeIds = c.records
    .filter(
      (e) =>
        e.kind === "adjustment" &&
        r.links.some((o) => o.documents.includes(e.id)),
    )
    .map((e) => e.id);
  function inspect(ids: string[] = []) {
    select(ids);
    set(1);
    window.scrollTo(0, 0);
  }
  async function send(action: string, extra: object = {}) {
    if (await mutate(action, { note, ...extra })) {
      reason("");
      accept(false);
    }
  }
  const quote = (d: Doc, i: number) => (
    <Quote
      key={i}
      row={d.rows[i]}
      fee={feeIds.includes(rowId(d.rows[i]))}
      locked={!!c.decision}
      busy={busy}
      act={(action, note) =>
        mutate(action, { digest: d.digest, index: i, ...(note && { note }) })
      }
    />
  );
  let message =
    r.flags[0] ||
    (r.unverified.length
      ? "Some values were typed in and are not in the source document. Typed deductions are not counted. Open Evidence to correct, exclude or vouch for them."
      : r.status === "Ambiguous"
        ? r.alternatives.length === 1
          ? "The amount fits a large bundle of invoices. That is too weak to propose without references."
          : "The same payment fits multiple invoice sets. Only buyer evidence can distinguish them."
        : r.gap
          ? "A bank deduction or a short payment could explain the gap. Only documented deductions count."
          : r.unapplied
            ? "Excess cash remains available. Check the buyer’s instructions."
            : r.missing.length
              ? "Cash reconciles. Shipping evidence is still missing."
              : r.links.length
                ? "Cash and documented adjustments cover the selected invoices. Check the sources before confirming."
                : "Add the source records to begin.");
  const left = [
    r.gap && fmt(r.gap) + " unexplained",
    r.unapplied && fmt(r.unapplied) + " unapplied",
  ]
    .filter(Boolean)
    .join(" and ");
  const simulated =
    (c.id === "901" && !r.fee) || (c.id === "902" && r.status === "Ambiguous");
  return (
    <>
      <div className="back">
        <a href="#queue">
          <ArrowLeft />
          Work queue
        </a>
        <ChevronRight />
        Case {c.id} · {c.demo ? "Synthetic" : "Local import"}
      </div>
      <div className="heading">
        <div>
          <div className="actions">
            <h1>{c.title}</h1>
            <Badge s={r.status} />
          </div>
          <p>
            {c.buyer} ·{" "}
            {receipts(c)
              .map((e) => e.id)
              .join(" + ") || "No receipt"}
          </p>
        </div>
        <div className="actions">
          <a className="btn" href={url(c) + "/report/csv"}>
            <Download />
            CSV
          </a>
          <a className="btn" href={url(c) + "/report/pdf"}>
            <Download />
            PDF report
          </a>
          {!c.decision && (
            <button className="primary" onClick={() => upload()}>
              <Upload />
              Add evidence
            </button>
          )}
        </div>
      </div>
      <section className="summary">
        {[
          ["Net received", r.net],
          ["Documented fees", r.fee - r.fee_vouched],
          ...(r.fee_vouched ? [["Vouched fees", r.fee_vouched]] : []),
          ...(r.discount ? [["Discounts", r.discount]] : []),
          ["Explained", r.explained],
          ["Unexplained", r.gap],
        ].map(([t, v]) => (
          <div key={t}>
            <label>{t}</label>
            <strong className={t === "Unexplained" && v ? "warn" : ""}>
              {t === "Unexplained" && !r.links.length ? "—" : fmt(Number(v))}
            </strong>
          </div>
        ))}
      </section>
      <div className="layout">
        <div className="left">
          <div className="tabs">
            {["Overview", "Evidence", "Timeline"].map((t, i) => (
              <button
                key={i}
                className={tab === i ? "active" : ""}
                onClick={() => {
                  set(i);
                  select([]);
                }}
              >
                {t}
                {i > 0 && <b>{i === 1 ? c.docs.length : c.events.length}</b>}
              </button>
            ))}
          </div>
          {tab === 0 ? (
            <>
              {r.alternatives.length > 0 && (
                <section className="pad">
                  <h2>
                    {r.links.length
                      ? "Other candidates"
                      : "Competing explanations"}
                  </h2>
                  <div className="alternatives">
                    {r.alternatives.map((a, i) => (
                      <button
                        onClick={() =>
                          inspect(
                            a.links.flatMap((o) => [...o.refs, o.receipt]),
                          )
                        }
                        key={i}
                      >
                        <span className="optionlabel">
                          Option {i + 1} · match score {a.score}
                        </span>
                        {a.links.map((o) => (
                          <span key={o.receipt}>
                            {o.refs.join(" + ")}
                            <strong>{fmt(o.applied)}</strong>
                          </span>
                        ))}
                        <small>No selection</small>
                      </button>
                    ))}
                  </div>
                </section>
              )}
              <Graph c={c} inspect={inspect} />
              <section className="pad">
                <h2>Allocation detail</h2>
                {r.links.map((o) => (
                  <div className="allocation" key={o.receipt}>
                    <b>
                      {o.receipt} → {o.refs.join(" + ")}
                    </b>
                    <p>
                      {o.explicit
                        ? "Explicit invoice references"
                        : "Amount and counterparty"}{" "}
                      · Match score {o.score} · ranks options, not a probability
                    </p>
                    {Object.entries(o.cash).map(([i, n]) => (
                      <p key={i}>
                        Cash to {i} · {fmt(n)}
                      </p>
                    ))}
                    {!Object.keys(o.cash).length && (
                      <p>
                        {o.interchangeable
                          ? "Settled as a group. Pairing shown for display only."
                          : "Group only. Invoice-level cash split unknown."}
                      </p>
                    )}
                    <button
                      onClick={() =>
                        inspect([...o.documents, o.receipt, ...o.refs])
                      }
                    >
                      <Link2 />
                      Linked evidence
                    </button>
                  </div>
                ))}
                {!r.links.length && <p>No proposed allocation.</p>}
                {r.notes.map((t) => (
                  <p key={t}>{t}</p>
                ))}
                {!c.decision && (
                  <button disabled={busy} onClick={() => send("reconcile")}>
                    <RefreshCw />
                    Recompute
                  </button>
                )}
              </section>
            </>
          ) : tab === 1 ? (
            <>
              {focus.length > 0 && (
                <button onClick={() => select([])}>
                  Show all evidence <X />
                </button>
              )}
              {focus.length > 0 &&
                !c.docs.some((d) =>
                  d.rows.some((row) => focus.includes(rowId(row))),
                ) && (
                  <section className="pad">
                    <p>No document in this case supports that record yet.</p>
                  </section>
                )}
              {[...c.docs].reverse().map((d) => {
                const rows = d.rows.map((row, i) =>
                  !focus.length || focus.includes(rowId(row))
                    ? quote(d, i)
                    : null,
                );
                return (
                  rows.some(Boolean) && (
                    <section className="pad" key={d.digest}>
                      <div className="sectionhead">
                        <a href={download(c, d)}>
                          <FileText />
                          {d.name}
                        </a>
                        {!c.decision && (
                          <button onClick={() => upload(d)}>
                            Correct fields
                          </button>
                        )}
                      </div>
                      {rows}
                    </section>
                  )
                );
              })}
            </>
          ) : (
            <section className="pad">
              {[...c.events].reverse().map((e, i) => (
                <div className="event" key={i}>
                  <small>
                    {new Date(e.at).toLocaleString()} · {e.role}
                  </small>
                  {e.text}
                </div>
              ))}
            </section>
          )}
        </div>
        <div className="right">
          <section className="pad actionbox">
            {!!r.fee && (
              <button className="source-link" onClick={() => inspect(feeIds)}>
                <FileText />
                View deduction source
              </button>
            )}
            <label>{c.decision ? "Local decision" : "Next action"}</label>
            <h2>{c.decision || r.action}</h2>
            <p>
              {c.decision
                ? "Recorded locally. No banking action or regulatory filing."
                : message}
            </p>
            {c.decision ? (
              <button disabled={busy} onClick={() => send("reopen")}>
                Reopen case
              </button>
            ) : (
              <>
                {isReady && (
                  <button
                    disabled={busy}
                    className="primary"
                    onClick={() => send("confirm")}
                  >
                    <Check />
                    Confirm match
                  </button>
                )}
                {r.unverified.length > 0 && (
                  <button
                    onClick={() => inspect(r.unverified.map((u) => u.id))}
                  >
                    <FileText />
                    Check entered values
                  </button>
                )}
                {c.request && (
                  <div className="request">
                    <small>Requested locally</small>
                    {c.request}
                    {simulated && (
                      <button
                        className="primary"
                        disabled={busy}
                        onClick={() => send("simulate", { note: "" })}
                      >
                        Simulate {c.id === "901" ? "bank" : "buyer"} reply{" "}
                        <ArrowRight />
                      </button>
                    )}
                  </div>
                )}
                {!c.request && (
                  <button
                    disabled={busy}
                    className={isReady ? "" : "primary"}
                    onClick={() =>
                      send("request", {
                        note:
                          note.trim() ||
                          (isReady ? "Further supporting evidence" : r.action),
                      })
                    }
                  >
                    <MailPlus />
                    {isReady ? "Request more evidence" : "Request evidence"}
                  </button>
                )}
                {r.confirm === "partial" &&
                  (open ? (
                    <div className="request">
                      <small>Confirm with an open balance</small>
                      {left} stays open and is recorded with your reason.
                      <textarea
                        aria-label="Reason for the open balance"
                        placeholder="Why is this acceptable?"
                        maxLength={250}
                        value={note}
                        onChange={(e) => reason(e.target.value)}
                      />
                      <button
                        className="primary"
                        disabled={busy || !note.trim()}
                        onClick={() => send("confirm", { accept_open: true })}
                      >
                        <Check />
                        Confirm, leaving balance open
                      </button>
                      <button onClick={() => accept(false)}>Cancel</button>
                    </div>
                  ) : (
                    <button disabled={busy} onClick={() => accept(true)}>
                      <Check />
                      Confirm with open balance
                    </button>
                  ))}
                {!open && (
                  <details>
                    <summary>Decision note or request</summary>
                    <textarea
                      placeholder="Optional details"
                      maxLength={250}
                      value={note}
                      onChange={(e) => reason(e.target.value)}
                    />
                  </details>
                )}
                {r.links.length > 0 && (
                  <button
                    className="reject"
                    disabled={busy}
                    onClick={() => send("reject")}
                  >
                    <X />
                    Reject proposal
                  </button>
                )}
              </>
            )}
          </section>
          <section className="pad balances">
            <h2>Balance check</h2>
            {(!!r.fee || !!r.discount) && (
              <p>
                {fmt(r.net - r.unapplied)} cash
                {r.fee ? " + " + fmt(r.fee) + " fee" : ""}
                {r.discount ? " + " + fmt(r.discount) + " discount" : ""} ={" "}
                {fmt(r.explained)}
              </p>
            )}
            {[
              ["Selected invoices", fmt(r.gross)],
              ["Unapplied cash", fmt(r.unapplied)],
              ["Outstanding", money(r.outstanding, r.base)],
            ].map(([k, v]) => (
              <div key={k}>
                {k}
                <b>{v}</b>
              </div>
            ))}
            {r.unused.length > 0 && (
              <p>Outside selection · {r.unused.join(", ")}</p>
            )}
            {r.missing.length > 0 && (
              <p className="warn">Missing · {r.missing.join(", ")}</p>
            )}
            {[...r.limits, ...r.warnings].map((t) => (
              <p className="warn" key={t}>
                {t}
              </p>
            ))}
            {r.flags.slice(1).map((t) => (
              <p key={t}>{t}</p>
            ))}

            {r.notes.map((t) => (
              <p key={t}>{t}</p>
            ))}
          </section>
          <section className="pad">
            <label>Latest activity</label>
            <p>{c.events.at(-1)?.text}</p>
            <button
              onClick={() => {
                set(2);
                window.scrollTo(0, 0);
              }}
            >
              <History />
              View timeline
            </button>
          </section>
        </div>
      </div>
    </>
  );
}
