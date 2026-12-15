import { displayAge, ageSortValue } from "@/lib/age";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import DiphtheriaASTEditor, { eligibleDiphtheriaCulture, getDiphtheriaAstRows, setDiphtheriaAstRows } from "@/components/DiphtheriaASTEditor";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { scheduleDriveSync } from "@/lib/drive";
import NotTestedReasonEditor from "@/components/NotTestedReasonEditor";
import { isNotTested } from "@/lib/notTestedReasons";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  CaretDown,
  CaretUp,
  CaretUpDown,
  FloppyDisk,
  MagnifyingGlass,
  ArrowClockwise,
} from "@phosphor-icons/react";

const FALLBACK_DATASETS = [
  { key: "", label: "All Datasets" },
  { key: "routine", label: "Routine" },
  { key: "mr_surveillance", label: "MR Surveillance" },
  { key: "diphtheria", label: "Diphtheria" },
  { key: "pertussis", label: "Pertussis" },
  { key: "rabies", label: "Rabies" },
  { key: "fla", label: "FLA" },
  { key: "special_serology", label: "Special Serology" },
  { key: "typhoid_surveillance", label: "Typhoid Surveillance" },
];

const DATASET_ORDER = [
  "routine",
  "mr_surveillance",
  "diphtheria",
  "pertussis",
  "rabies",
  "fla",
  "special_serology",
  "typhoid_surveillance",
];

const sortDatasets = (items) => {
  const rank = new Map(
    DATASET_ORDER.map((key, index) => [key, index])
  );

  return [...items].sort((a, b) => {
    const aRank = rank.has(a.key) ? rank.get(a.key) : 999;
    const bRank = rank.has(b.key) ? rank.get(b.key) : 999;

    if (aRank !== bRank) return aRank - bRank;
    return String(a.label).localeCompare(String(b.label));
  });
};

// Compare the numeric lab sequence first; use prefix only for matching numbers.
const compareLabNumbers = (left, right) => {
  const parse = (value) => {
    const text = String(value || "").trim();
    const match = text.match(/^(.*?)\s*(\d+)(?:\s*\/\s*(\d+))?\s*$/);
    return match ? { prefix: match[1].trim(), number: Number(match[2]), year: match[3] ? Number(match[3]) : null, text } : { prefix: text, number: null, year: null, text };
  };
  const a = parse(left);
  const b = parse(right);
  if (a.number !== null && b.number !== null) {
    if (a.number !== b.number) return a.number - b.number;
    const prefix = a.prefix.localeCompare(b.prefix, undefined, { sensitivity: "base" });
    if (prefix) return prefix;
    if (a.year !== b.year) return (a.year ?? -1) - (b.year ?? -1);
  }
  return a.text.localeCompare(b.text, undefined, { numeric: true, sensitivity: "base" });
};

const usesEquivocal = (dataset, testName) =>
  dataset === "special_serology" ||
  (dataset === "mr_surveillance" &&
    ["measles igm", "rubella igm"].includes(String(testName || "").trim().toLowerCase()));

const resultOptionsFor = (dataset, testName) =>
  usesEquivocal(dataset, testName)
    ? ["Positive", "Negative", "Equivocal", "Not Tested"]
    : ["Positive", "Negative", "Indeterminate", "Not Tested"];

const RESULT_OPTIONS = ["Positive", "Negative", "Indeterminate", "Not Tested"];
const TYPHOID_RESULT_OPTIONS = RESULT_OPTIONS;

const displayDate = (value) => {
  if (!value) return "—";
  const parts = String(value).slice(0, 10).split("-");
  return parts.length === 3
    ? `${parts[2]}-${parts[1]}-${parts[0]}`
    : value;
};

const shortEpid = (value) => {
  const parts = String(value || "").trim().split(/\s+/).filter(Boolean);
  return parts.length >= 4 ? parts.slice(-4).join(" ") : value || "—";
};

const resultText = (test) =>
  [test?.result1, test?.result2].filter(Boolean).join(" / ") || "Pending";

