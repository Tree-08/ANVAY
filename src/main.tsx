import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownToLine,
  ArrowUpDown,
  ChartNoAxesColumn,
  ChevronRight,
  Database,
  FileText,
  FolderOpen,
  Inbox,
  Layers,
  Play,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Upload,
  X,
  TriangleAlert,
  Coins,
  PanelLeft,
  Files,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@xyflow/react/dist/style.css";
import "./style.css";
import {
  Case,
  State,
  Doc,
  api,
  receipts,
  money,
  amount,
  ready,
  waiting,
  download,
} from "./model";
import { Detail } from "./Detail";
import { Importer } from "./Importer";

function Logo() {
  return (
    <div className="logo">
      <svg
        viewBox="0 0 40 40"
        width="35"
        fill="none"
        strokeWidth="6.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path stroke="#8c8bff" d="M5 31 18 7 32 31H21" />
        <path stroke="#56d7cb" d="M35 9 22 32 16 22" />
      </svg>
      Anvay
    </div>
  );
}
export function Badge({ s }: { s: string }) {
  return (
    <span
      className={
        "badge " +
        (s === ready
          ? "teal"
          : s === "Confirmed"
            ? "green"
            : s === "Conflict" || s === "Rejected"
              ? "red"
              : s === "Ambiguous"
                ? "purple"
                : "gold")
      }
    >
      <i />
      {s}
    </span>
  );
}
function Counter({
  cases,
  field,
}: {
  cases: Case[];
  field: "gap" | "unapplied";
}) {
  const values: Record<string, number> = {};
  for (const c of cases)
    if (c.result[field])
      values[c.result.currency] =
        (values[c.result.currency] || 0) + c.result[field];
  return (
    <>
      {Object.entries(values).map(([k, v]) => (
        <div key={k}>
          <small>{k}</small> {amount(v)}
        </div>
      ))}
      {!Object.keys(values).length && "0.00"}
    </>
  );
}

