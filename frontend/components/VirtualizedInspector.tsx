"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  useReactTable,
  getCoreRowModel,
  flexRender,
  type ColumnDef,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ChevronLeft, ChevronRight, Loader2, Table2 } from "lucide-react";
import type { ColumnProfileSpec, PrimitiveValue } from "@/lib/types";

const DEFAULT_API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function VirtualizedInspector({
  sessionId,
  apiBaseUrl = DEFAULT_API_BASE,
  previewRows,
  tableSchemas,
  tableRowCounts,
}: {
  sessionId?: string;
  apiBaseUrl?: string;
  previewRows: Record<string, Record<string, PrimitiveValue>[]>;
  tableSchemas: Record<string, ColumnProfileSpec[]>;
  tableRowCounts: Record<string, number>;
}) {
  const tableNames = Object.keys(previewRows);
  const [activeTab, setActiveTab] = useState<string>(tableNames[0] || "");
  const selectedTable = previewRows[activeTab] ? activeTab : tableNames[0] || "";
  const pageSize = 100;
  const [offset, setOffset] = useState<number>(0);
  const [pagedRows, setPagedRows] = useState<Record<string, PrimitiveValue>[] | null>(null);
  const [totalServerRows, setTotalServerRows] = useState<number | null>(null);
  const [loadingPage, setLoadingPage] = useState<boolean>(false);

  useEffect(() => {
    setOffset(0);
    setPagedRows(null);
  }, [selectedTable, sessionId]);

  useEffect(() => {
    if (!sessionId || !selectedTable) return;
    let cancelled = false;
    setLoadingPage(true);
    fetch(
      `${apiBaseUrl}/api/v1/session/${sessionId}/rows?table_name=${encodeURIComponent(
        selectedTable
      )}&offset=${offset}&limit=${pageSize}`
    )
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled && data && Array.isArray(data.rows)) {
          setPagedRows(data.rows);
          setTotalServerRows(typeof data.total_rows === "number" ? data.total_rows : null);
        }
      })
      .catch(() => {
        // Fallback to previewRows silently if offline
      })
      .finally(() => {
        if (!cancelled) setLoadingPage(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sessionId, apiBaseUrl, selectedTable, offset]);

  const rows = useMemo(
    () => pagedRows ?? previewRows[selectedTable] ?? [],
    [pagedRows, previewRows, selectedTable]
  );
  const totalCount = totalServerRows ?? tableRowCounts[selectedTable] ?? rows.length;
  const schema = useMemo(() => tableSchemas[selectedTable] || [], [tableSchemas, selectedTable]);

  const columns = useMemo<ColumnDef<Record<string, PrimitiveValue>>[]>(() => {
    if (rows.length === 0) return [];
    return Object.keys(rows[0]).map((key) => ({
      accessorKey: key,
      header: key,
      cell: (info) => {
        const val = info.getValue();
        return val === null || val === undefined ? (
          <span className="italic text-[var(--gd-muted,#67625c)] opacity-70">null</span>
        ) : (
          String(val)
        );
      },
    }));
  }, [rows]);

  const table = useReactTable({
    data: rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  const parentRef = useRef<HTMLDivElement>(null);
  const { rows: tableRows } = table.getRowModel();

  const rowVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 36,
    overscan: 8,
  });

  if (tableNames.length === 0) return null;

  return (
    <section className="min-w-0 max-w-full overflow-hidden rounded-[22px] border border-[var(--gd-rim,rgba(23,23,23,0.1))] bg-[var(--gd-card,rgba(255,255,255,0.78))] p-5 backdrop-blur-md shadow-[inset_0_1px_1px_var(--gd-edge-light,rgba(255,255,255,0.88)),0_6px_20px_rgb(var(--gd-dark-shadow,60_48_36)/7%)]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Table2 className="h-4 w-4 text-[var(--gd-coral,#4f46e5)]" />
          <h3 className="text-sm font-extrabold tracking-tight text-[var(--gd-ink,#171717)]">
            Virtualized Data &amp; Schema Inspector
          </h3>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {tableNames.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => setActiveTab(name)}
              className={`cursor-pointer rounded-full border px-3 py-1 text-xs font-semibold transition-all ${
                selectedTable === name
                  ? "border-transparent bg-[var(--gd-primary,#171717)] text-[var(--gd-primary-ink,#ffffff)]"
                  : "border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.8))] text-[var(--gd-ink,#171717)] hover:border-[var(--gd-coral,#4f46e5)]"
              }`}
            >
              {name} ({(tableRowCounts[name] ?? rows.length).toLocaleString()})
            </button>
          ))}
        </div>
      </div>

      {/* Column contracts */}
      <div className="mb-3 flex flex-wrap gap-1.5">
        {schema.map((col) => (
          <span
            key={col.name}
            className="inline-flex items-center gap-1 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-2.5 py-0.5 text-[11px] font-semibold"
          >
            <span className="text-[var(--gd-ink,#171717)]">{col.name}</span>
            <span className="text-[var(--gd-coral,#4f46e5)]">· {col.role}</span>
          </span>
        ))}
      </div>

      {/* Virtualized scroll table */}
      <div
        ref={parentRef}
        className="h-72 w-full max-w-full overflow-auto rounded-2xl border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.65))]"
      >
        <table className="w-full border-collapse text-left text-xs text-[var(--gd-ink,#171717)]">
          <thead className="sticky top-0 z-10 bg-[var(--gd-surface,#ffffff)] text-[10.5px] uppercase tracking-wider text-[var(--gd-muted,#67625c)]">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((header) => (
                  <th
                    key={header.id}
                    className="whitespace-nowrap border-b border-[var(--gd-line,rgba(23,23,23,0.12))] px-3 py-2.5 font-bold"
                  >
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody
            style={{
              height: `${rowVirtualizer.getTotalSize()}px`,
              position: "relative",
            }}
          >
            {rowVirtualizer.getVirtualItems().map((virtualRow) => {
              const row = tableRows[virtualRow.index];
              return (
                <tr
                  key={row.id}
                  className="border-b border-[var(--gd-line,rgba(23,23,23,0.08))] hover:bg-[var(--gd-raised,rgba(255,255,255,0.85))]"
                >
                  {row.getVisibleCells().map((cell) => (
                    <td
                      key={cell.id}
                      className="whitespace-nowrap px-3 py-2 font-mono text-[11px]"
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {sessionId && totalCount > pageSize && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--gd-muted,#67625c)]">
          <span className="tabular-nums">
            Showing rows <b>{(offset + 1).toLocaleString()}</b>–
            <b>{Math.min(offset + rows.length, totalCount).toLocaleString()}</b> of{" "}
            <b>{totalCount.toLocaleString()}</b> (DuckDB paginated)
          </span>
          <div className="flex items-center gap-1.5">
            {loadingPage && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#4f46e5]" />}
            <button
              type="button"
              disabled={offset === 0 || loadingPage}
              onClick={() => setOffset(Math.max(0, offset - pageSize))}
              className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-3 py-1 font-semibold text-[var(--gd-ink,#171717)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={offset + pageSize >= totalCount || loadingPage}
              onClick={() => setOffset(offset + pageSize)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-3 py-1 font-semibold text-[var(--gd-ink,#171717)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
