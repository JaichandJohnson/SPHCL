import React from "react";

export const DIPHTHERIA_AST_DEFAULTS = [
  "Ceftriaxone",
  "Azithromycin",
  "Penicillin",
  "Tetracycline",
  "Vancomycin",
  "Gentamicin",
];

export const eligibleDiphtheriaCulture = (dataset, test) =>
  String(dataset || "").trim().toLowerCase() === "diphtheria" &&
  /culture/i.test(String(test?.test || test?.testName || "")) &&
  String(test?.result1 || "").trim().toLowerCase() === "positive";

export const getDiphtheriaAstRows = (record, sampleId, testId, organism = "") => {
  const entry = (record?.diphtheria_ast || []).find(
    (candidate) => String(candidate.sample_id) === String(sampleId) &&
      String(candidate.test_id) === String(testId)
  );
  // Do not carry AST interpretations over to a different identified organism.
  if (entry?.organism && organism &&
      String(entry.organism).trim().toLowerCase() !== String(organism).trim().toLowerCase()) return [];
  return entry?.antibiotics || [];
};

export const setDiphtheriaAstRows = (entries, sampleId, testId, antibiotics) => {
  const rest = (entries || []).filter((entry) =>
    !(String(entry.sample_id) === String(sampleId) &&
      String(entry.test_id) === String(testId))
  );
  return [...rest, { sample_id: sampleId, test_id: testId, antibiotics }];
};

const INTERPRETATIONS = [
  ["", "Select interpretation"],
  ["Susceptible", "Susceptible (S)"],
  ["Intermediate", "Intermediate (I)"],
  ["Resistant", "Resistant (R)"],
  ["Susceptible, increased exposure", "Susceptible, increased exposure"],
  ["Not interpreted", "Not interpreted"],
];

export default function DiphtheriaASTEditor({ value = [], onChange, disabled = false }) {
  const defaults = DIPHTHERIA_AST_DEFAULTS.map((antibiotic) =>
    value.find((row) => String(row.antibiotic || "").toLowerCase() === antibiotic.toLowerCase()) ||
    { antibiotic, mic: "", interpretation: "" }
  );
  const extras = value.filter((row) =>
    !DIPHTHERIA_AST_DEFAULTS.some((defaultName) =>
      defaultName.toLowerCase() === String(row.antibiotic || "").toLowerCase()
    )
  );
  const rows = [...defaults, ...extras];
  const update = (index, field, text) => onChange(rows.map((row, pos) =>
    pos === index ? { ...row, [field]: text } : row
  ));

  return (
    <fieldset disabled={disabled} className="rounded-lg border border-blue-200 bg-blue-50/40 p-3">
      <div className="mb-2 text-sm font-semibold text-slate-900">Antibiotic Susceptibility Testing (AST)</div>
      {disabled && (
        <p className="mb-2 text-sm text-amber-700">Enter the organism name under Additional Result to enable AST entry.</p>
      )}
      <p className="mb-3 text-xs text-slate-600">
        Enter the observed MIC and laboratory-approved interpretation. No automatic breakpoint interpretation is performed.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[580px] border-collapse text-sm">
          <thead className="bg-white text-left">
            <tr>
              <th className="border px-2 py-2">Antibiotic name</th>
              <th className="border px-2 py-2">MIC value</th>
              <th className="border px-2 py-2">Interpretation</th>
              <th className="border px-2 py-2">Action</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => {
              const standard = index < DIPHTHERIA_AST_DEFAULTS.length;
              return (
                <tr key={`${index}-${standard ? row.antibiotic : 'custom'}`}>
                  <td className="border bg-white p-1">
                    {standard ? (
                      <span className="block px-2 py-1">{row.antibiotic}</span>
                    ) : (
                      <input className="w-full rounded border px-2 py-1" aria-label="Additional antibiotic name"
                        value={row.antibiotic || ""} placeholder="Antibiotic name"
                        onChange={(event) => update(index, "antibiotic", event.target.value)} />
                    )}
                  </td>
                  <td className="border bg-white p-1">
                    <input className="w-full rounded border px-2 py-1" aria-label={`MIC for ${row.antibiotic || 'new antibiotic'}`}
                      value={row.mic || ""} placeholder="e.g. 0.5 or ≤0.016"
                      onChange={(event) => update(index, "mic", event.target.value)} />
                  </td>
                  <td className="border bg-white p-1">
                    <select className="w-full rounded border px-2 py-1" aria-label={`Interpretation for ${row.antibiotic || 'new antibiotic'}`}
                      value={row.interpretation || ""}
                      onChange={(event) => update(index, "interpretation", event.target.value)}>
                      {INTERPRETATIONS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
                    </select>
                  </td>
                  <td className="border bg-white p-1 text-center">
                    {!standard && <button type="button" className="text-red-600 underline" onClick={() => onChange(rows.filter((_, pos) => pos !== index))}>Remove</button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <button type="button" onClick={() => onChange([...rows, { antibiotic: "", mic: "", interpretation: "" }])}
        className="mt-3 rounded border border-blue-300 bg-white px-3 py-1 text-sm font-medium text-blue-700 hover:bg-blue-50">
        + Add antibiotic
      </button>
    </fieldset>
  );
}
