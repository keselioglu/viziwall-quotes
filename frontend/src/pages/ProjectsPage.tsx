import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getProjects } from "../api/endpoints";
import type { ProjectStepState, ProjectSummary } from "../types";

type DoneFilter = "in_progress" | "done";

const FILTERS: { value: DoneFilter; label: string }[] = [
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
];

const stepStateTitles: Record<ProjectStepState, string> = {
  done: "done",
  missing: "missing",
  not_required: "N/A",
};

const NO_YEAR_TAB = "none";

function yearTabKey(p: ProjectSummary): string {
  return p.project_year === null ? NO_YEAR_TAB : String(p.project_year);
}

function formatRemaining(p: ProjectSummary): string {
  const amount = Number(p.remaining_payment_amount ?? 0);
  if (!amount) return "—";
  return `${amount.toFixed(2)} ${p.currency}`;
}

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
  const [filter, setFilter] = useState<DoneFilter>("in_progress");
  // Inside "Done": show year tabs listing every project of the selected year.
  const [showPast, setShowPast] = useState(false);
  // The tab the user clicked; null until they pick one (then the default tab applies).
  const [chosenTab, setChosenTab] = useState<string | null>(null);

  const { data: projects, isLoading, error } = useQuery({
    queryKey: ["projects"],
    queryFn: getProjects,
  });

  const yearTabs = useMemo(() => {
    const list = projects ?? [];
    const years = Array.from(
      new Set(list.map((p) => p.project_year).filter((y): y is number => y !== null)),
    ).sort((a, b) => a - b); // oldest year on the left, newer years added to the right
    const tabs = years.map((y) => ({ key: String(y), label: String(y) }));
    if (list.some((p) => p.project_year === null)) tabs.push({ key: NO_YEAR_TAB, label: "No year" });
    return tabs;
  }, [projects]);

  // Derived, so the selection stays valid when the data changes (no state syncing effect).
  // Default: the newest year tab (rightmost numeric one), else the first tab.
  const newestYearTab = [...yearTabs].reverse().find((t) => t.key !== NO_YEAR_TAB);
  const selectedTab =
    chosenTab !== null && yearTabs.some((t) => t.key === chosenTab)
      ? chosenTab
      : (newestYearTab?.key ?? yearTabs[0]?.key ?? null);

  const pastMode = filter === "done" && showPast;

  const filtered = useMemo(() => {
    return (projects ?? []).filter((p) => {
      // Past projects: all projects (done or not) of the selected year.
      if (pastMode) return selectedTab === null || yearTabKey(p) === selectedTab;
      // Done: finished projects, except the ones moved to Past projects (all projects done before
      // 2026-12-07 were moved there once, so Done only collects projects finished after that).
      if (filter === "done") return p.is_done && !p.moved_to_past;
      return !p.is_done;
    });
  }, [projects, filter, pastMode, selectedTab]);

  const totals = useMemo(() => {
    let total = 0;
    let remaining = 0;
    for (const p of filtered) {
      total += Number(p.total) || 0;
      remaining += Number(p.remaining_payment_amount ?? 0) || 0;
    }
    return { total, remaining };
  }, [filtered]);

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
              onClick={() => {
                setFilter(f.value);
                setShowPast(false);
              }}
            >
              {f.label}
            </button>
          ))}
        </div>
        {filter === "done" && (
          <div className="toggle-group">
            <button
              type="button"
              className={showPast ? "active" : ""}
              onClick={() => setShowPast((v) => !v)}
            >
              Past projects
            </button>
          </div>
        )}
      </div>

      {pastMode && yearTabs.length > 0 && (
        <div className="toggle-group year-tabs">
          {yearTabs.map((t) => (
            <button
              key={t.key}
              type="button"
              className={selectedTab === t.key ? "active" : ""}
              onClick={() => setChosenTab(t.key)}
            >
              {t.label}
            </button>
          ))}
        </div>
      )}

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
              <th>Remaining</th>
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
                <td className="num-cell">{formatRemaining(p)}</td>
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
                <td colSpan={9} className="empty-row">
                  {projects.length === 0
                    ? "No approved quotations yet."
                    : filter === "done" && !pastMode
                      ? "No done projects yet. Earlier projects are under Past projects."
                      : "No projects match this filter."}
                </td>
              </tr>
            )}
          </tbody>
          <tfoot>
            <tr className="totals-row">
              <td colSpan={4}>
                {filtered.length} {filtered.length === 1 ? "project" : "projects"}
              </td>
              <td className="num-cell">{totals.total.toFixed(2)} EUR</td>
              <td className="num-cell">{totals.remaining.toFixed(2)} EUR</td>
              <td colSpan={3}></td>
            </tr>
          </tfoot>
        </table>
      )}
    </div>
  );
}
