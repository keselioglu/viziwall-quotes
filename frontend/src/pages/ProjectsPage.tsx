import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getProjects } from "../api/endpoints";
import type { ProjectStepState, ProjectSummary } from "../types";

type DoneFilter = "all" | "in_progress" | "done";

const FILTERS: { value: DoneFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
];

const stepStateTitles: Record<ProjectStepState, string> = {
  done: "done",
  missing: "missing",
  not_required: "N/A",
};

function formatEventDates(p: ProjectSummary) {
  if (!p.event_start_date) return "—";
  const start = new Date(p.event_start_date).toLocaleDateString();
  if (!p.event_end_date || p.event_end_date === p.event_start_date) return start;
  return `${start} – ${new Date(p.event_end_date).toLocaleDateString()}`;
}

// Backend timestamps are naive UTC (datetime.utcnow); mark them as UTC so they show in local time.
function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`).toLocaleDateString();
}

export default function ProjectsPage() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<DoneFilter>("all");

  const { data: projects, isLoading, error } = useQuery({
    queryKey: ["projects"],
    queryFn: getProjects,
  });

  const filtered = useMemo(() => {
    return (projects ?? []).filter((p) => {
      if (filter === "done") return p.is_done;
      if (filter === "in_progress") return !p.is_done;
      return true;
    });
  }, [projects, filter]);

  return (
    <div>
      <div className="page-header">
        <h1>Approved Projects</h1>
      </div>

      <div className="filter-bar">
        <div className="toggle-group">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              className={filter === f.value ? "active" : ""}
              onClick={() => setFilter(f.value)}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {isLoading && <p>Loading...</p>}
      {error && <p className="form-error">Failed to load approved projects.</p>}

      {projects && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Quote #</th>
              <th>Customer</th>
              <th>Event</th>
              <th>Event Dates</th>
              <th>Total</th>
              <th>Approved</th>
              <th>Progress</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((p) => (
              <tr key={p.id} className="clickable-row" onClick={() => navigate(`/projects/${p.id}`)}>
                <td>{p.quote_number}</td>
                <td>{p.customer || "—"}</td>
                <td>{p.event_name || "—"}</td>
                <td>{formatEventDates(p)}</td>
                <td className="num-cell">{Number(p.total).toFixed(2)} {p.currency}</td>
                <td>{formatDate(p.approved_at)}</td>
                <td>
                  <div className="step-progress">
                    <span className="step-dots">
                      {p.steps.map((s) => (
                        <span
                          key={s.key}
                          className={`step-dot step-dot-${s.state}`}
                          title={`${s.label}: ${stepStateTitles[s.state]}`}
                        />
                      ))}
                    </span>
                    <span>{p.done_count}/{p.required_count}</span>
                  </div>
                </td>
                <td>{p.is_done && <span className="status-badge status-accepted">Done</span>}</td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={8} className="empty-row">
                  {projects.length === 0 ? "No approved quotations yet." : "No projects match this filter."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      )}
    </div>
  );
}
