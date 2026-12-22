import { ready } from "./model";

const colors: Record<string, string> = {
  [ready]: "teal",
  Confirmed: "green",
  Conflict: "red",
  Rejected: "red",
  Ambiguous: "purple",
};
export function Badge({ s }: { s: string }) {
  return (
    <span className={"badge " + (colors[s] || "gold")}>
      <i />
      {s}
    </span>
  );
}
