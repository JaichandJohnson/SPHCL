import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function InstitutionMaster() {
  const [rows, setRows] = useState([]);
  const [pending, setPending] = useState(0);
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [targets, setTargets] = useState({});
  const [reasons, setReasons] = useState({});
  const [saving, setSaving] = useState("");
  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/institutions/master");
      setRows(data.items || []);
      setPending(data.pending || 0);
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to load Institution Master");
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const review = async (row, action) => {
    const target = targets[row.value];
    const reason = reasons[row.value] || "";
    if (action === "merge") {
      if (!target || target === row.value) return toast.error("Select a different approved institution");
      if (!reason.trim()) return toast.error("Enter a reason for merging institutions");
      if (!window.confirm(`Merge "${row.value}" into "${target}"? All matching patient records will be updated. The original names will be retained in the audit.`)) return;
    }
    setSaving(row.value);
    try {
      const { data } = await api.post(`/institutions/review/${encodeURIComponent(row.value)}`, {action, target, reason});
      toast.success(action === "merge" ? `Merged ${data.updated} patient records` : "Institution approved");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Institution review failed");
    } finally {
      setSaving("");
    }
  };
  const filtered = rows.filter(row =>
    (filter === "all" || row.status === filter) &&
    (!query || row.value.toLowerCase().includes(query.toLowerCase())));
  const approved = rows.filter(row => row.status === "approved");
  return (
    <Card className="space-y-4 p-4 border shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="font-semibold text-xl">Institution Master</h2><p className="text-sm text-slate-600">Provisional institutions can be used immediately. Approval and merging require Master Data access. Similarity suggestions are not automatic merges.</p></div>
        <span className="rounded-full bg-amber-100 px-3 py-1 text-amber-800 text-sm font-semibold">{pending} pending approval</span>
      </div>
      <div className="flex flex-wrap gap-2">
        <Input className="max-w-xs" placeholder="Search institution" value={query} onChange={event => setQuery(event.target.value)} />
        <select className="rounded border p-2 text-sm" value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">All institutions</option>
          <option value="pending">Pending approval</option>
          <option value="approved">Approved</option>
          <option value="unregistered">Historical / unregistered</option>
        </select>
        <Button variant="outline" onClick={load}>Refresh</Button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left bg-slate-50"><th className="p-2">Institution</th><th className="p-2">Status</th><th className="p-2">Patient records</th><th className="p-2">Possible matches</th><th className="p-2">Review action</th></tr></thead>
          <tbody>{filtered.map(row => (
            <tr key={row.value} className="border-t align-top">
              <td className="p-2 font-medium">{row.value}</td>
              <td className="p-2"><span className={`rounded px-2 py-1 text-xs ${row.status === "pending" ? "bg-amber-100 text-amber-800" : row.status === "approved" ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>{row.status}</span></td>
              <td className="p-2 tabular-nums">{row.patient_count}</td>
              <td className="p-2 text-xs">{row.suggestions?.map(s => s.value).join("; ") || "—"}</td>
              <td className="p-2 min-w-56">
                {row.status === "pending" && <Button size="sm" disabled={saving === row.value} onClick={() => review(row, "approve")}>Approve as new</Button>}
                {row.status !== "unregistered" && <div className="flex flex-col gap-2 mt-2">
                  <select className="rounded border p-1 text-xs" value={targets[row.value] || ""} onChange={event => setTargets(curr => ({...curr,[row.value]:event.target.value}))}>
                    <option value="">Merge into approved institution…</option>
                    {approved.filter(a => a.value !== row.value).map(a => <option value={a.value} key={a.value}>{a.value}</option>)}
                  </select>
                  <Input placeholder="Reason for merge (required)" value={reasons[row.value] || ""} onChange={event => setReasons(curr => ({...curr,[row.value]:event.target.value}))} />
                  <Button variant="outline" size="sm" disabled={saving === row.value || !targets[row.value] || !reasons[row.value]?.trim()} onClick={() => review(row, "merge")}>Review and merge</Button>
                </div>}
              </td>
            </tr>))}</tbody>
        </table>
        {!filtered.length && <p className="p-4 text-slate-500">No institutions match these filters.</p>}
      </div>
    </Card>
  );
}
