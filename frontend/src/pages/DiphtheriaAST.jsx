import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { toast } from "sonner";
import DiphtheriaASTEditor, {
  eligibleDiphtheriaCulture, getDiphtheriaAstRows, setDiphtheriaAstRows,
} from "@/components/DiphtheriaASTEditor";

export default function DiphtheriaAST() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [record, setRecord] = useState(null);
  const [entries, setEntries] = useState([]);
  const [busy, setBusy] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    setBusy(true);
    api.get(`/records/${id}`)
      .then(({ data }) => { if (active) { setRecord(data); setEntries(data.diphtheria_ast || []); } })
      .catch(() => { if (active) toast.error("Unable to load Diphtheria record"); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [id]);

  const cultureTests = (record?.samples || []).flatMap((sample) =>
    (sample.tests || []).filter((test) =>
      eligibleDiphtheriaCulture(sample.dataset || record?.dataset, test)
    ).map((test) => ({ sample, test }))
  );

  const save = async () => {
    if (!record || saving) return;
    setSaving(true);
    try {
      const response = await api.put(`/records/${id}/diphtheria-ast`, {
        entries,
        expected_updated_at: record.updated_at || undefined,
      });
      setRecord((current) => ({ ...current, updated_at: response.data.updated_at }));
      setEntries(response.data.diphtheria_ast || []);
      toast.success("Diphtheria AST saved");
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to save AST. Reload and try again.");
    } finally {
      setSaving(false);
    }
  };

  if (busy) return <div className="p-6">Loading Diphtheria AST…</div>;
  if (!record) return <div className="p-6">Diphtheria record not found.</div>;

  return (
    <div className="space-y-5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold">Diphtheria — Antibiotic Susceptibility Testing</h1>
          <div className="text-sm text-slate-600">{record.name} · {record.lab_number || ""}</div>
        </div>
        <div className="flex gap-2">
          <button className="rounded border bg-white px-4 py-2" onClick={() => navigate('/records')}>Back to Records</button>
          <button className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-50" disabled={!cultureTests.some(({ test }) => String(test.result2 || "").trim()) || saving} onClick={save}>{saving ? "Saving…" : "Save AST"}</button>
        </div>
      </div>
      {!cultureTests.length && <div className="rounded border border-amber-300 bg-amber-50 p-4 text-sm">
        No positive Diphtheria culture result was found. Save that result first in Individual Result Entry.
      </div>}
      {cultureTests.map(({ sample, test }) => (
        <section key={`${sample.id}-${test.id}`} className="rounded-lg border bg-white p-4">
          <h2 className="mb-1 font-semibold">{sample.lab_number || 'Sample'} — {test.test}</h2>
          <p className="mb-3 text-sm"><b>Organism:</b> {test.result2 || "Not entered — enter under Additional Result in Individual Result Entry"}</p>
          <DiphtheriaASTEditor
            disabled={!String(test.result2 || "").trim()}
            value={getDiphtheriaAstRows({ diphtheria_ast: entries }, sample.id, test.id, test.result2)}
            onChange={(rows) => setEntries((current) => setDiphtheriaAstRows(current, sample.id, test.id, rows))}
          />
        </section>
      ))}
    </div>
  );
}