function Queue({
  cases,
  open,
  start,
  upload,
}: {
  cases: Case[];
  open: (id: string) => void;
  start: () => void;
  upload: () => void;
}) {
  const [q, query] = useState(""),
    [tab, setTab] = useState(0),
    [sort, order] = useState("default"),
    [status, filter] = useState("");
  const tabs = [
    "All cases",
    "Needs attention",
    "Ready for review",
    "Confirmed",
  ];
  const lists = [
    cases,
    cases.filter(waiting),
    cases.filter((c) => c.result.status === ready),
    cases.filter((c) => c.decision === "Confirmed"),
  ];
  const selected = lists[tab].filter(
    (c) =>
      (!status || status === c.result.status) &&
      [c.title, c.buyer, c.id, ...c.records.map((i) => i.id)]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  if (sort !== "default")
    selected.sort((a, b) =>
      sort === "exporter"
        ? a.title.localeCompare(b.title)
        : sort === "gap"
          ? b.result.gap - a.result.gap
          : b.result.net - a.result.net,
    );
  const gap = cases.filter((c) => c.result.gap),
    cash = cases.filter((c) => c.result.unapplied);
  return (
    <>
      <div className="heading">
        <div>
          <h1>Work queue</h1>
          <p>Reconcile incoming payments against export invoices.</p>
        </div>
        <div className="actions">
          <button onClick={upload}>
            <Upload />
            Import files
          </button>
          <button className="primary" onClick={start}>
            <Play fill="currentColor" />
            Start demo
          </button>
        </div>
      </div>
      <div className="stats">
        <section>
          <span className="tile purple">
            <Layers />
          </span>
          <label>Needs attention</label>
          <strong>
            {lists[1].length} <small>of {cases.length} cases</small>
          </strong>
          <p>{lists[2].length} ready for review</p>
        </section>
        <section>
          <span className="tile gold">
            <TriangleAlert />
          </span>
          <label>Unexplained difference</label>
          <strong>
            <Counter cases={cases} field="gap" />
          </strong>
          <p>Across {gap.length} payment groups</p>
        </section>
        <section>
          <span className="tile blue">
            <Coins />
          </span>
          <label>Unapplied cash</label>
          <strong>
            <Counter cases={cases} field="unapplied" />
          </strong>
          <p>Across {cash.length} cases</p>
        </section>
      </div>
      <section className="queue">
        <div className="tabs">
          {tabs.map((t, i) => (
            <button
              className={tab === i ? "active" : ""}
              key={t}
              onClick={() => {
                setTab(i);
                filter("");
              }}
            >
              {t} <b>{lists[i].length}</b>
            </button>
          ))}
        </div>
        <div className="tools">
          <div className="search">
            <Search />
            <input
              aria-label="Search cases"
              placeholder="Search exporter, buyer or reference"
              value={q}
              onChange={(e) => query(e.target.value)}
            />
            {q && (
              <button aria-label="Clear search" onClick={() => query("")}>
                <X />
              </button>
            )}
          </div>
          <div className="actions">
            <label className="select">
              <SlidersHorizontal />
              <select
                aria-label="Filter status"
                value={status}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">All statuses</option>
                {Array.from(
                  new Set(lists[tab].map((c) => c.result.status)),
                ).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label className="select">
              <ArrowUpDown />
              <select
                aria-label="Sort cases"
                value={sort}
                onChange={(e) => order(e.target.value)}
              >
                <option value="default">Sort by</option>
                <option value="net">Net ↓</option>
                <option value="gap">Gap ↓</option>
                <option value="exporter">Name A–Z</option>
              </select>
            </label>
          </div>
        </div>
        <div className="grid head">
          <span>Exporter / Buyer</span>
          <span>Receipt</span>
          <span>Net received</span>
          <span>Difference</span>
          <span>Status</span>
          <span />
        </div>
        {selected.map((c) => {
          const r = c.result,
            p = receipts(c);
          return (
            <button
              key={c.id}
              className="grid row"
              aria-label={"Open " + c.title}
              onClick={() => open(c.id)}
            >
              <span className="company">
                <span className={"avatar color" + (Number(c.id.slice(-1)) % 5)}>
                  {c.title
                    .split(" ")
                    .map((x) => x[0])
                    .slice(0, 2)
                    .join("")}
                </span>
                <span>
                  {c.title}
                  <small>{c.buyer}</small>
                </span>
              </span>
              <span>
                {p[0]?.id || "No receipt"}
                {p.length > 1 ? " +" + (p.length - 1) : ""}
                <small>
                  {p[0] &&
                    new Date(p[0].date + "T00:00:00").toLocaleDateString(
                      "en-GB",
                      { day: "numeric", month: "short", year: "numeric" },
                    )}
                </small>
              </span>
              <span>{money(r.net, r.currency)}</span>
              <span
                className={
                  r.gap || (r.unapplied && r.links.length) ? "warn" : ""
                }
              >
                {r.gap
                  ? money(r.gap, r.currency)
                  : r.unapplied && r.links.length
                    ? "+" + amount(r.unapplied)
                    : r.links.length
                      ? "0.00"
                      : "—"}
              </span>
              <span>
                <Badge s={r.status} />
              </span>
              <ChevronRight />
            </button>
          );
        })}
        {!selected.length && (
          <div className="empty">
            <FolderOpen />
            <h3>No matching cases</h3>
            <button
              onClick={() => {
                query("");
                filter("");
                setTab(0);
              }}
            >
              Clear filters
            </button>
          </div>
        )}
        <footer>
          Showing {selected.length} of {cases.length} cases
        </footer>
      </section>
    </>
  );
}
function Performance() {
  const [data, set] = useState<any>(null);
  useEffect(() => {
    api("benchmark").then(set);
  }, []);
  return (
    <>
      <h1>Performance</h1>
      <p>Reproducible synthetic evaluation · matching only</p>
      <section className="pad">
        {!data ? (
          <p>Run python -m anvay.benchmark to generate results.</p>
        ) : (
          <>
            <h2>{data.count.toLocaleString()} incoming payments</h2>
            <p>
              Seed {data.seed} · {data.hardware} · {data.timestamp}
            </p>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th>Anvay</th>
                    <th>Exact baseline</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.keys(data.engine).map((k) => (
                    <tr key={k}>
                      <td>{k}</td>
                      {[data.engine, data.baseline].map((m, i) => (
                        <td key={i}>{m[k] ?? "—"}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <h3>Interpretation</h3>
            <p>{data.method}</p>
            <p>{data.limits}</p>
            <p>
              {data.records.toLocaleString()} records · input parsing and
              normalization {data.parse_seconds} seconds · OCR excluded
            </p>
            <a href="/api/benchmark" download="benchmark.json">
              Download results
            </a>
          </>
        )}
      </section>
    </>
  );
}
function App() {
  const [state, set] = useState<State>(),
    [page, go] = useState(location.hash.slice(1) || "queue"),
    [modal, show] = useState(""),
    [doc, edit] = useState<Doc>(),
    [error, fail] = useState(""),
    [nav, toggle] = useState(false),
    [busy, lock] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  function refresh() {
    return api("cases")
      .then(set)
      .catch((e) => fail(e.message));
  }
  useEffect(() => {
    refresh();
    window.onhashchange = () => {
      go(location.hash.slice(1) || "queue");
      window.scrollTo(0, 0);
      toggle(false);
      fail("");
    };
  }, []);
  useEffect(() => {
    if (modal) dialog.current?.showModal();
    else dialog.current?.close();
  }, [modal]);
  const cases = state?.cases || [],
    c = cases.find((i) => i.id === page);
  function open(id: string) {
    location.hash = id;
    toggle(false);
  }
  function close() {
    show("");
    edit(undefined);
    fail("");
  }
  function upload(d?: Doc) {
    edit(d);
    show("import");
  }
  async function mutate(action: string, extra: object = {}) {
    if (busy) return;
    lock(true);
    fail("");
    try {
      const next =
        action === "reset"
          ? await api("demo/reset", {})
          : await api("cases/" + (c?.id || "new"), {
              action,
              version: c?.version || "",
              ...extra,
            });
      await refresh();
      close();
      if (next.id !== page) open(next.id || "queue");
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  const errorView = error && (
    <div role="alert" className="alert">
      {error}{" "}
      <button
        onClick={() => {
          close();
          refresh();
        }}
      >
        Reload data
      </button>
    </div>
  );
  return (
    <div className={"app " + (nav ? "expanded" : "")}>
      <aside>
        <Logo />
        <div className="navlabel">Workspace</div>
        {[
          ["queue", "Work queue", Inbox],
          ["files", "Documents", Files],
          ["performance", "Performance", ChartNoAxesColumn],
        ].map(([id, label, Icon]) => (
          <button
            key={String(id)}
            onClick={() => open(String(id))}
            className={(c ? "queue" : page) === id ? "active" : ""}
          >
            <Icon />
            {String(label)}
            {id === "queue" && <b>{cases.length}</b>}
          </button>
        ))}
        <div className="spacer" />
        <a href="/samples/anvay-pack.zip" download>
          <ArrowDownToLine />
          Sample pack
        </a>
        <button onClick={() => show("reset")}>
          <RotateCcw />
          Reset demo
        </button>
        <div className="analyst">
          <span className="avatar">AN</span>
          <div>
            Analyst<small>Local workspace</small>
          </div>
        </div>
      </aside>
      {nav && (
        <button
          aria-label="Close navigation"
          className="scrim"
          onClick={() => toggle(false)}
        />
      )}
      <div className="body">
        <header>
          <button aria-label="Toggle navigation" onClick={() => toggle(!nav)}>
            <PanelLeft />
          </button>
          <span className="crumb">
            Operations
            <ChevronRight />
          </span>
          {c
            ? "Case review"
            : page === "queue"
              ? "Work queue"
              : page === "files"
                ? "Documents"
                : "Performance"}
          <span className="synthetic">
            <Database /> Synthetic demo data
          </span>
        </header>
        <main aria-busy={busy}>
          {!modal && errorView}
          {!state ? (
            "Loading workspace…"
          ) : c ? (
            <Detail
              key={c.id}
              c={c}
              mutate={mutate}
              upload={upload}
              busy={busy}
            />
          ) : page === "performance" ? (
            <Performance />
          ) : page === "files" ? (
            <>
              <div className="heading">
                <div>
                  <h1>Documents</h1>
                  <p>Source files by case · stored locally</p>
                </div>
                <button onClick={() => upload()}>
                  <Upload />
                  Import files
                </button>
              </div>
              <section className="pad">
                {cases.map((c) => (
                  <div className="fileline" key={c.id}>
                    <button onClick={() => open(c.id)}>
                      {c.title}
                      <ChevronRight />
                    </button>
                    {c.docs.map((d) => (
                      <a key={d.digest} href={download(c, d)}>
                        <FileText />
                        {d.name}
                      </a>
                    ))}
                  </div>
                ))}
              </section>
            </>
          ) : (
            <Queue
              cases={cases}
              open={open}
              start={() => open("901")}
              upload={() => upload()}
            />
          )}
        </main>
      </div>
      <dialog ref={dialog} onCancel={close}>
        <button className="close" aria-label="Close dialog" onClick={close}>
          <X />
        </button>
        {modal === "reset" ? (
          <>
            <h2>Reset synthetic cases?</h2>
            <p>
              Demo decisions, changes and uploads will be replaced. Independent
              local cases stay intact.
            </p>
            <button className="primary" onClick={() => mutate("reset")}>
              Reset synthetic cases
            </button>
          </>
        ) : modal && state ? (
          <Importer c={c} doc={doc} state={state} mutate={mutate} busy={busy} />
        ) : null}
        {errorView}
      </dialog>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