const flattenRecords = (records, pendingKeys) => {
  const rows = [];

  records.forEach((record) => {
    (record.samples || []).forEach((sample, sampleIndex) => {
      (sample.tests || []).forEach((test, testIndex) => {
        const key = `${record.id}::${sample.id || sampleIndex}::${
          test.id || testIndex
        }`;

        if (!pendingKeys.has(key)) return;

        rows.push({
          key,
          recordId: record.id,
          sampleId: sample.id,
          sampleIndex,
          testIndex,
          testId: test.id,
          dataset: sample.dataset || record.dataset || "routine",
          labNumber: sample.lab_number || "",
          epidNumber: sample.epid_number || record.epid_number || "",
          date: record.date || "",
          name: record.name || "",
          age: displayAge(record),
          age_sort: ageSortValue(record),
          sex: record.sex || "",
          district: record.district || "",
          requestingInstitution: record.requesting_institution || "",
          sampleType: sample.sample_type || "",
          testName: test.test || "",
          result1: test.result1 || "",
          result2: test.result2 || "",
          resultDate: test.result_date || "",
          testRemarks: test.remarks || "",
          recordRemarks: record.remarks || "",
          status: resultText(test),
        });
      });
    });
  });

  return rows;
};

const sortValue = (row, column) => {
  const values = {
    labNumber: row.labNumber,
    epidNumber: row.epidNumber,
    date: row.date,
    name: row.name,
    age: row.age_sort,
    district: row.district,
    sampleType: row.sampleType,
    testName: row.testName,
    result1: row.result1,
    resultDate: row.resultDate,
  };
  return values[column] ?? "";
};

