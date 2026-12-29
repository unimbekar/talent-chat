"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Columns3, Download, Pencil, Plus, Search, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const PAGE_SIZE = 25;

type Column = {
  id: string;
  key: string;
  label: string;
  kind: "text" | "number" | "money" | "date";
  default_value: string;
  builtin: boolean;
  position: number;
};

type Row = {
  id: string;
  candidate_id: string | null;
  values: Record<string, string>;
  updated_at: string | null;
};

type Sheet = {
  columns: Column[];
  rows: Row[];
  total: number;
  page: number;
  page_size: number;
};

function messageOf(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  return fallback;
}

function shown(column: Column, value: string): string {
  if (!value) return "";
  if (column.kind === "money") {
    const amount = Number(value);
    if (Number.isFinite(amount)) return amount.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  }
  return value;
}

export default function CataloguePage() {
  const router = useRouter();
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [newLabel, setNewLabel] = useState("");
  const [newKind, setNewKind] = useState<Column["kind"]>("text");
  const [newDefault, setNewDefault] = useState("");
  const [editing, setEditing] = useState<{ rowId: string; key: string } | null>(null);
  const [editValue, setEditValue] = useState("");

  const load = useCallback(async () => {
    const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (search.trim()) params.set("q", search.trim());
    const response = await fetch(`/api/admin/catalogue?${params}`, { cache: "no-store" });
    if (response.status === 401) {
      router.push("/admin/login");
      return;
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(messageOf(body, "The catalogue could not be loaded."));
      return;
    }
    setSheet(body);
    setError("");
  }, [page, router, search]);

  useEffect(() => {
    void load();
  }, [load]);

  const pages = Math.max(1, Math.ceil((sheet?.total || 0) / PAGE_SIZE));
  const from = sheet && sheet.total ? (page - 1) * PAGE_SIZE + 1 : 0;
  const to = sheet ? Math.min(page * PAGE_SIZE, sheet.total) : 0;
  const columns = sheet?.columns || [];

  const blankDraft = useMemo(() => {
    const next: Record<string, string> = {};
    for (const column of columns) next[column.key] = column.default_value || "";
    return next;
  }, [columns]);

  async function send(path: string, method: string, body?: unknown) {
    const response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    if (response.status === 401) {
      router.push("/admin/login");
      return null;
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(messageOf(payload, "That change could not be saved."));
      return null;
    }
    return payload;
  }

  async function saveCell(row: Row, key: string, value: string) {
    setBusy(`${row.id}:${key}`);
    const saved = await send(`/api/admin/catalogue/rows/${row.id}`, "PATCH", { values: { [key]: value } });
    setBusy("");
    setEditing(null);
    if (!saved) return;
    setSheet((current) =>
      current
        ? { ...current, rows: current.rows.map((item) => (item.id === row.id ? { ...item, values: saved.values } : item)) }
        : current,
    );
  }

  async function addRow(event: FormEvent) {
    event.preventDefault();
    setBusy("add");
    const saved = await send("/api/admin/catalogue/rows", "POST", { values: draft });
    setBusy("");
    if (!saved) return;
    setAdding(false);
    setNotice(`${saved.values.name} is on the catalogue.`);
    setPage(1);
    await load();
  }

  async function removeRow(row: Row) {
    if (!window.confirm(`Remove ${row.values.name || "this row"} from the catalogue?`)) return;
    setBusy(row.id);
    const saved = await send(`/api/admin/catalogue/rows/${row.id}`, "DELETE");
    setBusy("");
    if (!saved) return;
    setNotice("Row removed.");
    await load();
  }

  async function addColumn(event: FormEvent) {
    event.preventDefault();
    setBusy("column");
    const saved = await send("/api/admin/catalogue/columns", "POST", {
      label: newLabel,
      kind: newKind,
      default_value: newDefault,
    });
    setBusy("");
    if (!saved) return;
    setNewLabel("");
    setNewDefault("");
    setNotice(`${saved.label} is on the catalogue.`);
    await load();
  }

  async function saveDefault(column: Column, value: string, apply: boolean) {
    setBusy(column.id);
    const saved = await send(`/api/admin/catalogue/columns/${column.id}`, "PATCH", {
      default_value: value,
      apply_default: apply,
    });
    setBusy("");
    if (!saved) return;
    setNotice(apply ? `Blank ${column.label} cells now use the default.` : `${column.label} default saved.`);
    await load();
  }

  async function removeColumn(column: Column) {
    if (!window.confirm(`Remove the ${column.label} column?`)) return;
    setBusy(column.id);
    const saved = await send(`/api/admin/catalogue/columns/${column.id}`, "DELETE");
    setBusy("");
    if (!saved) return;
    setNotice(`${column.label} removed.`);
    await load();
  }

  async function exportExcel() {
    setBusy("export");
    setError("");
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set("q", search.trim());
      const response = await fetch(`/api/admin/catalogue/export?${params}`);
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        setError(messageOf(body, "The Excel file could not be built."));
        return;
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "candidate-catalogue.xlsx";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="careers-kicker">Admin</p>
          <h1 className="page-title">Candidate catalogue</h1>
          <p className="page-lead">A working sheet of every candidate. Edit a cell, add a column, and export the list to Excel.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={() => setColumnsOpen((open) => !open)}>
            <Columns3 /> Columns
          </Button>
          <Button type="button" variant="outline" disabled={busy === "export"} onClick={() => void exportExcel()}>
            <Download /> {busy === "export" ? "Building…" : "Export to Excel"}
          </Button>
          <Button
            type="button"
            onClick={() => {
              setDraft(blankDraft);
              setAdding(true);
            }}
          >
            <Plus /> Add row
          </Button>
        </div>
      </div>

      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          setPage(1);
          setSearch(query);
        }}
      >
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink/40" />
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search name, labor category, employer, clearance, comments…" className="pl-9" />
        </div>
        <Button type="submit" variant="outline">
          Search
        </Button>
      </form>

      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="rounded-lg border border-pine/30 bg-pine/10 px-3 py-2 text-sm text-ink" role="status">
          {notice}
        </p>
      )}

      {columnsOpen && (
        <section className="panel p-4 sm:p-5">
          <h2 className="text-base font-medium">Columns</h2>
          <p className="mt-1 text-sm text-ink/65">Built-in columns stay. A new column can carry a default for every blank cell.</p>
          <form className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_8rem_minmax(0,1fr)_auto]" onSubmit={(event) => void addColumn(event)}>
            <div>
              <Label htmlFor="column-label">New column</Label>
              <Input id="column-label" value={newLabel} onChange={(event) => setNewLabel(event.target.value)} placeholder="Visa status" required />
            </div>
            <div>
              <Label htmlFor="column-kind">Type</Label>
              <select
                id="column-kind"
                className="mt-1 h-10 w-full rounded-lg border border-line bg-card px-3 text-sm"
                value={newKind}
                onChange={(event) => setNewKind(event.target.value as Column["kind"])}
              >
                <option value="text">Text</option>
                <option value="number">Number</option>
                <option value="money">Money</option>
                <option value="date">Date</option>
              </select>
            </div>
            <div>
              <Label htmlFor="column-default">Default value</Label>
              <Input id="column-default" value={newDefault} onChange={(event) => setNewDefault(event.target.value)} placeholder="Optional" />
            </div>
            <div className="flex items-end">
              <Button type="submit" disabled={busy === "column"}>
                Add column
              </Button>
            </div>
          </form>
          <ul className="mt-4 divide-y divide-line">
            {columns.map((column) => (
              <li key={column.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="min-w-[10rem] flex-1 text-sm font-medium">
                  {column.label}
                  <span className="ml-2 text-xs font-normal text-ink/50">{column.builtin ? "Built-in" : column.kind}</span>
                </span>
                <Input
                  defaultValue={column.default_value}
                  aria-label={`Default for ${column.label}`}
                  className="h-9 w-40"
                  onBlur={(event) => {
                    if (event.target.value !== column.default_value) void saveDefault(column, event.target.value, false);
                  }}
                />
                <Button type="button" variant="outline" size="sm" onClick={() => void saveDefault(column, column.default_value, true)}>
                  Fill blanks
                </Button>
                {!column.builtin && (
                  <Button type="button" variant="danger" size="sm" onClick={() => void removeColumn(column)}>
                    Remove
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {adding && (
        <form className="panel grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3" onSubmit={(event) => void addRow(event)}>
          <h2 className="text-base font-medium sm:col-span-2 lg:col-span-3">Add a candidate</h2>
          {columns.map((column) => (
            <div key={column.key}>
              <Label htmlFor={`new-${column.key}`}>{column.label}</Label>
              <Input
                id={`new-${column.key}`}
                value={draft[column.key] || ""}
                required={column.key === "name"}
                onChange={(event) => setDraft((current) => ({ ...current, [column.key]: event.target.value }))}
              />
            </div>
          ))}
          <div className="flex gap-2 sm:col-span-2 lg:col-span-3">
            <Button type="submit" disabled={busy === "add"}>
              Save row
            </Button>
            <Button type="button" variant="outline" onClick={() => setAdding(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}

      <div className="overflow-hidden panel">
        <div className="overflow-x-auto">
          <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
            <thead>
              <tr className="bg-desk/70 text-xs uppercase tracking-wide text-ink/55">
                {columns.map((column, index) => (
                  <th
                    key={column.key}
                    className={`whitespace-nowrap border-b border-line px-3 py-2 font-medium ${index === 0 ? "sticky left-0 z-10 bg-desk" : ""}`}
                  >
                    {column.label}
                  </th>
                ))}
                <th className="border-b border-line px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {(sheet?.rows || []).map((row) => (
                <tr key={row.id} className="hover:bg-desk/40">
                  {columns.map((column, index) => {
                    const active = editing?.rowId === row.id && editing.key === column.key;
                    return (
                      <td
                        key={column.key}
                        className={`max-w-[14rem] border-b border-line px-2 py-1.5 ${index === 0 ? "sticky left-0 z-10 bg-card font-medium" : ""}`}
                      >
                        {active ? (
                          <Input
                            autoFocus
                            value={editValue}
                            aria-label={`${column.label} for ${row.values.name || "row"}`}
                            className="h-8"
                            onChange={(event) => setEditValue(event.target.value)}
                            onBlur={() => void saveCell(row, column.key, editValue)}
                            onKeyDown={(event) => {
                              if (event.key === "Enter") {
                                event.preventDefault();
                                void saveCell(row, column.key, editValue);
                              }
                              if (event.key === "Escape") setEditing(null);
                            }}
                          />
                        ) : column.key === "name" ? (
                          <div className="flex min-h-8 items-center gap-1">
                            {row.candidate_id ? (
                              <Link
                                href={`/admin/candidates/${row.candidate_id}`}
                                className="min-w-0 flex-1 truncate rounded-md px-1 font-medium text-pine hover:underline"
                              >
                                {row.values.name || "Open profile"}
                              </Link>
                            ) : (
                              <span className="min-w-0 flex-1 truncate px-1">
                                {row.values.name || <span className="text-ink/35">—</span>}
                              </span>
                            )}
                            <button
                              type="button"
                              className="rounded-md p-1 text-ink/40 hover:bg-pine/10 hover:text-ink"
                              aria-label={`Edit name for ${row.values.name || "row"}`}
                              onClick={() => {
                                setEditing({ rowId: row.id, key: column.key });
                                setEditValue(row.values[column.key] || "");
                              }}
                            >
                              <Pencil className="size-3.5" />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            className="block min-h-8 w-full truncate rounded-md px-1 text-left hover:bg-pine/10"
                            onClick={() => {
                              setEditing({ rowId: row.id, key: column.key });
                              setEditValue(row.values[column.key] || "");
                            }}
                          >
                            {shown(column, row.values[column.key] || "") || <span className="text-ink/35">—</span>}
                          </button>
                        )}
                      </td>
                    );
                  })}
                  <td className="border-b border-line px-2 py-1.5">
                    <Button type="button" variant="ghost" size="sm" aria-label={`Delete ${row.values.name || "row"}`} disabled={busy === row.id} onClick={() => void removeRow(row)}>
                      <Trash2 />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {sheet && sheet.rows.length === 0 && (
          <p className="px-4 py-8 text-sm text-ink/70">{search ? "No catalogue row matches that search." : "Add a row, or import résumés so they appear here."}</p>
        )}
      </div>

      {sheet && sheet.total > 0 && (
        <div className="flex items-center justify-between text-sm">
          <p className="text-ink/60">
            {from}–{to} of {sheet.total}
          </p>
          <div className="flex gap-2">
            <Button type="button" variant="outline" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>
              Previous
            </Button>
            <Button type="button" variant="outline" disabled={page >= pages} onClick={() => setPage((current) => current + 1)}>
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
