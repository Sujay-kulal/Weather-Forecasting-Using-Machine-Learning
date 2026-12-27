import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { getModelInfo, getPredictions, getStates } from "../services/api";
import { useFetch } from "../hooks/useFetch";
import type { PredictionRecord } from "../types/api";
import {
  Badge,
  Card,
  EmptyNote,
  ErrorBanner,
  PageHead,
  Skeleton,
  StatChip,
} from "../components/ui";
import {
  CalendarIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ChipIcon,
  ClockIcon,
  DatabaseIcon,
  FilterIcon,
  ListIcon,
  RefreshIcon,
  SearchIcon,
  TargetIcon,
  XIcon,
} from "../components/icons";

const PAGE_SIZE_OPTIONS = [25, 50, 100];

function prettyDate(iso: string): string {
  if (!iso) return "—";
  const parts = iso.split("-").map(Number);
  if (parts.length < 3 || isNaN(parts[0])) return iso;
  const [y, m, d] = parts;
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

function computeHorizonDate(baseIso: string, dayOffset: number): string {
  if (!baseIso) return `Day ${dayOffset}`;
  const parts = baseIso.split("-").map(Number);
  if (parts.length < 3 || isNaN(parts[0])) return `Day ${dayOffset}`;
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1, d + dayOffset - 1));
  return dt.toLocaleDateString("en-US", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

export function PredictionHistoryPage() {
  const states = useFetch(getStates, []);
  const modelInfo = useFetch(getModelInfo, []);

  // Records and Loading State
  const [records, setRecords] = useState<PredictionRecord[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [matchCount, setMatchCount] = useState(0);
  const [modelVersions, setModelVersions] = useState<string[]>([]);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Filters State
  const [stateFilter, setStateFilter] = useState<string>("");
  const [modelFilter, setModelFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Pagination State
  const [pageSize, setPageSize] = useState<number>(25);
  const [currentPage, setCurrentPage] = useState<number>(1);

  // Detail Modal State
  const [selectedRecord, setSelectedRecord] = useState<PredictionRecord | null>(null);

  const isCalibrated = modelInfo.data?.interval_status === "calibrated"
    && modelInfo.data.loaded_artifact_version === selectedRecord?.model_version
    && typeof modelInfo.data.q === "number";
  const conformalQ = isCalibrated ? modelInfo.data?.q ?? null : null;

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    const timer = window.setTimeout(() => {
      void getPredictions(pageSize, (currentPage - 1) * pageSize, {
        state: stateFilter,
        modelVersion: modelFilter,
        search: searchQuery,
        signal: controller.signal,
      }).then((response) => {
        if (cancelled) return;
        setRecords(response.predictions);
        setMatchCount(response.total);
        setTotalCount(response.stored_count ?? response.total);
        setModelVersions(response.model_versions ?? []);
        const lastPage = Math.max(1, Math.ceil(response.total / pageSize));
        if (lastPage < currentPage) setCurrentPage(lastPage);
      }).catch((err: Error) => {
        if (!cancelled && !controller.signal.aborted) {
          setError(err.message);
          setRecords([]);
        }
      }).finally(() => {
        if (!cancelled) setLoading(false);
      });
    }, searchQuery ? 200 : 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [pageSize, currentPage, stateFilter, modelFilter, searchQuery, refreshKey]);

  // Close modal on Escape key
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setSelectedRecord(null);
    }
    if (selectedRecord) {
      window.addEventListener("keydown", handleKeyDown);
      return () => window.removeEventListener("keydown", handleKeyDown);
    }
  }, [selectedRecord]);

  const loadData = () => setRefreshKey((key) => key + 1);
  const totalPages = Math.max(1, Math.ceil(matchCount / pageSize));
  const activePage = Math.min(currentPage, totalPages);
  const startIndex = (activePage - 1) * pageSize;
  const endIndex = Math.min(startIndex + records.length, matchCount);

  // Latest prediction timestamp
  const latestPredictionDate = records.length > 0 && records[0].created_at
    ? new Date(records[0].created_at).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

  return (
    <div className="page">
      <PageHead
        title="Prediction History & Audit Log"
        desc="Review seven-day average temperature forecasts stored in PostgreSQL."
        badge={<Badge neutral>Database Audit Trail</Badge>}
      />

      {/* Hero Stat Chips */}
      <div className="stat-chips">
        <StatChip
          icon={<DatabaseIcon />}
          label="Total Stored Predictions"
          value={loading ? "…" : totalCount.toLocaleString()}
          sub="PostgreSQL public.predictions"
        />
        <StatChip
          icon={<FilterIcon />}
          label="Active Filter Matches"
          value={loading ? "…" : matchCount.toLocaleString()}
          sub={stateFilter || modelFilter || searchQuery ? "Filtered subset" : "All predictions matched"}
        />
        <StatChip
          icon={<ChipIcon />}
          label="Production Engine"
          value={modelInfo.data?.model_name ? `${modelInfo.data.model_name} v3` : "LightGBM v3"}
          sub="7-Day Multi-Output Joint Model"
        />
        <StatChip
          icon={<ClockIcon />}
          label="Latest Prediction Entry"
          value={latestPredictionDate}
          sub="Most recent record on this page"
        />
      </div>

      {/* Filter Toolbar Panel */}
      <div className="panel" style={{ padding: "16px 20px", marginBottom: 4 }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))",
            gap: 14,
            alignItems: "flex-end",
          }}
        >
          {/* State filter */}
          <label className="field" style={{ margin: 0 }}>
            <span>State Filter</span>
            <select
              value={stateFilter}
              onChange={(e) => {
                setStateFilter(e.target.value);
                setCurrentPage(1);
              }}
            >
              <option value="">All States</option>
              {states.data?.states.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>

          {/* Model Version filter */}
          <label className="field" style={{ margin: 0 }}>
            <span>Model Version</span>
            <select
              value={modelFilter}
              onChange={(e) => {
                setModelFilter(e.target.value);
                setCurrentPage(1);
              }}
            >
              <option value="">All Versions</option>
              {modelVersions.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </label>

          {/* Search query input */}
          <label className="field" style={{ margin: 0, gridColumn: "span 1" }}>
            <span>Search Audit Trail</span>
            <div className="search-input-box">
              <SearchIcon aria-hidden="true" />
              <input
                type="search"
                placeholder="District, station, state, or ID…"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setCurrentPage(1);
                }}
              />
            </div>
          </label>

          <div style={{ display: "flex", alignItems: "flex-end", gap: 10 }}>
            {/* Page size selector */}
            <label className="field" style={{ margin: 0, flex: 1 }}>
              <span>Rows per page</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setCurrentPage(1);
                }}
              >
                {PAGE_SIZE_OPTIONS.map((n) => (
                  <option key={n} value={n}>
                    {n} rows
                  </option>
                ))}
              </select>
            </label>

            {/* Refresh button */}
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void loadData()}
              disabled={loading}
              style={{ height: 38, display: "inline-flex", alignItems: "center", gap: 6, flexShrink: 0 }}
            >
              <RefreshIcon style={{ width: 15, height: 15 }} />
              {loading ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </div>
      </div>

      {/* Error state */}
      {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

      {/* Loading state skeleton */}
      {loading && records.length === 0 && (
        <Card title="Loading Prediction Audit Records…" icon={<ListIcon />}>
          <Skeleton rows={8} />
        </Card>
      )}

      {/* Empty State */}
      {!loading && !error && records.length === 0 && (
        <Card title="Stored Predictions" icon={<ListIcon />}>
          <EmptyNote
            title={stateFilter || searchQuery || modelFilter ? "No matching prediction records" : "No predictions stored yet"}
            hint={
              stateFilter || searchQuery || modelFilter
                ? "Try clearing or broadening your search filters to view older audit records."
                : "No forecast requests have been executed yet. Run a prediction on the Weather Forecast page to generate an audit log."
            }
            action={
              (stateFilter || searchQuery || modelFilter) ? (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setStateFilter("");
                    setModelFilter("");
                    setSearchQuery("");
                    setCurrentPage(1);
                  }}
                >
                  Clear All Filters
                </button>
              ) : undefined
            }
          />
        </Card>
      )}

      {/* Structured Audit Log Table & Pagination */}
      {!loading && records.length > 0 && (
        <Card
          title="Stored Prediction Audit Log"
          subtitle={`Showing items ${startIndex + 1}–${endIndex} of ${matchCount.toLocaleString()} matching records.`}
          icon={<ListIcon />}
        >
          <div className="table-wrap">
            <table className="table-compact">
              <thead>
                <tr>
                  <th style={{ width: 58 }}>ID</th>
                  <th>State &amp; Scope</th>
                  <th>Target Date</th>
                  <th>7-Day Predicted Avg Temp (°C)</th>
                  <th className="num">Actual (D1)</th>
                  <th>Model Version</th>
                  <th>Created At</th>
                  <th style={{ textAlign: "right" }}>Trajectory</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => {
                  const temps = Array.isArray(r.predicted_temp_avg)
                    ? r.predicted_temp_avg.filter((v): v is number => typeof v === "number" && Number.isFinite(v))
                    : [];
                  const minTemp = temps.length > 0 ? Math.min(...temps) : null;
                  const maxTemp = temps.length > 0 ? Math.max(...temps) : null;
                  const scopeLabel = [r.district, r.location].filter(Boolean).join(" · ") || "Statewide";

                  return (
                    <tr key={r.id}>
                      <td>
                        <span className="feature-tag">#{r.id}</span>
                      </td>
                      <td className="cell-wrap">
                        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                          <Badge variant="info">{r.state}</Badge>
                          <span style={{ fontSize: 12, color: "var(--text-muted)" }}>{scopeLabel}</span>
                        </div>
                      </td>
                      <td style={{ fontWeight: 600 }}>{prettyDate(r.forecast_date)}</td>
                      <td className="cell-wrap">
                        {temps.length > 0 && minTemp !== null && maxTemp !== null ? (
                          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                            <span
                              style={{
                                fontSize: "12px",
                                fontWeight: 700,
                                color: "var(--accent)",
                                background: "var(--accent-subtle)",
                                padding: "2px 6px",
                                borderRadius: "4px",
                                border: "1px solid #bfdbfe",
                                fontVariantNumeric: "tabular-nums",
                              }}
                              title={`Day 1: ${temps[0].toFixed(1)}°C`}
                            >
                              {`D1: ${temps[0].toFixed(1)}°C`}
                            </span>
                            <span
                              style={{
                                fontSize: "11px",
                                color: "var(--text-muted)",
                                fontVariantNumeric: "tabular-nums",
                              }}
                            >
                              {`Range: ${minTemp.toFixed(1)}°–${maxTemp.toFixed(1)}°C (${temps.length}D)`}
                            </span>
                          </div>
                        ) : (
                          <span style={{ color: "var(--text-faint)" }}>—</span>
                        )}
                      </td>
                      <td className="num">
                        {typeof r.actual_temp === "number" && Number.isFinite(r.actual_temp)
                          ? `${r.actual_temp.toFixed(1)}°C`
                          : <span style={{ color: "var(--text-faint)" }}>Pending</span>}
                      </td>
                      <td>
                        <Badge neutral>{r.model_version || "Unrecorded"}</Badge>
                      </td>
                      <td style={{ fontSize: "12px", color: "var(--text-secondary)" }}>
                        {new Date(r.created_at).toLocaleString("en-US", {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn-outline"
                          onClick={() => setSelectedRecord(r)}
                          aria-label={`Inspect trajectory for prediction #${r.id}`}
                          style={{
                            fontSize: "11.5px",
                            padding: "4px 10px",
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 4,
                            whiteSpace: "nowrap",
                          }}
                        >
                          <TargetIcon style={{ width: 13, height: 13 }} />
                          Inspect
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Standard True Pagination Controls */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "16px 4px 4px",
              marginTop: 10,
              borderTop: "1px solid var(--border-subtle)",
              flexWrap: "wrap",
              gap: 12,
            }}
          >
            <div style={{ fontSize: "12.5px", color: "var(--text-secondary)" }}>
              Showing <strong>{startIndex + 1}</strong> to <strong>{endIndex}</strong> of{" "}
              <strong>{matchCount.toLocaleString()}</strong> prediction records
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                disabled={activePage <= 1}
                style={{
                  padding: "5px 10px",
                  fontSize: "12px",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                }}
              >
                <ChevronLeftIcon style={{ width: 14, height: 14 }} />
                Previous
              </button>

              <span
                style={{
                  fontSize: "12.5px",
                  fontWeight: 600,
                  color: "var(--text-primary)",
                  padding: "0 8px",
                }}
              >
                Page {activePage} of {totalPages}
              </span>

              <button
                type="button"
                className="btn-secondary"
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                disabled={activePage >= totalPages}
                style={{
                  padding: "5px 10px",
                  fontSize: "12px",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                }}
              >
                Next
                <ChevronRightIcon style={{ width: 14, height: 14 }} />
              </button>
            </div>
          </div>
        </Card>
      )}

      {/* Trajectory Detail Inspection Modal */}
      {selectedRecord && typeof document !== "undefined" && createPortal(
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="modal-title"
          className="modal-backdrop"
          onClick={() => setSelectedRecord(null)}
        >
          <div
            className="modal-dialog"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div className="modal-header">
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <div
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: "6px",
                    background: "var(--accent-subtle)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "var(--accent)",
                  }}
                >
                  <TargetIcon style={{ width: 18, height: 18 }} />
                </div>
                <div>
                  <h3
                    id="modal-title"
                    style={{
                      margin: 0,
                      fontSize: "16px",
                      fontWeight: 700,
                      color: "var(--text-primary)",
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <span>{`Prediction Audit Record #${selectedRecord.id}`}</span>
                    <Badge variant="info">{selectedRecord.state}</Badge>
                  </h3>
                  <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>
                    7-Day Multi-Horizon Predicted Average Temperature Trajectory
                  </span>
                </div>
              </div>

              <button
                type="button"
                className="btn-outline"
                onClick={() => setSelectedRecord(null)}
                style={{ padding: "6px", border: "none", color: "var(--text-muted)", cursor: "pointer" }}
                aria-label="Close dialog"
              >
                <XIcon style={{ width: 18, height: 18 }} />
              </button>
            </div>

            {/* Modal Scrollable Body */}
            <div className="modal-body">
              {/* Metadata Grid */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))",
                  gap: 10,
                  background: "var(--bg-surface-subtle)",
                  padding: "12px 14px",
                  borderRadius: "var(--radius-md)",
                  border: "1px solid var(--border-subtle)",
                }}
              >
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    State / Region
                  </div>
                  <div style={{ fontSize: "13px", fontWeight: 700, color: "var(--text-primary)", marginTop: 2 }}>
                    {selectedRecord.state}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    Scope / Station
                  </div>
                  <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--text-primary)", marginTop: 2 }}>
                    {[selectedRecord.district || "Statewide", selectedRecord.location].filter(Boolean).join(" · ")}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    Forecast Start Date (Day 1)
                  </div>
                  <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--text-primary)", marginTop: 2 }}>
                    {prettyDate(selectedRecord.forecast_date)}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    Model Engine
                  </div>
                  <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--text-primary)", marginTop: 2 }}>
                    {selectedRecord.model_version || "Unrecorded"}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    Observed Day 1 Actual
                  </div>
                  <div style={{ fontSize: "13px", fontWeight: 600, color: "var(--text-primary)", marginTop: 2 }}>
                    {typeof selectedRecord.actual_temp === "number" && Number.isFinite(selectedRecord.actual_temp)
                      ? `${selectedRecord.actual_temp.toFixed(2)}°C`
                      : "Pending"}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "11px", fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase" }}>
                    Recorded Timestamp
                  </div>
                  <div style={{ fontSize: "13px", color: "var(--text-secondary)", marginTop: 2 }}>
                    {new Date(selectedRecord.created_at).toLocaleString()}
                  </div>
                </div>
              </div>

              {/* Trajectory Line Chart */}
              {selectedRecord.predicted_temp_avg.length > 0 && (
                <div>
                  <span style={{ fontSize: "12px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--text-secondary)" }}>
                    7-Day Predicted Trajectory (°C)
                  </span>
                  <div style={{ width: "100%", height: 185, marginTop: 8 }}>
                    <ResponsiveContainer width="100%" height={185} minWidth={0}>
                      <LineChart
                        data={selectedRecord.predicted_temp_avg.map((temp, i) => ({
                          day: `Day ${i + 1}`,
                          date: computeHorizonDate(selectedRecord.forecast_date, i + 1),
                          temp: Number(temp.toFixed(2)),
                          ...(isCalibrated && conformalQ !== null
                            ? {
                                upper: Number((temp + conformalQ).toFixed(2)),
                                lower: Number((temp - conformalQ).toFixed(2)),
                              }
                            : {}),
                        }))}
                        margin={{ top: 10, right: 20, bottom: 5, left: 0 }}
                      >
                        <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" vertical={false} />
                        <XAxis dataKey="day" tick={{ fontSize: 11, fill: "#64748b" }} />
                        <YAxis
                          tick={{ fontSize: 11, fill: "#64748b" }}
                          unit="°C"
                          domain={["dataMin - 3", "dataMax + 3"]}
                          tickFormatter={(v: number) => v.toFixed(0)}
                        />
                        <Tooltip
                          formatter={(v: unknown, name: string) => [
                            typeof v === "number" ? `${v.toFixed(2)} °C` : String(v ?? "—"),
                            name,
                          ]}
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            border: "none",
                            borderRadius: "6px",
                            color: "#ffffff",
                            fontSize: "12px",
                          }}
                        />
                        <ReferenceLine
                          y={
                            selectedRecord.predicted_temp_avg.reduce((a, b) => a + b, 0) /
                            selectedRecord.predicted_temp_avg.length
                          }
                          stroke="#94a3b8"
                          strokeDasharray="4 4"
                        />
                        <Line
                          type="monotone"
                          dataKey="temp"
                          name="Predicted Temp Avg"
                          stroke="#2563eb"
                          strokeWidth={2.5}
                          dot={{ r: 4, fill: "#2563eb" }}
                          isAnimationActive={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {/* Trajectory Table */}
              <div className="table-wrap">
                <table className="table-compact">
                  <thead>
                    <tr>
                      <th>Horizon</th>
                      <th>Valid Date</th>
                      <th className="num">Predicted Avg Temp (°C)</th>
                      <th className="num">Delta vs Day 1</th>
                      <th>
                        {isCalibrated && conformalQ !== null
                          ? `90% Interval (±${conformalQ.toFixed(2)}°C)`
                          : "Prediction Interval"}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedRecord.predicted_temp_avg.map((temp, i) => {
                      const dayDate = computeHorizonDate(selectedRecord.forecast_date, i + 1);
                      const baseDay1 = selectedRecord.predicted_temp_avg[0];
                      const deltaFromDay1 = i === 0 ? 0 : temp - baseDay1;
                      const ciLow = conformalQ !== null ? (temp - conformalQ).toFixed(1) : null;
                      const ciHigh = conformalQ !== null ? (temp + conformalQ).toFixed(1) : null;

                      return (
                        <tr key={i}>
                          <td>
                            <Badge neutral>{`Day ${i + 1} (t+${i + 1})`}</Badge>
                          </td>
                          <td style={{ fontWeight: 600 }}>{dayDate}</td>
                          <td className="num strong" style={{ color: "var(--accent)" }}>
                            {`${temp.toFixed(2)}°C`}
                          </td>
                          <td className="num" style={{ color: "var(--text-secondary)" }}>
                            {i === 0 ? "Baseline" : `${deltaFromDay1 >= 0 ? "+" : ""}${deltaFromDay1.toFixed(2)}°C`}
                          </td>
                          <td className="cell-wrap">
                            {isCalibrated && ciLow !== null && ciHigh !== null ? (
                              <span style={{ fontSize: "11.5px", color: "var(--text-muted)", fontVariantNumeric: "tabular-nums" }}>
                                {`[${ciLow}°C, ${ciHigh}°C]`}
                              </span>
                            ) : (
                              <span
                                style={{
                                  fontSize: "11.5px",
                                  color: "var(--text-muted)",
                                  fontStyle: "italic",
                                }}
                                title="Conformal intervals omitted: interval_status is not_calibrated_for_current_artifact"
                              >
                                Uncalibrated for artifact
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Audit Info Note */}
              <div
                style={{
                  fontSize: "12px",
                  color: "var(--text-muted)",
                  background: "var(--bg-surface-subtle)",
                  padding: "10px 14px",
                  borderRadius: "var(--radius-sm)",
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <CalendarIcon style={{ width: 14, height: 14, color: "var(--text-faint)", flexShrink: 0 }} />
                <span>
                  Audit Verification: Stored in PostgreSQL <code>predictions</code> table on inference request. Output array contains {selectedRecord.predicted_temp_avg.length} joint multi-output predictions.
                  {!isCalibrated && " Empirical 90% confidence intervals are withheld because the active model artifact has not completed residual calibration (interval_status: not_calibrated_for_current_artifact)."}
                </span>
              </div>
            </div>

            {/* Modal Footer */}
            <div className="modal-footer">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setSelectedRecord(null)}
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
