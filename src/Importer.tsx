import { useState } from "react";
import { FileUp, Download } from "lucide-react";
import { Case, Doc, Fields, State, api, Mutate, download } from "./model";

export function Importer({
  c,
  doc,
  state,
  mutate,
  busy,
}: {
  c?: Case;
  doc?: Doc;
  state: State;
  mutate: Mutate;
  busy: boolean;
}) {
  const [source, set] = useState(doc),
    [token, save] = useState(""),
    [error, fail] = useState(""),
    [loading, load] = useState(false),
    [preview, show] = useState("");
  const initial = (d?: Doc) =>
    d?.rows.map((r) => ({
      ...(r.edited || r.raw),
      kind: (r.edited || r.raw).kind?.toLowerCase() || "",
    })) || [];
  const [rows, update] = useState<Fields[]>(initial(doc));
  async function upload(file?: File) {
    if (!file) return;
    load(true);
    fail("");
    try {
      const form = new FormData();
      form.append("file", file);
      const data = await api("imports", form);
      set(data.doc);
      save(data.token);
      update(initial(data.doc));
      if (file.type.startsWith("image/")) show(URL.createObjectURL(file));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      load(false);
    }
  }
  return (
    <>
      <h2>{doc ? "Correct fields" : c ? "Add evidence" : "Import files"}</h2>
      <p>
        {c
          ? c.title + " · " + c.id + (c.demo ? " · cleared on demo reset" : "")
          : "Start a separate local case with one file. Add further documents inside it."}
      </p>
      {!source ? (
        <>
          <label
            className="drop"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              upload(e.dataTransfer.files[0]);
            }}
          >
            <FileUp />
            {loading ? "Reading document…" : "Drop a file or browse"}
            <small>CSV, PDF, PNG or JPEG · up to 4 MB</small>
            <input
              aria-label="Choose file"
              disabled={loading}
              type="file"
              accept=".csv,.pdf,.png,.jpg,.jpeg"
              onChange={(e) => upload(e.target.files?.[0])}
            />
          </label>
          <p>
            {state.ocr
              ? "Local OCR enabled. Review all extracted values."
              : "OCR unavailable. Enter scanned fields manually."}{" "}
            Use synthetic files only.
          </p>
          <a href="/samples/anvay-pack.zip">
            <Download />
            Samples and CSV templates
          </a>
          {c?.id === "901" && (
            <div className="fileline">
              {["150", "100", "other"].map((n) => (
                <a href={"/samples/charge-" + n + ".pdf"} key={n} download>
                  charge-{n}.pdf
                </a>
              ))}
            </div>
          )}
          {c?.id === "909" && (
            <a href="/samples/relation-909.pdf" download>
              Payment agent authorisation
            </a>
          )}
          {c?.id === "902" && (
            <a href="/samples/advice-902.pdf" download>
              Buyer advice
            </a>
          )}
        </>
      ) : (
        <>
          <h3>
            {source.name} · {source.method}
          </h3>
          <p>
            Check each row against the original. A value the document does not
            show needs your explanation before it counts.
          </p>
          {preview && (
            <img style={{ width: "100%" }} src={preview} alt="Uploaded scan" />
          )}
          {doc && c && <a href={download(c, doc)}>Download original</a>}
          <div className="reviewfields">
            {rows.map((row, i) => {
              function edit(k: string, v: string) {
                update(
                  rows.map((r, j) =>
                    i === j
                      ? k === "kind"
                        ? { kind: v }
                        : { ...r, [k]: v }
                      : r,
                  ),
                );
              }
              return (
                <div key={i}>
                  <h3>{source.rows[i].where}</h3>
                  <pre>
                    {source.rows[i].quote ||
                      "No text detected. Transcribe the source manually."}
                  </pre>
                  <div className="fields">
                    <label>
                      kind
                      <select
                        value={row.kind}
                        onChange={(e) => edit("kind", e.target.value)}
                      >
                        <option value="">Choose…</option>
                        {Object.keys(state.fields).map((k) => (
                          <option key={k}>{k}</option>
                        ))}
                      </select>
                    </label>
                    {state.fields[row.kind]?.split(" ").map((k) => (
                      <label key={k}>
                        {k}
                        <input
                          value={row[k] || ""}
                          onChange={(e) => edit(k, e.target.value)}
                        />
                      </label>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
          <button
            disabled={busy}
            className="primary"
            onClick={() =>
              mutate(doc ? "correct" : "import", {
                token,
                digest: source.digest,
                rows,
              })
            }
          >
            {doc ? "Save corrections" : "Commit reviewed fields"}
          </button>
        </>
      )}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </>
  );
}
