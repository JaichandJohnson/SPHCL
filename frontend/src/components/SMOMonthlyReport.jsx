import React, { useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

const currentMonth = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
};

export default function SMOMonthlyReport() {
  const [month, setMonth] = useState(currentMonth);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState("");
  const [remarks, setRemarks] = useState({});

  const preview = async () => {
    setLoading(true);
    try {
      const response = await api.get("/reports/smo-monthly", { params: { month } });
      setData(response.data);
      setRemarks({});
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to generate SMO monthly figures");
    } finally {
      setLoading(false);
    }
  };

  const exportReport = async (type) => {
    setExporting(type);
    try {
      const response = await api.post(
        `/reports/smo-monthly/export?month=${encodeURIComponent(month)}&format=${type}`,
        { remarks },
        { responseType: "blob" }
      );
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `MDS_SMO_Monthly_${month}.${type === "pptx" ? "pptx" : "xlsx"}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      toast.error("SMO export failed. Please generate the preview and try again.");
    } finally {
      setExporting("");
    }
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-3 p-4">
        <h2 className="text-lg font-semibold">SMO Monthly Conference Report</h2>
        <p className="text-sm text-slate-600">
          PCR/VPD tables count completed assays and panels using recorded result dates.
          Rabies, Pertussis and Measles–Rubella surveillance count unique patient records
          with completed results and unique positive patients. Other surveillance tables
          count completed tests. Figures can change after corrections.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1 text-sm font-medium">
            <span className="block">Reporting month</span>
            <input className="rounded border p-2" type="month" value={month}
              onChange={(event) => { setMonth(event.target.value); setData(null); }}
            />
          </label>
          <Button type="button" disabled={loading || !month} onClick={preview}>
            {loading ? "Calculating…" : "Generate Preview"}
          </Button>
          {data && (
            <>
              <Button type="button" variant="outline" disabled={Boolean(exporting)}
                onClick={() => exportReport("pptx")}>Export PowerPoint</Button>
              <Button type="button" variant="outline" disabled={Boolean(exporting)}
                onClick={() => exportReport("xlsx")}>Export Excel</Button>
            </>
          )}
        </div>
      </Card>
      {data && (
        <>
          <Card className="p-4">
            <div className="flex flex-wrap gap-4 text-sm">
              <div><strong>Reporting period:</strong> {data.start} to {data.end_exclusive} (end exclusive)</div>
              <div><strong>Completed test records:</strong> {data.total_completed_tests}</div>
              <div><strong>Unmapped completed test names:</strong> {data.unmapped_completed_tests.length}</div>
              <div><strong>Catalogued tests with zero completions:</strong> {data.zero_activity_tests?.length || 0}</div>
            </div>
            <p className="mt-2 text-xs text-amber-800">
              Review all figures and remarks before circulation. Positive interpretations
              remain as recorded by the laboratory.
            </p>
          </Card>
          {data.sections.map((section) => (
            <Card key={section.id} className="overflow-hidden p-4">
              <h3 className="mb-2 text-base font-semibold">{section.title}</h3>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[630px] text-sm">
                  <thead className="bg-slate-100 text-left">
                    <tr>
                      <th className="p-2">{section.kind === "hospital" ? "Hospital" : section.kind === "test" ? "Test" : "District"}</th>
                      <th className="p-2">{["pertussis", "rabies", "mr"].includes(section.id) ? "Patients tested" : "Tests completed"}</th>
                      {section.id === "mr" ? (
                        <><th className="p-2">Positive patients</th><th className="p-2">Measles-positive patients</th><th className="p-2">Rubella-positive patients</th></>
                      ) : (
                        <><th className="p-2">{["pertussis", "rabies"].includes(section.id) ? "Positive patients" : "Positive"}</th><th className="p-2">Remarks</th></>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {section.rows.map((row) => {
                      const key = section.id + "::" + row.name;
                      return (
                        <tr key={key} className="border-t">
                          <td className="p-2">{row.name}</td>
                          <td className="p-2">{row.completed}</td>
                          {section.id === "mr" ? (
                            <><td className="p-2">{row.positive}</td><td className="p-2">{row.measles}</td><td className="p-2">{row.rubella}</td></>
                          ) : (
                            <>
                              <td className="p-2">{row.positive}</td>
                              <td className="p-2">
                                <input className="w-full min-w-40 rounded border p-1"
                                  aria-label={`Remarks for ${section.title} ${row.name}`}
                                  value={remarks[key] === undefined ? row.remarks : remarks[key]}
                                  onChange={(event) => setRemarks((previous) => ({ ...previous, [key]: event.target.value }))}
                                />
                              </td>
                            </>
                          )}
                        </tr>
                      );
                    })}
                    {section.kind !== "test" && (
                      <tr className="border-t bg-slate-50 font-semibold">
                        <td className="p-2">Total</td><td className="p-2">{section.total}</td>
                        {section.id === "mr" ? (
                          <><td className="p-2">{section.positives}</td><td className="p-2">{section.measles}</td><td className="p-2">{section.rubella}</td></>
                        ) : <><td className="p-2">{section.positives}</td><td className="p-2" /></>}
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </Card>
          ))}
          <Card className="space-y-2 p-4">
            <h3 className="font-semibold">Mapping audit: unmatched completed tests</h3>
            <p className="text-sm text-slate-600">
              Routine tests now appear under PCR and Special Serology tests under VPD, even when the name
              is not in the original SMO template. Only completed assays outside the configured
              datasets remain here, if any.
            </p>
            <div className="max-h-56 overflow-y-auto text-sm">
              {data.unmapped_completed_tests.length
                ? data.unmapped_completed_tests.map((row) => (
                  <div key={row.dataset + row.test} className="border-b py-1">
                    {row.dataset} · {row.test} ({row.count})
                  </div>
                ))
                : "No unmatched completed test names."}
            </div>
          </Card>
          <Card className="space-y-2 p-4">
            <h3 className="font-semibold">Test catalogue — zero completions this month</h3>
            <p className="text-sm text-slate-600">
              Includes assays configured in the Routine and Special Serology Test Master,
              sample mappings and active panels, even if no test was completed in the selected
              month. PCR and VPD slides show these tests with zero counts.
            </p>
            <div className="max-h-72 overflow-y-auto text-sm">
              {(data.zero_activity_tests || []).length
                ? data.zero_activity_tests.map((row) => (
                  <div key={row.dataset + row.test} className="border-b py-1">
                    {row.dataset} · {row.test} (0)
                  </div>
                ))
                : "Every configured test has completed results in this month."}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
