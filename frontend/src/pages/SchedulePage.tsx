import { useEffect, useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getQuotations } from "../api/endpoints";
import type { QuotationListItem, QuoteStatus } from "../types";

const ACTIVE_STATUSES: QuoteStatus[] = [
  "draft", "sent", "follow_up_sent", "new_version_sent", "waiting", "approved",
];

const statusColors: Record<string, string> = {
  draft: "status-draft",
  sent: "status-sent",
  follow_up_sent: "status-sent",
  new_version_sent: "status-sent",
  waiting: "status-waiting",
  approved: "status-accepted",
};

type DisplayBucket = "active" | "approved" | "draft" | "sent";

const BUCKET_FOR_STATUS: Record<QuoteStatus, DisplayBucket> = {
  draft: "draft",
  sent: "sent",
  follow_up_sent: "active",
  new_version_sent: "active",
  waiting: "active",
  approved: "approved",
  declined: "draft",
  cancelled: "draft",
  expired: "draft",
  superseded: "draft",
  archived: "draft",
};

const BUCKET_ORDER: DisplayBucket[] = ["active", "approved", "sent", "draft"];

const BUCKET_LABELS: Record<DisplayBucket, string> = {
  active: "active",
  approved: "approved",
  sent: "sent",
  draft: "draft",
};

const BUCKET_COLORS: Record<DisplayBucket, string> = {
  active: "status-sent",
  approved: "status-accepted",
  sent: "status-sent",
  draft: "status-draft",
};

const SUMMARY_WAITING_STATUSES: QuoteStatus[] = ["waiting", "follow_up_sent", "new_version_sent"];

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTH_LABELS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const SHORT_MONTH_LABELS = MONTH_LABELS.map((m) => m.slice(0, 3));

interface EventGroup {
  key: string;
  eventName: string;
  eventVenue: string | null;
  quotes: QuotationListItem[];
  bucketCounts: [DisplayBucket, number][];
  primaryBucket: DisplayBucket;
}