export default function IndividualResult() {
  const [dataset, setDataset] = useState("");
  const [query, setQuery] = useState("");
  const [records, setRecords] = useState([]);
  const [datasets, setDatasets] = useState(FALLBACK_DATASETS);
  const [panelsByDataset, setPanelsByDataset] = useState({});
  const [panelSampleKey, setPanelSampleKey] = useState("");
  const [panelId, setPanelId] = useState("");
  const [panelResultDate, setPanelResultDate] = useState(
    new Date().toISOString().slice(0, 10)
  );
  const [panelRemarks, setPanelRemarks] = useState("");
  const [pendingKeys, setPendingKeys] = useState(new Set());
  const [dirtyRecords, setDirtyRecords] = useState(new Set());
  const [sort, setSort] = useState({
    column: "date",
    direction: "desc",
  });
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [customResultRows, setCustomResultRows] = useState(new Set());
  const [pageSize, setPageSize] = useState(50);
  const [page, setPage] = useState(1);

  const load = useCallback(async () => {
    setLoading(true);

    try {
      const [recordsResponse, optionsResponse] = await Promise.all([
        api.get("/records", {
          params: {
            search: query.trim() || undefined,
            pending: true,
            page: 1,
            page_size: 500,
          },
        }),
        api.get("/options"),
      ]);

      const loadedRecords = recordsResponse.data?.items || [];
      setRecords(loadedRecords);

      const rawDatasets =
        optionsResponse.data?.datasets ||
        optionsResponse.data?.dataset ||
        [];

      const normalizedDatasets = rawDatasets
        .map((item) => {
          if (typeof item === "string") {
            return { key: item, label: item };
          }

          return {
            key: item.key || item.value || "",
            label:
              item.name ||
              item.label ||
              item.value ||
              item.key ||
              "",
          };
        })
        .filter((item) => item.key && item.label);

      setDatasets(
        normalizedDatasets.length
          ? [
              { key: "", label: "All Datasets" },
              ...sortDatasets(normalizedDatasets),
            ]
          : FALLBACK_DATASETS
      );
      setPanelsByDataset(
        optionsResponse.data?.panels_by_dataset || {}
      );

      const keys = new Set();

      loadedRecords.forEach((record) => {
        (record.samples || []).forEach((sample, sampleIndex) => {
          (sample.tests || []).forEach((test, testIndex) => {
            const result1 = String(test.result1 || "").trim();
            const result2 = String(test.result2 || "").trim();

            if (!result1 && !result2) {
              keys.add(
                `${record.id}::${sample.id || sampleIndex}::${
                  test.id || testIndex
                }`
              );
            }
          });
        });
      });

      setPendingKeys(keys);
      setDirtyRecords(new Set());
      setCustomResultRows(new Set());
      setPage(1);
    } catch {
      toast.error("Failed to load pending records");
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    load();
  }, [load]);

  const rows = useMemo(() => {
    const direction = sort.direction === "asc" ? 1 : -1;

    return flattenRecords(records, pendingKeys)
      .filter((row) => !dataset || row.dataset === dataset)
      .sort((a, b) => {
      const x = sortValue(a, sort.column);
      const y = sortValue(b, sort.column);

      const comparison =
        sort.column === "labNumber" ? compareLabNumbers(x, y) :
        typeof x === "number" && typeof y === "number"
          ? x - y
          : String(x).localeCompare(String(y), undefined, {
              numeric: true,
              sensitivity: "base",
            });

        return comparison * direction;
      });
  }, [records, pendingKeys, dataset, sort]);

  const panelSampleOptions = useMemo(() => {
    const seen = new Set();
    const options = [];

    rows.forEach((row) => {
      const key = `${row.recordId}::${row.sampleId || row.sampleIndex}`;
      if (seen.has(key)) return;
      seen.add(key);

      options.push({
        key,
        recordId: row.recordId,
        sampleId: row.sampleId,
        sampleIndex: row.sampleIndex,
        dataset: row.dataset,
        labNumber: row.labNumber,
        name: row.name,
        sampleType: row.sampleType,
        date: row.date,
      });
    });

    return options.sort((left, right) => {
      const dateCompare = String(left.date || "").localeCompare(
        String(right.date || "")
      );
      if (dateCompare !== 0) return dateCompare;

      return String(left.labNumber || "").localeCompare(
        String(right.labNumber || ""),
        undefined,
        { numeric: true, sensitivity: "base" }
      );
    });
  }, [rows]);

  const selectedPanelSample = panelSampleOptions.find(
    (item) => item.key === panelSampleKey
  );

  const availablePanels = useMemo(() => {
    if (!selectedPanelSample) return [];

    const sampleRows = rows.filter(
      (row) =>
        row.recordId === selectedPanelSample.recordId &&
        row.sampleIndex === selectedPanelSample.sampleIndex
    );
    const pendingTests = new Set(
      sampleRows.map((row) => row.testName)
    );

    const matchingPanels = (panelsByDataset[selectedPanelSample.dataset] || [])
      .filter((panel) =>
        (panel.tests || []).some((test) => pendingTests.has(test))
      );

    const seenPanels = new Set();

    return matchingPanels.filter((panel) => {
      const signature = [
        String(panel.name || "").trim().toLowerCase(),
        ...(panel.tests || [])
          .map((test) => String(test || "").trim().toLowerCase())
          .sort(),
      ].join("::");

      if (seenPanels.has(signature)) return false;
      seenPanels.add(signature);
      return true;
    });
  }, [selectedPanelSample, rows, panelsByDataset]);

  useEffect(() => {
    if (
      panelId &&
      !availablePanels.some((panel) => panel.id === panelId)
    ) {
      setPanelId("");
    }
  }, [availablePanels, panelId]);

  const applyPanelResultDate = (value) => {
    setPanelResultDate(value);

    if (!value || !selectedPanelSample || !panelId) return;

    const panel = availablePanels.find((item) => item.id === panelId);
    if (!panel) return;

    const panelTests = new Set(panel.tests || []);
    let changed = false;

    setRecords((current) =>
      current.map((record) => {
        if (record.id !== selectedPanelSample.recordId) return record;

        const next = structuredClone(record);
        const sample = next.samples?.[selectedPanelSample.sampleIndex];
        if (!sample) return record;

        (sample.tests || []).forEach((test) => {
          const hasResult =
            String(test.result1 || "").trim() ||
            String(test.result2 || "").trim();

          if (panelTests.has(test.test) && hasResult) {
            test.result_date = value;
            changed = true;
          }
        });

        return next;
      })
    );

    if (changed) {
      setDirtyRecords((current) => {
        const next = new Set(current);
        next.add(selectedPanelSample.recordId);
        return next;
      });
    }
  };

  const markAllNegative = () => {
    if (!selectedPanelSample) {
      toast.error("Select a sample");
      return;
    }

    const panel = availablePanels.find(
      (item) => item.id === panelId
    );
    if (!panel) {
      toast.error("Select a test panel");
      return;
    }

    const panelTests = new Set(panel.tests || []);
    const targetRecord = records.find(
      (record) => record.id === selectedPanelSample.recordId
    );
    const targetSample =
      targetRecord?.samples?.[selectedPanelSample.sampleIndex];

    if (!targetSample) {
      toast.error("The selected sample could not be found");
      return;
    }

    const matchingTestIndexes = [];

    (targetSample.tests || []).forEach((test, testIndex) => {
      const rowKey = `${targetRecord.id}::${
        targetSample.id || selectedPanelSample.sampleIndex
      }::${test.id || testIndex}`;

      const currentResult1 = String(test.result1 || "").trim();
      const currentResult2 = String(test.result2 || "").trim();

      if (
        pendingKeys.has(rowKey) &&
        panelTests.has(test.test) &&
        !currentResult1 &&
        !currentResult2
      ) {
        matchingTestIndexes.push(testIndex);
      }
    });

    if (!matchingTestIndexes.length) {
      toast.info("No blank pending tests from this panel were found");
      return;
    }

    setRecords((current) =>
      current.map((record) => {
        if (record.id !== selectedPanelSample.recordId) {
          return record;
        }

        const next = structuredClone(record);
        const sample = next.samples[selectedPanelSample.sampleIndex];

        matchingTestIndexes.forEach((testIndex) => {
          const test = sample.tests[testIndex];
          test.result1 = "Negative";
          test.result_date =
            panelResultDate ||
            new Date().toISOString().slice(0, 10);

          if (panelRemarks.trim()) {
            test.remarks = panelRemarks.trim();
          }
        });

        return next;
      })
    );

    setDirtyRecords((current) => {
      const next = new Set(current);
      next.add(selectedPanelSample.recordId);
      return next;
    });

    toast.success(
      `Negative applied to ${matchingTestIndexes.length} blank pending panel test${
        matchingTestIndexes.length === 1 ? "" : "s"
      }. Existing positive or other entered results were not changed.`
    );
  };

  const selectedPanel = availablePanels.find(
    (item) => item.id === panelId
  );

  const selectedPanelTests = new Set(selectedPanel?.tests || []);

  const orderedRows = useMemo(() => {
    if (!selectedPanelSample) return rows;

    return [...rows].sort((left, right) => {
      const leftSelected =
        left.recordId === selectedPanelSample.recordId &&
        left.sampleIndex === selectedPanelSample.sampleIndex;
      const rightSelected =
        right.recordId === selectedPanelSample.recordId &&
        right.sampleIndex === selectedPanelSample.sampleIndex;

      if (leftSelected !== rightSelected) {
        return leftSelected ? -1 : 1;
      }

      if (leftSelected && panelId) {
        const leftPanel = selectedPanelTests.has(left.testName);
        const rightPanel = selectedPanelTests.has(right.testName);
        if (leftPanel !== rightPanel) return leftPanel ? -1 : 1;
      }

      return 0;
    });
  }, [
    rows,
    selectedPanelSample,
    panelId,
    selectedPanel?.id,
  ]);

  const totalPages = Math.max(
    1,
    Math.ceil(orderedRows.length / pageSize)
  );
  const visibleRows = orderedRows.slice(
    (page - 1) * pageSize,
    page * pageSize
  );

  const toggleSort = (column) => {
    setSort((current) => ({
      column,
      direction:
        current.column === column && current.direction === "asc"
          ? "desc"
          : "asc",
    }));
  };

  const updateRow = (row, field, value) => {
    setRecords((current) =>
      current.map((record) => {
        if (record.id !== row.recordId) return record;

        const next = structuredClone(record);
        const test = next.samples[row.sampleIndex].tests[row.testIndex];

        test[field] = value;

        if ((field === "result1" || field === "result2") &&
            !String(test.result1 || "").trim() &&
            !String(test.result2 || "").trim()) {
          test.result_date = null;
        }

        if (
          (field === "result1" || field === "result2") &&
          value &&
          !test.result_date
        ) {
          const isSelectedPanelTest =
            selectedPanelSample &&
            row.recordId === selectedPanelSample.recordId &&
            row.sampleIndex === selectedPanelSample.sampleIndex &&
            selectedPanelTests.has(test.test);

          test.result_date = isSelectedPanelTest
            ? panelResultDate || new Date().toISOString().slice(0, 10)
            : new Date().toISOString().slice(0, 10);
        }

        return next;
      })
    );

    setDirtyRecords((current) => {
      const next = new Set(current);
      next.add(row.recordId);
      return next;
    });
  };

  const updateAST = (row, antibiotics) => {
    setRecords((current) => current.map((record) =>
      record.id === row.recordId
        ? { ...record, diphtheria_ast: setDiphtheriaAstRows(
            record.diphtheria_ast || [], row.sampleId, row.testId, antibiotics
          ) }
        : record
    ));
    setDirtyRecords((current) => new Set([...current, row.recordId]));
  };

  const saveChanges = async () => {
    if (dirtyRecords.size === 0) {
      toast.info("No changes to save");
      return;
    }

    const changed = records.filter((record) => dirtyRecords.has(record.id));
    const missing = changed.flatMap((record) =>
      (record.samples || []).flatMap((sample) =>
        (sample.tests || []).filter((test) =>
          isNotTested(test.result1) && !String(test.remarks || "").trim()
        ).map((test) => `${sample.lab_number || "Sample"} — ${test.test}`)
      )
    );
    if (missing.length) {
      toast.error(`A reason is required for Not Tested: ${missing.slice(0, 3).join(", ")}`);
      return;
    }

    setSaving(true);

    try {

      for (const record of changed) {
        const firstSample = record.samples?.[0] || {};
        const firstTests = firstSample.tests || [];

        await api.put(`/records/${record.id}`, {
          dataset: firstSample.dataset || record.dataset || "routine",
          date: record.date,
          name: record.name,
          age: record.age ?? null,
          age_years: record.age_years ?? null,
          age_months: record.age_months ?? null,
          age_days: record.age_days ?? null,
          sex: record.sex || null,
          district: record.district,
          requesting_institution:
            record.requesting_institution || null,
          epid_number: record.epid_number || null,
          samples: record.samples.map((sample) => ({
            ...sample,
            tests: (sample.tests || []).map((test) => ({
              ...test,
              result_date: String(test.result1 || "").trim() || String(test.result2 || "").trim()
                ? test.result_date || null
                : null,
            })),
          })),
          remarks: record.remarks || null,

          sample_type: firstSample.sample_type || "",
          tests: firstTests,
          test: firstTests[0]?.test || "",
          result_date: firstTests[0]?.result_date || null,
          results: firstTests.map((test) => ({
            name: test.result1 || "",
            value: test.result2 || "",
          })),
        });
        // Culture results must be saved before linking AST to the sample/test.
        if (record.diphtheria_ast !== undefined) {
          await api.put(`/records/${record.id}/diphtheria-ast`, {
            entries: record.diphtheria_ast,
          });
        }
      }

      scheduleDriveSync();

      const savedIds = new Set(changed.map((record) => record.id));

      setPendingKeys((current) => {
        const next = new Set(current);

        rows.forEach((row) => {
          if (!savedIds.has(row.recordId)) return;

          const record = records.find(
            (item) => item.id === row.recordId
          );
          const test =
            record?.samples?.[row.sampleIndex]?.tests?.[row.testIndex];

          if (
            String(test?.result1 || "").trim() ||
            String(test?.result2 || "").trim()
          ) {
            next.delete(row.key);
          }
        });

        return next;
      });

      setDirtyRecords(new Set());
      toast.success(
        `Saved changes for ${changed.length} patient record${
          changed.length === 1 ? "" : "s"
        }`
      );
    } catch (error) {
      toast.error(
        error?.response?.data?.detail || "Failed to save results"
      );
    } finally {
      setSaving(false);
    }
  };

  const headers = [
    ["labNumber", "Lab #"],
    ["epidNumber", "EPID #"],
    ["date", "Date"],
    ["name", "Patient Name"],
    ["age", "Age"],
    ["district", dataset === "typhoid_surveillance" ? "Requesting Institution" : "District"],
    ["sampleType", "Sample"],
    ["testName", "Test"],
    ["result1", "Result"],
    ["resultDate", "Result Date"],
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
            Fast result entry
          </div>
          <h1 className="mt-1 font-heading text-3xl font-semibold text-slate-900">
            Individual Result Entry
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Rows per page
            <select
              value={pageSize}
              onChange={(event) => {
                setPageSize(Number(event.target.value));
                setPage(1);
              }}
              className="rounded border bg-white p-2"
            >
              {[25, 50, 100].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>

          <Button
            type="button"
            variant="outline"
            onClick={load}
            disabled={loading}
          >
            <ArrowClockwise size={16} className="mr-2" />
            Refresh
          </Button>

          <Button
            type="button"
            onClick={saveChanges}
            disabled={saving || dirtyRecords.size === 0}
            className="bg-blue-600 text-white hover:bg-blue-700"
          >
            <FloppyDisk size={16} className="mr-2" />
            {saving
              ? "Saving…"
              : `Save Changes${
                  dirtyRecords.size ? ` (${dirtyRecords.size})` : ""
                }`}
          </Button>
        </div>
      </div>

      <Card className="border border-slate-200 bg-white p-4 shadow-none">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
            Dataset
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {datasets.map((item) => (
              <button
                type="button"
                key={item.key || "all"}
                onClick={() => {
                  setDataset(item.key);
                  setPage(1);
                }}
                className={`rounded-full border px-3 py-2 text-xs font-medium transition ${
                  dataset === item.key
                    ? "border-blue-300 bg-blue-50 text-blue-700"
                    : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className="relative mt-4">
          <MagnifyingGlass
            size={17}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") load();
            }}
            placeholder="Search by patient name, lab number, patient ID or EPID number"
            className="pl-9"
          />
        </div>
      </Card>

      <Card className="border border-slate-200 bg-white p-4 shadow-none">
        <div className="flex flex-col gap-1">
          <div className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
            Panel Result Tools
          </div>
          <p className="text-xs text-slate-500">
            Mark only blank pending tests in the selected panel as Negative.
            Enter Positive or another exception directly in the relevant test row.
          </p>
        </div>

        {selectedPanelSample && (
          <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900">
            <span className="font-semibold">Currently selected: </span>
            {selectedPanelSample.name} · {selectedPanelSample.labNumber} ·{" "}
            {selectedPanelSample.sampleType}
            {selectedPanel ? ` · Panel: ${selectedPanel.name}` : ""}
          </div>
        )}

        <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-5">
          <Field label="Patient Sample">
            <select
              value={panelSampleKey}
              onChange={(event) => {
                setPanelSampleKey(event.target.value);
                setPanelId("");
                setPage(1);
              }}
              className="w-full rounded border bg-white p-2"
            >
              <option value="">Select sample</option>
              {panelSampleOptions.map((item) => (
                <option key={item.key} value={item.key}>
                  {displayDate(item.date)} · {item.labNumber} · {item.name} · {item.sampleType}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Test Panel">
            <select
              value={panelId}
              onChange={(event) => {
                setPanelId(event.target.value);
                setPage(1);
              }}
              disabled={!selectedPanelSample}
              className="w-full rounded border bg-white p-2"
            >
              <option value="">Select panel</option>
              {availablePanels.map((panel) => (
                <option key={panel.id} value={panel.id}>
                  {panel.name} ({panel.tests?.length || 0} tests)
                </option>
              ))}
            </select>
          </Field>

          <Field label="Result Date">
            <Input
              type="date"
              value={panelResultDate}
              onChange={(event) =>
                applyPanelResultDate(event.target.value)
              }
            />
          </Field>

          <Field label="Remarks">
            <Input
              value={panelRemarks}
              onChange={(event) => setPanelRemarks(event.target.value)}
              placeholder="Optional"
            />
          </Field>

          <div className="flex items-end">
            <Button
              type="button"
              variant="outline"
              onClick={markAllNegative}
              disabled={!panelId}
              className="w-full"
            >
              Mark All Negative
            </Button>
          </div>
        </div>
      </Card>

      <Card className="overflow-hidden border border-slate-200 bg-white shadow-none">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1500px] text-sm">
            <thead className="sticky top-0 z-10 border-b border-slate-200 bg-white">
              <tr className="text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                {headers.map(([column, label]) => (
                  <th key={column} className="px-3 py-2">
                    <button
                      type="button"
                      onClick={() => toggleSort(column)}
                      className="inline-flex items-center gap-1 hover:text-blue-600"
                    >
                      {label}
                      {sort.column !== column ? (
                        <CaretUpDown size={12} />
                      ) : sort.direction === "asc" ? (
                        <CaretUp size={12} />
                      ) : (
                        <CaretDown size={12} />
                      )}
                    </button>
                  </th>
                ))}
                <th className="px-3 py-2">Additional Result</th>
                <th className="px-3 py-2">Test Remarks</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>

            <tbody className="text-slate-700">
              {loading && (
                <tr>
                  <td colSpan={13} className="p-8 text-center text-slate-500">
                    Loading…
                  </td>
                </tr>
              )}

              {!loading && visibleRows.length === 0 && (
                <tr>
                  <td colSpan={13} className="p-10 text-center text-slate-500">
                    No pending results found for the selected dataset or search.
                  </td>
                </tr>
              )}

              {!loading &&
                visibleRows.map((row) => (
                  <React.Fragment key={row.key}>
                  <tr
                    key={row.key}
                    className={`border-b border-slate-100 ${
                      selectedPanelSample &&
                      row.recordId === selectedPanelSample.recordId &&
                      row.sampleIndex === selectedPanelSample.sampleIndex &&
                      selectedPanelTests.has(row.testName)
                        ? "bg-blue-100 ring-1 ring-inset ring-blue-300"
                        : selectedPanelSample &&
                            row.recordId === selectedPanelSample.recordId &&
                            row.sampleIndex === selectedPanelSample.sampleIndex
                          ? "bg-blue-50/60"
                          : "hover:bg-blue-50/40"
                    } ${
                      dirtyRecords.has(row.recordId)
                        ? "bg-amber-50/40"
                        : ""
                    }`}
                  >
                    <td className="px-3 py-2 font-mono text-xs text-slate-900">
                      {row.labNumber}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs">
                      {shortEpid(row.epidNumber)}
                    </td>
                    <td className="px-3 py-2 tabular-nums">
                      {displayDate(row.date)}
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      {row.name}
                    </td>
                    <td className="px-3 py-2">{row.age || "—"}</td>
                    <td className="px-3 py-2">{row.dataset === "typhoid_surveillance" ? row.requestingInstitution : row.district}</td>
                    <td className="px-3 py-2">{row.sampleType}</td>
                    <td className="px-3 py-2 font-medium">{row.testName}</td>
                    <td className="min-w-48 px-3 py-2">
                      {isDengueSerotyping(row.testName) ? (
                        <DengueResultEditor value={row.result1} onChange={value => updateRow(row, "result1", value)} />
                      ) : usesEquivocal(row.dataset, row.testName) ? (
                        <select
                          value={row.result1 || ""}
                          onChange={(event) => updateRow(row, "result1", event.target.value)}
                          className="w-full rounded border bg-white p-2"
                        >
                          <option value="">Pending</option>
                          {row.result1 && !resultOptionsFor(row.dataset, row.testName).includes(row.result1) && (
                            <option value={row.result1}>{row.result1} (existing result)</option>
                          )}
                          {resultOptionsFor(row.dataset, row.testName).map((option) => (
                            <option key={option} value={option}>{option}</option>
                          ))}
                        </select>
                      ) : (
                        <div className="flex flex-col gap-1">
                          <select
                            value={customResultRows.has(row.key) ||
                              (row.result1 && !(
                                row.dataset === "typhoid_surveillance"
                                  ? TYPHOID_RESULT_OPTIONS
                                  : RESULT_OPTIONS
                              ).includes(row.result1))
                                ? "__custom__"
                                : row.result1 || ""}
                            onChange={(event) => {
                              if (event.target.value === "__custom__") {
                                setCustomResultRows((current) => new Set(current).add(row.key));
                              } else {
                                setCustomResultRows((current) => {
                                  const next = new Set(current);
                                  next.delete(row.key);
                                  return next;
                                });
                                updateRow(row, "result1", event.target.value);
                              }
                            }}
                            className="w-full rounded border bg-white p-2"
                          >
                            <option value="">Pending</option>
                            {(row.dataset === "typhoid_surveillance"
                              ? TYPHOID_RESULT_OPTIONS
                              : RESULT_OPTIONS
                            ).map((option) => (
                              <option key={option} value={option}>{option}</option>
                            ))}
                            <option value="__custom__">Type another result…</option>
                          </select>
                          {(customResultRows.has(row.key) ||
                            (row.result1 && !(row.dataset === "typhoid_surveillance"
                              ? TYPHOID_RESULT_OPTIONS
                              : RESULT_OPTIONS).includes(row.result1))) && (
                            <Input
                              value={row.result1}
                              onChange={(event) => updateRow(row, "result1", event.target.value)}
                              placeholder="Enter result"
                            />
                          )}
                        </div>
                      )}
                    </td>
                    <td className="min-w-40 px-3 py-2">
                      <Input
                        type="date"
                        value={row.resultDate}
                        onChange={(event) =>
                          updateRow(
                            row,
                            "result_date",
                            event.target.value
                          )
                        }
                      />
                    </td>
                    <td className="min-w-44 px-3 py-2">
                      <Input
                        value={row.result2}
                        disabled={String(row.result1 || "").trim().toLowerCase() === "not tested"}
                        onChange={(event) =>
                          updateRow(
                            row,
                            "result2",
                            event.target.value
                          )
                        }
                        placeholder="Optional"
                      />
                    </td>
                    <td className="min-w-52 px-3 py-2">
                      {isNotTested(row.result1) ? (
                        <NotTestedReasonEditor
                          value={row.testRemarks}
                          onChange={(value) => updateRow(row, "remarks", value)}
                        />
                      ) : (
                        <Input
                          value={row.testRemarks}
                          onChange={(event) => updateRow(row, "remarks", event.target.value)}
                          placeholder="Optional"
                        />
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={
                          row.status === "Pending"
                            ? "font-medium text-amber-600"
                            : "text-emerald-700"
                        }
                      >
                        {row.status}
                      </span>
                    </td>
                  </tr>
                  {eligibleDiphtheriaCulture(row.dataset, row) && (
                    <tr className="bg-blue-50/50">
                      <td colSpan={13} className="p-3">
                        <div className="mb-2 text-sm font-medium text-slate-700">
                          {row.labNumber} · {String(row.result2 || "").trim()
                            ? `Organism: ${row.result2}`
                            : "Enter the organism name under Additional Result to enable AST entry"}
                        </div>
                        <DiphtheriaASTEditor
                          disabled={!String(row.result2 || "").trim()}
                          value={getDiphtheriaAstRows(
                            records.find((record) => record.id === row.recordId),
                            row.sampleId, row.testId, row.result2
                          )}
                          onChange={(rows) => updateAST(row, rows)}
                        />
                      </td>
                    </tr>
                  )}
                  </React.Fragment>
                ))}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3">
          <div className="text-xs text-slate-500">
            Showing {visibleRows.length} of {rows.length} test rows · Page{" "}
            {page} / {totalPages}
          </div>

          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                setPage((current) => Math.max(1, current - 1))
              }
              disabled={page === 1}
            >
              Prev
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                setPage((current) =>
                  Math.min(totalPages, current + 1)
                )
              }
              disabled={page >= totalPages}
            >
              Next
            </Button>
          </div>
        </div>
      </Card>

      <datalist id="typhoid-result-options">
        {TYPHOID_RESULT_OPTIONS.map((result) => (
          <option key={result} value={result} />
        ))}
      </datalist>
      <datalist id="individual-result-options">
        {RESULT_OPTIONS.map((result) => (
          <option key={result} value={result} />
        ))}
      </datalist>
    </div>
  );
}


const Field = ({ label, children }) => (
  <div>
    <Label className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
      {label}
    </Label>
    <div className="mt-1.5">{children}</div>
  </div>
);


const isDengueSerotyping = (name) => /dengue/i.test(String(name || "")) && /serotyp/i.test(String(name || ""));
const DENGUE_OPTIONS = ["Dengue type 1", "Dengue type 2", "Dengue type 3", "Dengue type 4", "Positive", "Negative", "Not Tested"];
const DengueResultEditor = ({ value, onChange }) => {
  const selected = String(value || "").split(",").map(v => v.trim()).filter(Boolean);
  const toggle = (option) => {
    let next;
    if (selected.includes(option)) next = selected.filter(v => v !== option);
    else if (option === "Positive" || option === "Negative" || option === "Not Tested") next = [option];
    else next = [...selected.filter(v => v !== "Positive" && v !== "Negative" && v !== "Not Tested"), option];
    onChange(next.join(", "));
  };
  return <details className="relative min-w-48 rounded border bg-white p-2">
    <summary className="cursor-pointer text-sm">{value || "Select dengue types"}</summary>
    <div className="mt-2 space-y-1 bg-white">
      {DENGUE_OPTIONS.map(option => <label key={option} className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={selected.includes(option)} onChange={() => toggle(option)} />{option}
      </label>)}
    </div>
  </details>;
};
