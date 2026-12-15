import React, { useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

const currentPeriod = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return { from: `${year}-${month}-01`, to: `${year}-${month}-${day}` };
};

export default function SMOMonthlyReport() {
  const [dateFrom, setDateFrom] = useState(() => currentPeriod().from);
  const [dateTo, setDateTo] = useState(() => currentPeriod().to);
  const validDates = Boolean(dateFrom && dateTo && dateFrom <= dateTo);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState("");
  const [remarks, setRemarks] = useState({});

  const preview = async () => {
    setLoading(true);
    try {
      const response = await api.get("/reports/smo-monthly", { params: { date_from: dateFrom, date_to: dateTo } });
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
        `/reports/smo-monthly/export?date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}&format=${type}`,
        { remarks },
        { responseType: "blob" }
      );
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `MDS_Monthly_Statistics_${dateFrom}_${dateTo}.${type === "pptx" ? "pptx" : "xlsx"}`;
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
        <h2 className="text-lg font-semibold">Monthly statistics</h2>
        <p className="text-sm text-slate-600">
          Each completed panel counts once, not once per component test. Positive panel
          components and their counts appear in Remarks. Rabies, Pertussis and
          Measles–Rubella surveillance count unique patients with completed results.
          All six surveillance datasets (Diphtheria, Pertussis, MR, FLA, Rabies and
          Typhoid) report distinct cases tested and positive cases, not tests.
          Case tables use test completion dates; the registration total uses registration dates.
          Figures can change after corrections.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1 text-sm font-medium">
            <span className="block">From</span>
            <input className="rounded border p-2" type="date" value={dateFrom}
              onChange={(event) => { setDateFrom(event.target.value); setData(null); }}
            />
          </label>
          <label className="space-y-1 text-sm font-medium">
            <span className="block">To</span>
            <input className="rounded border p-2" type="date" value={dateTo}
              onChange={(event) => { setDateTo(event.target.value); setData(null); }}
            />
          </label>
          <Button type="button" variant="outline" onClick={() => {
            const year = new Date().getFullYear();
            setDateFrom(`${year}-01-01`); setDateTo(`${year}-12-31`); setData(null);
          }}>Current year</Button>
          <Button type="button" disabled={loading || !validDates} onClick={preview}>
            {loading ? "Calculating…" : "Generate Monthly statistics"}
          </Button>
          {!validDates && <span className="text-sm text-red-700">Select valid From and To dates.</span>}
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
              <div><strong>Reporting period:</strong> {data.date_from || dateFrom} to {data.date_to || dateTo}</div>
              <div><strong>All records registered during period:</strong> {data.total_registered_records ?? "—"}</div><div><strong>Tests completed during period:</strong> {data.total_completed_tests}</div>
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
                      <th className="p-2">{section.kind === "test" ? "Tests completed" : "Cases tested"}</th>
                      {section.id === "mr" ? (
                        <><th className="p-2">Positive cases</th><th className="p-2">Measles-positive cases</th><th className="p-2">Rubella-positive cases</th></>
                      ) : (
                        <><th className="p-2">{["pertussis", "rabies"].includes(section.id) ? "Positive cases" : "Positive"}</th><th className="p-2">Remarks</th></>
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
        </>
      )}
    </div>
  );
}
