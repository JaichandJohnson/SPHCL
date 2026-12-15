import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function InstitutionMaster() {
  const [rows, setRows] = useState([]);
  const [expandedVariations, setExpandedVariations] = useState({});
  const [reconciliation, setReconciliation] = useState(null);
  const [audit, setAudit] = useState(null);
  const [checking, setChecking] = useState(false);
  const [pending, setPending] = useState(0);
  const [unregistered, setUnregistered] = useState(0);
  const [editing, setEditing] = useState("");
  const [editNames, setEditNames] = useState({});
  const [editReasons, setEditReasons] = useState({});
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [targets, setTargets] = useState({});
  const [reasons, setReasons] = useState({});
  const [saving, setSaving] = useState("");
  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/institutions/master");
      setRows(data.items || []);
      setReconciliation(data.reconciliation || null);
      setAudit(null);
      setPending(data.pending || 0);
      setUnregistered(data.unregistered || 0);
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to load Institution Master");
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const checkCounts = async () => {
    setChecking(true);
    try {
      const { data } = await api.get("/institutions/reconciliation");
      setAudit(data);
      setReconciliation(data);
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to reconcile institution counts");
    } finally { setChecking(false); }
  };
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
      if (data.ok === false) {
        toast.error(data.message || `Only ${data.updated} records updated; review the remaining variations`);
      } else {
        toast.success(action === "merge"
          ? `Merged ${data.updated} patient records, including verified name variations`
          : "Institution approved");
      }
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Institution review failed");
    } finally {
      setSaving("");
    }
  };
  const rename = async row => {
    const newName = String(editNames[row.value] || "").trim().replace(/\s+/g, " ");
    if (!newName || newName === row.value) return toast.error("Enter a different corrected institution name");
    if (!window.confirm(`Rename "${row.value}" to "${newName}"? ${row.patient_count} associated patient record(s) will be updated and the original name retained as a searchable alias.`)) return;
    setSaving(row.value);
    try {
      const { data } = await api.put(`/institutions/master/${encodeURIComponent(row.value)}`, {
        new_name: newName, reason: editReasons[row.value] || "Spelling correction",
      });
      toast.success(`Institution renamed; ${data.updated || 0} patient record(s) updated`);
      setEditing("");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to rename institution");
    } finally { setSaving(""); }
  };
  const deleteUnused = async row => {
    if (Number(row.patient_count) !== 0) return toast.error("Only institutions with no patient records can be deleted");
    if (!window.confirm(`Permanently remove unused institution "${row.value}" from the master? Patient records will not be deleted.`)) return;
    setSaving(row.value);
    try {
      await api.delete(`/institutions/master/${encodeURIComponent(row.value)}`);
      toast.success("Unused institution deleted");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to delete institution");
    } finally { setSaving(""); }
  };
  const standardizeVariation = async (row, variant) => {
    const source = variant.name;
    const target = row.value;
    if (!window.confirm(
      `You are confirming that "${source}" and "${target}" are the SAME institution.\n\n` +
      `Standardize ${variant.count} patient record(s) to "${target}"?\n\n` +
      "The original spelling will be retained in the audit log, and other institutions will not be changed."
    )) return;
    setSaving(row.value);
    try {
      const { data } = await api.post("/institutions/standardize-variation", {
        source_name: source,
        target_name: target,
        reason: "Administrator confirmed that the stored name variation refers to this institution",
      });
      if (data.ok === false) {
        toast.error(data.message || "Some records could not be standardized; review remaining names.");
      } else {
        toast.success(`Standardized ${data.updated} record(s) to ${target}`);
      }
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to standardize institution variation");
    } finally {
      setSaving("");
    }
  };
  const filtered = rows.filter(row =>
    (filter === "all" || row.status === filter ||
     (filter === "unused" && Number(row.patient_count) === 0) ||
     (filter === "review" && ["pending", "unregistered"].includes(row.status))) &&
    (!query || row.value.toLowerCase().includes(query.toLowerCase())));
  const approved = rows.filter(row => row.status === "approved");
  return (
    <Card className="space-y-4 p-4 border shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="font-semibold text-xl">Institution Master</h2><p className="text-sm text-slate-600">Provisional institutions can be used immediately. Approval and merging require Master Data access. Similarity suggestions are not automatic merges.</p></div>
        <span className="rounded-full bg-amber-100 px-3 py-1 text-amber-800 text-sm font-semibold">{pending + unregistered} awaiting review ({pending} new, {unregistered} historical)</span>
      </div>
      <div className="flex flex-wrap gap-2">
        <Input className="max-w-xs" placeholder="Search institution" value={query} onChange={event => setQuery(event.target.value)} />
        <select className="rounded border p-2 text-sm" value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">All institutions</option>
          <option value="review">Awaiting review ({pending + unregistered})</option>
          <option value="unused">Unused (no patient records)</option>
          <option value="pending">Pending approval</option>
          <option value="approved">Approved</option>
          <option value="unregistered">Historical / unregistered</option>
        </select>
        <Button variant="outline" onClick={load}>Refresh</Button>
        <Button variant="outline" onClick={checkCounts} disabled={checking}>
          {checking ? "Checking all records…" : "Verify institution record totals"}
        </Button>
      </div>
      {reconciliation && <div className="rounded-lg border p-3 space-y-2">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <strong>Patient-record reconciliation</strong>
          <span className={`rounded px-2 py-1 text-xs font-medium ${reconciliation.matched ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`}>
            {reconciliation.matched ? "Counts balance" : "Counts do not balance — investigate"}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3 lg:grid-cols-6">
          {[
            ["All records", reconciliation.total_records],
            ["Master-linked", reconciliation.master_linked_records],
            ["Unregistered names", reconciliation.unregistered_records],
            ["Ambiguous matches", reconciliation.ambiguous_records],
            ["No institution assigned", reconciliation.unassigned_records],
            ["Sum of groups", reconciliation.classified_total],
          ].map(([label,value])=><div className="rounded bg-slate-50 p-2" key={label}>
            <div className="text-slate-600 text-xs">{label}</div>
            <strong className="text-lg tabular-nums">{value ?? "—"}</strong>
          </div>)}
        </div>
        <p className="text-xs text-slate-600">Each patient record is counted once. Master-linked counts include confirmed aliases and non-ambiguous punctuation/spacing variations. Unregistered names, ambiguous matches and blank/unassigned fields are kept in separate groups. Totals are from one database snapshot.</p>
        {audit && <div className="space-y-2 text-sm">
          <p className="font-medium">Detailed verification: {audit.distinct_institution_names_in_records} distinct names in patient records; {audit.master_institutions} master entries; {audit.unused_master_institutions} with no associated records.</p>
          <p>Patient records without a Requesting Institution: <strong>{audit.unassigned_records}</strong></p>
          {!!audit.unregistered?.length && <details className="rounded border p-2">
            <summary className="cursor-pointer font-medium">Names in patient records but not in Institution Master ({audit.unregistered.length})</summary>
            <div className="mt-2 max-h-48 overflow-auto">
              {audit.unregistered.map(row=><p key={row.name} className="border-b py-1">{row.name}: <strong>{row.count}</strong></p>)}
            </div>
          </details>}
          {!!audit.ambiguous?.length && <details className="rounded border p-2">
            <summary className="cursor-pointer font-medium">Ambiguous names requiring review ({audit.ambiguous.length})</summary>
            <div className="mt-2 max-h-48 overflow-auto">
              {audit.ambiguous.map((row,i)=><p key={i} className="border-b py-1">{row.name} ({row.count}) — possible masters: {row.master_candidates.join("; ")}</p>)}
            </div>
          </details>}
          <details className="rounded border p-2">
            <summary className="cursor-pointer font-medium">Count by institution (exact names and confirmed variations)</summary>
            <div className="mt-2 max-h-80 overflow-auto">
              <table className="w-full text-xs"><thead><tr><th className="text-left">Institution</th><th>Exact</th><th>Variations</th><th>Total</th></tr></thead>
                <tbody>{audit.master.map(row=><tr key={row.value} className="border-t">
                  <td className="py-1">{row.value}</td><td className="text-center">{row.exact_count}</td>
                  <td className="text-center">{row.variation_count}</td><td className="text-center font-medium">{row.patient_count}</td>
                </tr>)}</tbody>
              </table>
            </div>
          </details>
        </div>}
      </div>}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left bg-slate-50"><th className="p-2">Institution</th><th className="p-2">Status</th><th className="p-2">Patient records</th><th className="p-2">Possible matches</th><th className="p-2">Review action</th></tr></thead>
          <tbody>{filtered.map(row => (
            <tr key={row.value} className="border-t align-top">
              <td className="p-2 font-medium">{row.value}</td>
              <td className="p-2"><span className={`rounded px-2 py-1 text-xs ${row.status === "pending" ? "bg-amber-100 text-amber-800" : row.status === "approved" ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>{row.status}</span></td>
              <td className="p-2 tabular-nums">
                <span className="font-medium">{row.patient_count}</span>
                {!!row.variation_count && <div className="mt-1 text-xs">
                  <button type="button"
                    className="text-blue-700 underline underline-offset-2 hover:text-blue-900"
                    aria-expanded={Boolean(expandedVariations[row.value])}
                    aria-controls={`institution-variants-${row.value.replace(/[^a-z0-9]/gi, "-")}`}
                    onClick={() => setExpandedVariations(curr => ({
                      ...curr, [row.value]: !curr[row.value],
                    }))}>
                    {expandedVariations[row.value] ? "Hide" : "View"} alternative names
                    ({(row.variations || []).length} names, {row.variation_count} records)
                  </button>
                  {expandedVariations[row.value] && <div
                    id={`institution-variants-${row.value.replace(/[^a-z0-9]/gi, "-")}`}
                    className="mt-2 min-w-[240px] rounded border bg-slate-50 p-2 text-slate-700">
                    <p className="mb-1 font-semibold">Names found in patient records</p>
                    <table className="w-full text-xs">
                      <thead><tr className="border-b">
                        <th scope="col" className="py-1 pr-2 text-left font-medium">Stored institution name</th>
                        <th scope="col" className="py-1 text-right font-medium">Records</th>
                        <th scope="col" className="py-1 pl-2 text-left font-medium">Review</th>
                      </tr></thead>
                      <tbody>
                        <tr className="border-b">
                          <td className="py-1 pr-2">{row.value} (exact master name)</td>
                          <td className="py-1 text-right tabular-nums">{row.exact_count ?? 0}</td>
                          <td className="py-1 pl-2 text-slate-500">Master name</td>
                        </tr>
                        {(row.variations || []).map((variant, index) => <tr
                          key={`${variant.name}-${index}`} className="border-b">
                          <td className="py-1 pr-2 break-words">{variant.name}</td>
                          <td className="py-1 text-right tabular-nums">{variant.count}</td>
                          <td className="py-1 pl-2">
                            <Button type="button" size="sm" variant="outline"
                              disabled={saving === row.value || row.status !== "approved"}
                              onClick={() => standardizeVariation(row, variant)}>
                              Standardize to master
                            </Button>
                          </td>
                        </tr>)}
                        <tr className="font-semibold">
                          <td className="pt-1 pr-2">Total</td>
                          <td className="pt-1 text-right tabular-nums">{row.patient_count}</td>
                          <td className="pt-1 pl-2"> </td>
                        </tr>
                      </tbody>
                    </table>
                    <p className="mt-2 text-slate-500">These names were matched for counting only. Review each spelling before clicking Standardize to master. That action updates only patient records storing that exact variation and retains an audit/backup of original names.</p>
                  </div>}
                </div>}
              </td>
              <td className="p-2 text-xs">{row.suggestions?.map(s => s.value).join("; ") || "—"}</td>
              <td className="p-2 min-w-56">
                {["pending", "unregistered"].includes(row.status) && <Button size="sm" disabled={saving === row.value} onClick={() => review(row, "approve")}>Approve as new</Button>}
                {row.status !== "unregistered" && <div className="mt-2 flex flex-wrap gap-2">
                  {editing === row.value ? (
                    <div className="flex w-full flex-col gap-2">
                      <Input placeholder="Corrected institution name" value={editNames[row.value] ?? row.value}
                        onChange={event => setEditNames(values => ({...values, [row.value]: event.target.value}))}/>
                      <Input placeholder="Reason (optional)" value={editReasons[row.value] || ""}
                        onChange={event => setEditReasons(values => ({...values, [row.value]: event.target.value}))}/>
                      <div className="flex gap-2">
                        <Button type="button" size="sm" disabled={saving === row.value} onClick={() => rename(row)}>Save correction</Button>
                        <Button type="button" size="sm" variant="outline" onClick={() => setEditing("")}>Cancel</Button>
                      </div>
                    </div>
                  ) : <Button type="button" size="sm" variant="outline" disabled={saving === row.value}
                       onClick={() => {setEditing(row.value);setEditNames(values => ({...values, [row.value]: row.value}));}}>Edit spelling</Button>}
                  {Number(row.patient_count) === 0 && <Button type="button" size="sm" variant="outline"
                    disabled={saving === row.value} onClick={() => deleteUnused(row)}>
                    Delete unused
                  </Button>}
                </div>}
                {row.status === "unregistered" && <p className="mt-1 text-xs text-slate-500">Approve as new or merge this historical name before editing.</p>}
                <div className="flex flex-col gap-2 mt-2">
                  <select className="rounded border p-1 text-xs" value={targets[row.value] || ""} onChange={event => setTargets(curr => ({...curr,[row.value]:event.target.value}))}>
                    <option value="">Merge into approved institution…</option>
                    {approved.filter(a => a.value !== row.value).map(a => <option value={a.value} key={a.value}>{a.value}</option>)}
                  </select>
                  <Input placeholder="Reason for merge (required)" value={reasons[row.value] || ""} onChange={event => setReasons(curr => ({...curr,[row.value]:event.target.value}))} />
                  <Button variant="outline" size="sm" disabled={saving === row.value || !targets[row.value] || !reasons[row.value]?.trim()} onClick={() => review(row, "merge")}>Review and merge</Button>
                </div>
              </td>
            </tr>))}</tbody>
        </table>
        {!filtered.length && <p className="p-4 text-slate-500">No institutions match these filters.</p>}
      </div>
    </Card>
  );
}
