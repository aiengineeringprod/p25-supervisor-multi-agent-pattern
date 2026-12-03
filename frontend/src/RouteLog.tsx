import { KIND_LABELS, formatMs, outputsByWorker } from "./logic";
import type { Run, RunEvent } from "./types";

export function EventTrail({ events }: { events: RunEvent[] }) {
  if (events.length === 0) return <p className="muted">No decisions recorded yet.</p>;
  return <ol className="event-trail" aria-label="Ordered event trail">
    {events.map((event) => <li key={event.seq} className={`event-row event-${event.outcome}`}>
      <span className="event-seq">{String(event.seq).padStart(2, "0")}</span>
      <div>
        <div className="event-head"><span className={`kind-chip kind-${event.kind}`}>{KIND_LABELS[event.kind]}</span>
          <strong>{event.subject}</strong><span className="outcome-tag">{event.outcome}</span>
          <small>{formatMs(event.offset_ms)}{event.duration_ms ? ` / ${formatMs(event.duration_ms)}` : ""}</small></div>
        <p>{event.summary}</p>
      </div>
    </li>)}
  </ol>;
}

export function WorkerOutputs({ run }: { run: Run }) {
  const grouped = outputsByWorker(run);
  const names = Object.keys(grouped);
  if (names.length === 0) return <p className="muted">No worker has produced output yet.</p>;
  return <div className="output-grid">{names.map((name) => grouped[name].map((item, index) =>
    <article className="card output-card" key={`${name}-${index}`}>
      <span className="tag">{item.status.replace(/_/g, " ")}</span>
      <h3>{name}</h3>
      <p className="output-text">{item.output}</p>
      <small>{item.citations.length ? `cites ${item.citations.join(", ")}` : "no citations"} / untrusted output / sha256 {item.sha256.slice(0, 12)}</small>
    </article>))}</div>;
}
