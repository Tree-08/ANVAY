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
  Mutate,
  money,
  amount,
  receipts,
  url,
  download,
  ready,
} from "./model";
import { Badge } from "./main";

function Graph({ c, inspect }: { c: Case; inspect: (ids: string[]) => void }) {
  const r = c.result;
  const [table, toggle] = useState(matchMedia("(max-width: 750px)").matches);
  const inv = c.records.filter((e) => e.kind === "invoice"),
    pay = receipts(c);
  const nodes: Node[] = [],
    edges: Edge[] = [];
  const paths = new Map<string, string[]>();
  const committed = c.decision === "Confirmed";
  const links = r.links.length
    ? r.links
    : r.alternatives.flatMap((a) => a.links);
  const h = Math.max(inv.length, pay.length, 1) * 105;
  for (const [side, rows] of [inv, pay].entries())
    rows.forEach((e, i) => {
      let sub = side
        ? "Bank credit"
        : e.bills
            .map((b) => b + (r.missing.includes(b) ? " missing" : ""))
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
  links.forEach((o, n) => {
    const mid = "m" + n;
    const alt = !r.links.length;
    const label = alt
      ? "Option " + (n + 1)
      : committed
        ? "Confirmed"
        : c.decision || "Proposed";
    const y = ((n + 0.5) * h) / links.length - 34;
    const ids = [...o.documents, ...o.refs, o.receipt];
    paths.set(mid, ids);
    nodes.push({
      id: mid,
      position: { x: 257, y },
      targetPosition: Position.Left,
      sourcePosition: Position.Right,
      className: "groupnode",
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
        style: {
          stroke: committed ? "#088678" : "#7879cd",
          strokeWidth: 2,
          strokeDasharray: committed ? "" : "6 4",
        },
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
                            (b) =>
                              b + (r.missing.includes(b) ? " missing" : ""),
                          )
                          .join(", ")
                      : links
                          .filter((o) => o.receipt === e.id)
                          .map((o) =>
                            o.refs
                              .map(
                                (i) =>
                                  i +
                                  (o.cash[i]
                                    ? " (" + amount(o.cash[i]) + ")"
                                    : ""),
                              )
                              .join(" + "),
                          )
                          .join(" or ") || "Unmatched"}
                  </td>
                  <td>{money(e.amount, e.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="flow">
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
        {committed
          ? "Solid links · confirmed locally"
          : r.alternatives.length && !r.links.length
            ? "Alternatives only · no allocation"
            : "Dashed links · " + (c.decision || "proposed")}
        . Select a record or link to inspect evidence.
      </footer>
    </section>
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
    [note, reason] = useState("");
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
  const quote = (d: Doc, i: number) => {
    const row = d.rows[i],
      id = (row.edited || row.raw).id?.toUpperCase();
    return (
      <div className="quote" key={i}>
        <div className="sectionhead">
          <small>
            {row.where}
            {row.excluded ? " · excluded from reconciliation" : ""}
          </small>
          {!c.decision && (
            <button
              disabled={busy}
              onClick={() =>
                mutate(row.excluded ? "restore" : "exclude", {
                  digest: d.digest,
                  index: i,
                })
              }
            >
              {row.excluded ? "Restore row" : "Exclude row"}
            </button>
          )}
        </div>
        <pre>
          {row.quote.split("\n").map((l, n) => (
            <div key={n}>
              {!row.excluded &&
              feeIds.includes(id) &&
              /amount|deduct|fee/i.test(l) ? (
                <mark>{l}</mark>
              ) : (
                l
              )}
            </div>
          ))}
        </pre>
        {row.edited &&
          JSON.stringify(row.edited) !== JSON.stringify(row.raw) && (
            <p>
              Reviewed fields ·{" "}
              {Object.entries(row.edited)
                .filter(([, v]) => v)
                .map(([k, v]) => k + " = " + v)
                .join(" · ")}
            </p>
          )}
      </div>
    );
  };
  let message =
    r.flags[0] ||
    (r.status === "Ambiguous"
      ? "The same payment fits multiple invoice sets. Only buyer evidence can distinguish them."
      : r.gap
        ? "A bank deduction or a short payment could explain the gap. Only documented deductions count."
        : r.unapplied
          ? "Excess cash remains available. Check the buyer’s instructions."
          : r.missing.length
            ? "Cash reconciles. Shipping evidence is still missing."
            : r.links.length
              ? "Cash and documented adjustments cover the selected invoices. Check the sources before confirming."
              : "Add the source records to begin.");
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
          ["Documented fees", r.fee],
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
                        <label>
                          Option {i + 1} · match score {a.score}
                        </label>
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
                      · Match score {o.score}
                    </p>
                    {Object.entries(o.cash).map(([i, n]) => (
                      <p key={i}>
                        Cash to {i} · {fmt(n)}
                      </p>
                    ))}
                    {!Object.keys(o.cash).length && (
                      <p>Group only. Invoice-level cash split unknown.</p>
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
                  <button onClick={() => mutate("reconcile")}>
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
              {[...c.docs].reverse().map((d) => {
                const rows = d.rows.map((row, i) =>
                  !focus.length ||
                  focus.includes((row.edited || row.raw).id?.toUpperCase())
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
              <button onClick={() => mutate("reopen")}>Reopen case</button>
            ) : (
              <>
                {isReady && (
                  <button
                    disabled={busy}
                    className="primary"
                    onClick={() => mutate("confirm", { note })}
                  >
                    <Check />
                    Confirm match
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
                        onClick={() => mutate("simulate")}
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
                      mutate("request", {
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
                <details>
                  <summary>Decision note or request</summary>
                  <textarea
                    placeholder="Optional details"
                    maxLength={250}
                    value={note}
                    onChange={(e) => reason(e.target.value)}
                  />
                </details>
                <button
                  className="reject"
                  onClick={() => mutate("reject", { note })}
                >
                  <X />
                  Reject proposal
                </button>
              </>
            )}
          </section>
          <section className="pad balances">
            <h2>Balance check</h2>
            {!!r.fee && (
              <p>
                {fmt(r.net - r.unapplied)} cash + {fmt(r.fee)} fee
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