function groupByEvent(quotes: QuotationListItem[]): EventGroup[] {
  const groups = new Map<string, QuotationListItem[]>();
  for (const q of quotes) {
    const key = `${q.event_name ?? ""}|${q.event_venue ?? ""}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(q);
  }
  return Array.from(groups.entries()).map(([key, groupQuotes]) => {
    const counts = new Map<DisplayBucket, number>();
    for (const q of groupQuotes) {
      const bucket = BUCKET_FOR_STATUS[q.status];
      counts.set(bucket, (counts.get(bucket) ?? 0) + 1);
    }
    const bucketCounts = BUCKET_ORDER
      .filter((bucket) => counts.has(bucket))
      .map((bucket) => [bucket, counts.get(bucket)!] as [DisplayBucket, number]);
    return {
      key,
      eventName: groupQuotes[0].event_name || groupQuotes[0].quote_number,
      eventVenue: groupQuotes[0].event_venue,
      quotes: groupQuotes,
      bucketCounts,
      primaryBucket: bucketCounts[0][0],
    };
  });
}

function toDateOnly(iso: string) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function isoDay(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function monthId(year: number, month: number) {
  return `schedule-month-${year}-${String(month + 1).padStart(2, "0")}`;
}

function buildMonthGrid(year: number, month: number) {
  const firstOfMonth = new Date(year, month, 1);
  const startOffset = (firstOfMonth.getDay() + 6) % 7; // Monday-first
  const gridStart = new Date(year, month, 1 - startOffset);
  const days: Date[] = [];
  for (let i = 0; i < 42; i++) {
    days.push(new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i));
  }
  return days;
}

export default function SchedulePage() {
  const { data: quotations, isLoading, error } = useQuery({
    queryKey: ["quotations", false],
    queryFn: () => getQuotations(false),
  });

  const activeQuotations = useMemo(
    () => (quotations ?? []).filter((q) => ACTIVE_STATUSES.includes(q.status)),
    [quotations]
  );

  const today = new Date();
  const currentYear = today.getFullYear();
  const currentMonth = today.getMonth();
  const todayKey = isoDay(today);

  const monthlySummary = useMemo(() => {
    const entries = Array.from({ length: 12 }, (_, offset) => {
      const d = new Date(currentYear, currentMonth + offset, 1);
      return { year: d.getFullYear(), month: d.getMonth(), waiting: 0, approved: 0 };
    });
    const index = new Map(entries.map((e, i) => [`${e.year}-${e.month}`, i]));
    for (const q of quotations ?? []) {
      if (!q.event_start_date) continue;
      const isWaiting = SUMMARY_WAITING_STATUSES.includes(q.status);
      const isApproved = q.status === "approved";
      if (!isWaiting && !isApproved) continue;
      const start = toDateOnly(q.event_start_date);
      const i = index.get(`${start.getFullYear()}-${start.getMonth()}`);
      if (i === undefined) continue;
      if (isWaiting) entries[i].waiting++;
      else entries[i].approved++;
    }
    return entries;
  }, [quotations, currentYear, currentMonth]);

  const { scheduled, unscheduled } = useMemo(() => {
    const scheduled: QuotationListItem[] = [];
    const unscheduled: QuotationListItem[] = [];
    for (const q of activeQuotations) {
      if (q.event_start_date) scheduled.push(q);
      else unscheduled.push(q);
    }
    return { scheduled, unscheduled };
  }, [activeQuotations]);

  const eventsByDay = useMemo(() => {
    const map = new Map<string, QuotationListItem[]>();
    for (const q of scheduled) {
      const start = toDateOnly(q.event_start_date!);
      const end = q.event_end_date ? toDateOnly(q.event_end_date) : start;
      for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
        const key = isoDay(d);
        if (!map.has(key)) map.set(key, []);
        map.get(key)!.push(q);
      }
    }
    return map;
  }, [scheduled]);

  const months = Array.from({ length: 24 }, (_, i) => {
    const d = new Date(currentYear, currentMonth - 12 + i, 1);
    return { year: d.getFullYear(), month: d.getMonth() };
  });
  const currentMonthId = monthId(currentYear, currentMonth);

  const scrollRef = useRef<HTMLDivElement>(null);
  const didInitialScroll = useRef(false);

  const scrollToMonth = (id: string) => {
    const container = scrollRef.current;
    const el = document.getElementById(id);
    if (!container || !el) return;
    container.scrollTop += el.getBoundingClientRect().top - container.getBoundingClientRect().top;
  };

  // Open the calendar at the current month once the data has loaded;
  // earlier months stay reachable by scrolling up.
  useEffect(() => {
    if (isLoading || didInitialScroll.current) return;
    const container = scrollRef.current;
    const el = document.getElementById(currentMonthId);
    if (!container || !el) return;
    container.scrollTop += el.getBoundingClientRect().top - container.getBoundingClientRect().top;
    didInitialScroll.current = true;
  }, [isLoading, currentMonthId]);

  return (
    <div>
      <div className="page-header">
        <h1>Schedule</h1>
      </div>

      <div className="schedule-month-summary">
        {monthlySummary.map(({ year, month, waiting, approved }) => (
          <button
            type="button"
            key={`${year}-${month}`}
            className="schedule-month-card"
            onClick={() => scrollToMonth(monthId(year, month))}
            title={`Show ${MONTH_LABELS[month]} ${year} in the calendar`}
          >
            <span className="schedule-month-card-label">{SHORT_MONTH_LABELS[month]} {year}</span>
            <span className="schedule-month-card-stat">
              <span className="schedule-summary-dot status-waiting" />
              Waiting <strong>{waiting}</strong>
            </span>
            <span className="schedule-month-card-stat">
              <span className="schedule-summary-dot status-accepted" />
              Approved <strong>{approved}</strong>
            </span>
          </button>
        ))}
      </div>

      {isLoading && <p>Loading...</p>}
      {error && <p className="form-error">Failed to load quotations.</p>}

      <div className="schedule-scroll" ref={scrollRef}>
        {months.map(({ year, month }) => {
          const isPastMonth = year < currentYear || (year === currentYear && month < currentMonth);
          return (
          <div
            className={`schedule-month ${isPastMonth ? "schedule-month-past" : ""}`}
            key={`${year}-${month}`}
            id={monthId(year, month)}
          >
            <h2 className="section-title">{MONTH_LABELS[month]} {year}</h2>
            <div className="schedule-grid schedule-weekdays">
              {WEEKDAY_LABELS.map((w) => <div key={w} className="schedule-weekday">{w}</div>)}
            </div>
            <div className="schedule-grid">
              {buildMonthGrid(year, month).map((day) => {
                const key = isoDay(day);
                const inMonth = day.getMonth() === month;
                const events = eventsByDay.get(key) ?? [];
                return (
                  <div
                    key={key}
                    className={`schedule-day ${inMonth ? "" : "schedule-day-outside"} ${key < todayKey ? "schedule-day-past" : ""} ${key === todayKey ? "schedule-day-today" : ""}`}
                  >
                    <span className="schedule-day-number">{day.getDate()}</span>
                    <div className="schedule-day-events">
                      {groupByEvent(events).map((group) => {
                        const summary = group.bucketCounts
                          .map(([bucket, count]) => `${BUCKET_LABELS[bucket]}:${count}`)
                          .join(" ");
                        const isPast = group.quotes.every(
                          (q) => (q.event_end_date ?? q.event_start_date ?? "") < todayKey
                        );
                        const chipClass = `schedule-chip ${BUCKET_COLORS[group.primaryBucket]}${isPast ? " schedule-chip-past" : ""}`;
                        const chipContent = (
                          <>
                            <span className="schedule-chip-name">{group.eventName}</span>
                            {group.eventVenue && <span className="schedule-chip-venue">{group.eventVenue}</span>}
                            <span className="schedule-chip-summary">{summary}</span>
                          </>
                        );
                        return group.quotes.length === 1 ? (
                          <Link
                            key={group.key}
                            to={`/quotations/${group.quotes[0].id}`}
                            className={chipClass}
                            title={`${group.eventName} — ${group.eventVenue || ""}`}
                          >
                            {chipContent}
                          </Link>
                        ) : (
                          <div
                            key={group.key}
                            className={chipClass}
                            title={`${group.eventName} — ${group.eventVenue || ""} — ${summary}`}
                          >
                            {chipContent}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
          );
        })}
      </div>

      {unscheduled.length > 0 && (
        <>
          <h2 className="section-title">Unscheduled (no fixed date)</h2>
          <table className="data-table">
            <thead>
              <tr>
                <th>Quote #</th>
                <th>Event</th>
                <th>Venue</th>
                <th>Dates</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {unscheduled.map((q) => (
                <tr key={q.id}>
                  <td>{q.quote_number}</td>
                  <td>{q.event_name || "—"}</td>
                  <td>{q.event_venue || "—"}</td>
                  <td>{q.event_dates_text || "—"}</td>
                  <td><span className={`status-badge ${statusColors[q.status]}`}>{q.status}</span></td>
                  <td><Link to={`/quotations/${q.id}`}><button>Open</button></Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
