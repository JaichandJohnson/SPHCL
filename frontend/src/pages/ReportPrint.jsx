import { displayAge, ageSortValue } from "@/lib/age";
import React, { useEffect, useMemo, useState } from "react";
import { flushSync } from "react-dom";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Printer, ArrowLeft } from "@phosphor-icons/react";
import { useNavigate, useSearchParams } from "react-router-dom";
import logo from "@/assets/mds-logo.png";

const EPID_DATASETS = new Set([
  "mr_surveillance",
  "diphtheria",
  "pertussis",
  "typhoid_surveillance",
]);

const DATASET_TITLES = {
  routine: "Laboratory Test Report",
  mr_surveillance: "Measles / Rubella Surveillance Sample Report",
  diphtheria: "Diphtheria Surveillance Report",
  pertussis: "Pertussis Surveillance Report",
  rabies: "National Rabies Control Programme - Rabies Surveillance Report",
  fla: "Amoebic Meningoencephalitis Report",
  special_serology: "Special Serology Report",
  typhoid_surveillance: "Typhoid Surveillance Report",
};

const fmt = (value) => {
  if (!value) return "—";
  const parts = String(value).slice(0, 10).split("-");
  return parts.length === 3
    ? `${parts[2]}/${parts[1]}/${parts[0]}`
    : value;
};

const reportDate = (record) => {
  const dates = (record.samples || []).flatMap((sample) =>
    (sample.tests || [])
      .map((test) => test.result_date)
      .filter(Boolean)
  );
  return dates.sort().at(-1) || record.date;
};



const completedSamples = (record) =>
  (record.samples || [])
    .map((sample) => ({
      ...sample,
      tests: (sample.tests || []).filter(
        (test) =>
          String(test.result1 || "").trim() ||
          String(test.result2 || "").trim()
      ),
    }))
    .filter((sample) => sample.tests.length);


const chunkArray = (items, size) => {
  const chunks = [];
  for (let index = 0; index < items.length; index += size) {
    chunks.push(items.slice(index, index + size));
  }
  return chunks;
};

export default function ReportPrint() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const type = searchParams.get("type") || "individual";
  const [record, setRecord] = useState(null);
  const [records, setRecords] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [testReferences, setTestReferences] = useState([]);
  const [loading, setLoading] = useState(true);
  const [issuing, setIssuing] = useState(false);
  const [reportRemarks, setReportRemarks] = useState("");
  const [selectedPrintRows, setSelectedPrintRows] = useState([]);

  useEffect(() => {
    const load = async () => {
      setLoading(true);

      setReportRemarks(searchParams.get("report_remarks") || "");

      if (type !== "individual") {
        try {
          const payload = JSON.parse(
            localStorage.getItem(
              "mds_consolidated_report_payload"
            ) || "{}"
          );
          setSelectedPrintRows(payload.selectedRows || []);
        } catch {
          setSelectedPrintRows([]);
        }
      }
      try {
        const [optionsResponse, referencesResponse] = await Promise.all([api.get("/options"), api.get("/test-references")]);
        setTestReferences(referencesResponse.data || []);
        setDatasets(
          optionsResponse.data?.datasets ||
            optionsResponse.data?.dataset ||
            []
        );

        if (type === "individual") {
          const id = searchParams.get("id");
          const response = await api.get(`/records/${id}`);
          setRecord(response.data);
          setReportRemarks(response.data.report_remarks || "");
        } else {
          const response = await api.get("/records", {
            params: {
              district: searchParams.get("district") || undefined,
              dataset: searchParams.get("dataset") || undefined,
              date_from: searchParams.get("date_from") || undefined,
              date_to: searchParams.get("date_to") || undefined,
              page: 1,
              page_size: 2000,
            },
          });
          setRecords(response.data?.items || []);
        }
      } finally {
        setLoading(false);
      }
    };

    load();
  }, [searchParams, type]);

  const printedTestRemarks = (test, sample, fallbackDataset) => {
    const dataset = sample?.dataset || fallbackDataset;
    const references = type === "individual" && record && Array.isArray(record.report_reference_snapshot)
      ? record.report_reference_snapshot : testReferences;
    const reference = references.find(item => item.dataset?.toLowerCase() === dataset?.toLowerCase() && item.test?.toLowerCase() === test.test?.toLowerCase() && item.display_on_report !== false);
    const referenceText = reference ? [
      reference.normal_range && `Normal Range: ${reference.normal_range}${reference.unit ? ` ${reference.unit}` : ""}`,
      reference.reference_remarks,
    ].filter(Boolean).join("; ") : "";
    // Sample Remarks are printed below the sample's test table.
    // Do not repeat an identical sample-level explanation in every test row.
    const normalizeRemark = (value) =>
      String(value || "").replace(/\s+/g, " ").trim().toLowerCase();
    const testRemark = String(test.remarks || "").trim();
    const distinctTestRemark =
      normalizeRemark(testRemark) === normalizeRemark(sample?.remarks)
        ? ""
        : testRemark;
    return [referenceText, distinctTestRemark].filter(Boolean).join("; ") || "—";
  };

  const selectedTests = (searchParams.get("tests") || searchParams.get("test") || "")
    .split(",")
    .map((value) => value.trim())
    .filter(Boolean);
  const selectedTestSet = new Set(selectedTests);
  const selectedPanelId = searchParams.get("panel") || "";
  const selectedSpecimen = searchParams.get("specimen") || "";
  const template = searchParams.get("template") || "generic";

  const districtRows = useMemo(() => {
    const panel = (
      datasets.length
        ? []
        : []
    );
    return records.flatMap((item) =>
      completedSamples(item).flatMap((sample) =>
        sample.tests
          .filter(
            (test) =>
              (!selectedTestSet.size || selectedTestSet.has(test.test)) &&
              (!selectedPanelId ||
                (sample.assigned_panels || []).some(
                  (panel) =>
                    panel.panel_id === selectedPanelId &&
                    (panel.tests || []).includes(test.test)
                )) &&
              (!selectedSpecimen ||
                sample.sample_type === selectedSpecimen)
          )
          .map((test, index) => ({
            key: `${item.id}-${sample.id}-${test.id || index}`,
            record: item,
            sample,
            test,
          }))
      )
    );
  }, [
    records,
    selectedTests,
    selectedPanelId,
    selectedSpecimen,
  ]);

  const printReport = async () => {
    if (issuing) return;
    // Open the print window on the user click, before any async request.
    const printWindow = window.open("", "_blank", "width=900,height=700");
    if (type === "individual" && record && !Array.isArray(record.report_reference_snapshot)) {
      setIssuing(true);
      try {
        const response = await api.post(`/records/${record.id}/issue-reference-snapshot`);
        // Ensure the copied report HTML contains the newly frozen reference values.
        flushSync(() => setRecord(previous => ({...previous, ...response.data})));
      } catch (error) {
        if (printWindow) printWindow.close();
        window.alert(error?.response?.data?.detail || "Unable to save report reference information. Printing was cancelled.");
        setIssuing(false);
        return;
      }
      setIssuing(false);
    }
    const reportPages = document.querySelector(".report-pages");
    if (!reportPages) {
      if (printWindow) printWindow.close();
      window.print();
      return;
    }

    if (!printWindow) {
      window.print();
      return;
    }

    const styleNodes = Array.from(
      document.querySelectorAll(
        'link[rel="stylesheet"], style'
      )
    )
      .map((node) => node.outerHTML)
      .join("\n");

    printWindow.document.open();
    printWindow.document.write(`
      <!doctype html>
      <html>
        <head>
          <meta charset="utf-8" />
          <title>Laboratory Report</title>
          ${styleNodes}
          <style>
            @page {
              size: A4 portrait;
              margin: 0;
            }

            html,
            body {
              margin: 0 !important;
              padding: 0 !important;
              width: 100% !important;
              height: auto !important;
              overflow: visible !important;
              background: white !important;
            }

            .report-pages {
              display: block !important;
              width: 100% !important;
              height: auto !important;
              overflow: visible !important;
            }

            .report-page {
              position: relative !important;
              display: block !important;
              box-sizing: border-box !important;
              width: 210mm !important;
              min-height: 297mm !important;
              height: auto !important;
              margin: 0 !important;
              padding: 10mm 10mm 17mm 10mm !important;
              overflow: visible !important;
              box-shadow: none !important;
              break-after: page !important;
              page-break-after: always !important;
            }

            .report-page:last-child {
              break-after: auto !important;
              page-break-after: auto !important;
            }

            .report-page-footer {
              position: absolute !important;
              left: 10mm !important;
              right: 10mm !important;
              bottom: 5mm !important;
            }

            thead {
              display: table-header-group !important;
            }

            tr {
              break-inside: avoid !important;
              page-break-inside: avoid !important;
            }

            @media print {
              .no-print {
                display: none !important;
              }
            }
          </style>
        </head>
        <body>
          ${reportPages.outerHTML}
        </body>
      </html>
    `);
    printWindow.document.close();

    const doPrint = () => {
      printWindow.focus();
      printWindow.print();
    };

    // Allow copied stylesheets and fonts to finish loading.
    if (printWindow.document.readyState === "complete") {
      window.setTimeout(doPrint, 500);
    } else {
      printWindow.addEventListener(
        "load",
        () => window.setTimeout(doPrint, 500),
        { once: true }
      );
    }
  };

  if (loading) {
    return <div className="p-10 text-center">Loading report…</div>;
  }

  return (
    <div className="report-print-root min-h-screen bg-slate-100 py-5 print:min-h-0 print:bg-white print:py-0">
      <div className="no-print mx-auto mb-4 flex max-w-[210mm] justify-between px-3">
        <Button variant="outline" onClick={() => navigate("/reports")}>
          <ArrowLeft size={16} className="mr-2" />
          Back to Reports
        </Button>
        <Button onClick={printReport} disabled={issuing}>
          <Printer size={16} className="mr-2" />
          Print / Save as PDF
        </Button>
      </div>

      {type === "individual" && record?.report_revision_required && (
        <div className="no-print mx-auto mb-4 max-w-[210mm] border border-amber-400 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <strong>Report correction / reissue required.</strong>
          A previously generated individual report may have been distributed.
          Review any earlier copy, then issue the corrected report below;
          retain this warning until report reconciliation is formally recorded.
        </div>
      )}
      {type === "individual" ? (
        record ? (
          <IndividualDocument
            record={record}
            datasets={datasets}
            reportRemarks={reportRemarks}
            printedTestRemarks={printedTestRemarks}
          />
        ) : (
          <div className="p-10 text-center">Record not found.</div>
        )
      ) : (
        <DistrictDocument
          rows={districtRows}
          datasets={datasets}
          district={searchParams.get("district")}
          dataset={searchParams.get("dataset")}
          dateFrom={searchParams.get("date_from")}
          dateTo={searchParams.get("date_to")}
          selectedTests={selectedTests}
          selectedPanelId={selectedPanelId}
          selectedSpecimen={selectedSpecimen}
          template={template}
          reportRemarks={reportRemarks}
          selectedPrintRows={selectedPrintRows}
          printedTestRemarks={printedTestRemarks}
        />
      )}

      <style>{`
        @page {
          size: A4 portrait;
          margin: 0;
        }

        .report-page {
          position: relative;
          box-sizing: border-box;
          width: 210mm;
          min-height: 297mm;
          margin: 0 auto 8mm;
          background: white;
        }

        .report-pages {
          display: block;
        }

        .report-page-footer {
          position: absolute;
          left: 10mm;
          right: 10mm;
          bottom: 5mm;
          display: grid;
          grid-template-columns: 1fr auto 1fr;
          gap: 16px;
          align-items: end;
          border-top: 1px solid #cbd5e1;
          padding-top: 5px;
          font-size: inherit;
          color: #64748b;
        }

        @media print {
          .no-print,
          .app-sidebar,
          .app-header,
          .app-footer {
            display: none !important;
          }

          html,
          body,
          #root,
          #root > div,
          .app-content-shell,
          .app-main,
          .report-print-root,
          .report-print-root > div:not(.no-print) {
            position: static !important;
            display: block !important;
            width: 100% !important;
            min-width: 0 !important;
            max-width: none !important;
            height: auto !important;
            min-height: 0 !important;
            max-height: none !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: visible !important;
            overflow-x: visible !important;
            overflow-y: visible !important;
            contain: none !important;
            transform: none !important;
            background: white !important;
          }

          .report-pages {
            display: block !important;
            width: auto !important;
            height: auto !important;
            overflow: visible !important;
          }

          .report-page {
            position: relative !important;
            display: block !important;
            width: 210mm !important;
            min-height: 297mm !important;
            height: auto !important;
            max-height: none !important;
            margin: 0 !important;
            padding-top: 10mm !important;
            padding-right: 10mm !important;
            padding-bottom: 17mm !important;
            padding-left: 10mm !important;
            box-shadow: none !important;
            overflow: visible !important;
            break-before: auto;
            break-after: page;
            page-break-before: auto;
            page-break-after: always;
            break-inside: auto;
            page-break-inside: auto;
          }

          .report-page:last-child {
            break-after: auto;
            page-break-after: auto;
          }

          .avoid-break,
          tr {
            break-inside: avoid;
            page-break-inside: avoid;
          }

          thead {
            display: table-header-group;
          }
        }
      `}</style>
    </div>
  );
}

function Header({ title }) {
  return (
    <header className="relative min-h-[190px] border-b-2 border-black pb-4 text-center">
      <img
        src={logo}
        alt=""
        className="absolute left-[-43px] top-[-9px] h-56 w-56 rounded-full object-contain"
      />

      <div className="mx-auto flex min-h-[145px] max-w-[500px] flex-col items-center justify-center px-4">
        <div className="text-center text-[15.5pt] font-bold uppercase leading-snug tracking-wide">
          State Public Health and Clinical Laboratory, Trivandrum
        </div>
        <div className="mt-2 text-center text-[13.25pt] font-semibold uppercase">
          Molecular Diagnosis Section
        </div>
      </div>

      <div className="mt-1 text-center text-[13.25pt] font-bold">
        {title}
      </div>
    </header>
  );
}

function IndividualDocument({ record, datasets, reportRemarks, printedTestRemarks }) {
  const samples = completedSamples(record);
  const primaryDataset = samples[0]?.dataset || record.dataset;
  const title =
    DATASET_TITLES[primaryDataset] || "Laboratory Test Report";

  const PAGE_CAPACITY = 17;
  const SAMPLE_OVERHEAD = 2;
  const pages = [];
  let currentPage = [];
  let used = 0;

  samples.forEach((sample, sampleIndex) => {
    const tests = sample.tests || [];
    let offset = 0;

    while (offset < tests.length) {
      const available = PAGE_CAPACITY - used;
      const roomForTests = Math.max(0, available - SAMPLE_OVERHEAD);

      if (roomForTests === 0) {
        if (currentPage.length) pages.push(currentPage);
        currentPage = [];
        used = 0;
        continue;
      }

      const take = Math.min(roomForTests, tests.length - offset);
      currentPage.push({
        sample,
        sampleIndex,
        tests: tests.slice(offset, offset + take),
        startIndex: offset,
        isContinuation: offset > 0,
        isLastChunk: offset + take >= tests.length,
      });

      used += SAMPLE_OVERHEAD + take;
      offset += take;

      if (offset < tests.length || used >= PAGE_CAPACITY) {
        pages.push(currentPage);
        currentPage = [];
        used = 0;
      }
    }
  });

  if (currentPage.length) pages.push(currentPage);
  if (!pages.length) pages.push([]);

  const totalPages = pages.length;

  return (
    <div className="report-pages">
      {pages.map((pageSamples, pageIndex) => {
        const isLastPage = pageIndex === totalPages - 1;

        return (
          <main
            key={`individual-page-${pageIndex}`}
            className="report-page mx-auto bg-white p-[10mm] text-[10.25pt] text-black shadow-lg"
          >
            <Header title={title} />
            {record.report_revision_required && (
              <div className="mt-3 border border-black px-3 py-2 text-[10pt] font-semibold">
                CORRECTED REPORT — SUPERSEDES PRIOR VERSION
                <div className="mt-1 text-[9pt] font-normal">
                  The assigned-test list has been corrected by an administrator.
                  Any previously distributed report should be treated as superseded.
                  Correction recorded: {record.report_revision_marked_at
                    ? new Date(record.report_revision_marked_at).toLocaleDateString("en-IN")
                    : "date recorded in audit history"}.
                </div>
              </div>
            )}

            <section className="mt-4 grid grid-cols-3 gap-x-5 gap-y-2 text-[11.75pt]">
              <Info label="Name" value={record.name} />
              <Info label="Age" value={displayAge(record)} />
              <Info label="Sex" value={record.sex || "—"} />
              <Info
                label="Referred from"
                value={record.requesting_institution || "—"}
              />
              <Info label="District" value={record.district || "—"} />
              <Info label="Received on" value={fmt(record.date)} />
            </section>

            {pageSamples.map((block) => {
              const sample = block.sample;
              return (
                <section
                  key={`${sample.id}-${block.startIndex}`}
                  className="mt-4"
                >
                  <div
                    className={`mb-2 grid border border-black ${
                      EPID_DATASETS.has(sample.dataset)
                        ? "grid-cols-3"
                        : "grid-cols-2"
                    }`}
                  >
                    <InfoCell
                      label={
                        block.isContinuation
                          ? "Specimen No. (continued)"
                          : "Specimen No."
                      }
                      value={sample.lab_number || "—"}
                    />
                    {EPID_DATASETS.has(sample.dataset) && (
                      <InfoCell
                        label="EPID No."
                        value={
                          record.epid_number ||
                          sample.epid_number ||
                          "—"
                        }
                      />
                    )}
                    <InfoCell
                      label="Specimen"
                      value={sample.sample_type || "—"}
                    />
                  </div>

                  <table className="w-full border-collapse border border-black">
                    <thead>
                      <tr>
                        <th className="w-10 border border-black px-2 py-2 text-center">Sl.</th>
                        <th className="border border-black px-3 py-2 text-left">Test</th>
                        <th className="w-52 border border-black px-3 py-2 text-left">Result</th>
                        <th className="w-24 border border-black px-3 py-2 text-left">Result Date</th>
                        <th className="w-36 border border-black px-3 py-2 text-left">Test Remarks</th>
                      </tr>
                    </thead>
                    <tbody>
                      {block.tests.map((test, index) => (
                        <tr key={test.id || index}>
                          <td className="border border-black px-2 py-2 text-center">
                            {block.startIndex + index + 1}
                          </td>
                          <td className="border border-black px-3 py-2">{test.test}</td>
                          <td className="border border-black px-3 py-2 font-semibold">
                            {[test.result1, test.result2].filter(Boolean).join(" / ")}
                          </td>
                          <td className="border border-black px-3 py-2">
                            {fmt(test.result_date)}
                          </td>
                          <td className="border border-black px-3 py-2">
                            {printedTestRemarks(test, sample, record?.dataset)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  {/* AST always follows the standard culture result table. */}
                  {block.isLastChunk && (record.diphtheria_ast || [])
                    .filter((entry) => String(entry.sample_id) === String(sample.id))
                    .map((entry) => {
                      const culture = (sample.tests || []).find((test) =>
                        String(test.id) === String(entry.test_id) &&
                        /culture/i.test(String(test.test || "")) &&
                        String(test.result1 || "").trim().toLowerCase() === "positive" &&
                        String(test.result2 || "").trim()
                      );
                      if (String(sample.dataset || record.dataset).toLowerCase() !== "diphtheria" ||
                          !culture || !(entry.antibiotics || []).length ||
                          String(entry.organism || "").trim().toLowerCase() !==
                            String(culture.result2 || "").trim().toLowerCase()) return null;
                      return (
                        <section key={`${sample.id}-${entry.test_id}-ast`}
                          style={{ breakInside: "avoid", pageBreakInside: "avoid" }}
                          className="mt-4">
                          <h3 className="mb-2 text-[11pt] font-bold">Antibiotic Susceptibility Testing (AST)</h3>
                          <div className="mb-2 text-[10pt]"><b>Organism:</b> {culture.result2}</div>
                          <table className="w-full border-collapse border border-black text-[10pt]">
                            <thead><tr>
                              <th className="border border-black px-3 py-2 text-left">Antibiotic name</th>
                              <th className="border border-black px-3 py-2 text-left">MIC value</th>
                              <th className="border border-black px-3 py-2 text-left">Interpretation</th>
                            </tr></thead>
                            <tbody>{(entry.antibiotics || []).map((row, index) => (
                              <tr key={`${row.antibiotic}-${index}`}>
                                <td className="border border-black px-3 py-2">{row.antibiotic}</td>
                                <td className="border border-black px-3 py-2">{row.mic}</td>
                                <td className="border border-black px-3 py-2">{row.interpretation}</td>
                              </tr>
                            ))}</tbody>
                          </table>
                        </section>
                      );
                    })}

                  {block.isLastChunk && sample.remarks && (
                    <div className="mt-2">
                      <span className="font-semibold">Sample Remarks: </span>
                      {sample.remarks}
                    </div>
                  )}
                </section>
              );
            })}

            {isLastPage && reportRemarks && (
              <section className="mt-4">
                <div className="font-semibold">Remarks:</div>
                <div className="mt-1 whitespace-pre-wrap">
                  {reportRemarks}
                </div>
              </section>
            )}

            <ReportPageFooter
              dateText={fmt(reportDate(record))}
              pageText={`${pageIndex + 1} of ${totalPages}`}
            />
          </main>
        );
      })}
    </div>
  );
}
function DistrictDocument({
  rows,
  datasets,
  district,
  dataset,
  dateFrom,
  dateTo,
  selectedTests,
  selectedPanelId,
  selectedSpecimen,
  template,
  reportRemarks,
  selectedPrintRows,
  printedTestRemarks,
}) {
  const selected = rows.filter(
    (row) =>
      !selectedPrintRows.length ||
      selectedPrintRows.includes(row.key)
  );

  const isPanel = template === "panel";
  const isGeneric = template === "generic";
  const isSurveillance = template === "surveillance";
  const showExtra =
    template === "quantitation" ||
    template === "serotyping" ||
    isPanel;

  const consolidatedReportDate =
    selected
      .map(({ test }) => test.result_date)
      .filter(Boolean)
      .sort()
      .at(-1) || "";

  const headings = [
    "Sl.",
    "Lab No.",
    ...(isSurveillance ? ["EPID No."] : []),
    "Name",
    "Age",
    "Sex",
    "Requesting Institution",
    "Date Received",
    ...(isGeneric || isPanel ? ["Sample"] : []),
    ...(isPanel ? ["Panel"] : []),
    ...(isGeneric || isPanel || isSurveillance || showExtra
      ? ["Test"]
      : []),
    "Result",
    ...(showExtra ? ["Additional Result", "Remarks"] : []),
  ];

  // Conservative row count so long patient/test names and remarks
  // still fit on A4 without being clipped.
  const ROWS_PER_PAGE = showExtra || isPanel ? 16 : 21;
  const pages = chunkArray(selected, ROWS_PER_PAGE);
  const safePages = pages.length ? pages : [[]];
  const totalPages = safePages.length;

  return (
    <div className="report-pages">
      {safePages.map((pageRows, pageIndex) => {
        const pageStartIndex = pageIndex * ROWS_PER_PAGE;
        const isLastPage = pageIndex === totalPages - 1;

        return (
          <main
            key={`consolidated-page-${pageIndex}`}
            className="report-page mx-auto bg-white p-[10mm] text-[8.75pt] text-black shadow-lg"
          >
            <Header title="Consolidated Laboratory Report" />

            <section className="mt-3 grid grid-cols-3 gap-2 border border-black p-2 text-[11.75pt]">
              <Info
                label="District"
                value={district || "Any district"}
              />
              <Info
                label="Specimen"
                value={selectedSpecimen || "All"}
              />
              <Info
                label={isPanel ? "Panel" : "Test"}
                value={
                  isPanel
                    ? "Selected Panel"
                    : selectedTests?.length === 1
                      ? selectedTests[0]
                      : selectedTests?.length > 1
                        ? `${selectedTests.length} selected tests`
                        : "Any test"
                }
              />
            </section>

            <table className="mt-3 w-full border-collapse border border-black">
              <thead>
                <tr>
                  {headings.map((heading) => (
                    <th
                      key={heading}
                      className="border border-black px-1 py-1.5 text-left"
                    >
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>

              <tbody>
                {pageRows.map(
                  ({ record, sample, test, key }, localIndex) => {
                    const globalIndex =
                      pageStartIndex + localIndex;

                    // Group only against the previous row on this same
                    // printed page. The first row of every page always
                    // repeats patient/sample identity for clarity.
                    const previous =
                      localIndex > 0
                        ? pageRows[localIndex - 1]
                        : null;

                    const samePatient =
                      previous?.record?.id === record.id;
                    const sameSample =
                      samePatient &&
                      previous?.sample?.id === sample.id;

                    const panelNames = (
                      sample.assigned_panels || []
                    )
                      .filter((panel) =>
                        (panel.tests || []).includes(test.test)
                      )
                      .map((panel) => panel.panel_name);

                    const panelName = panelNames[0] || "—";

                    return (
                      <tr
                        key={
                          key ||
                          `${record.id}-${sample.id}-${
                            test.id || globalIndex
                          }`
                        }
                      >
                        <td className="border border-black px-1 py-1.5">
                          {globalIndex + 1}
                        </td>
                        <td className="border border-black px-1 py-1.5">
                          {sameSample
                            ? ""
                            : sample.lab_number || "—"}
                        </td>
                        {isSurveillance && (
                          <td className="border border-black px-1 py-1.5">
                            {sameSample
                              ? ""
                              : record.epid_number ||
                                sample.epid_number ||
                                "—"}
                          </td>
                        )}
                        <td className="border border-black px-1 py-1.5">
                          {samePatient ? "" : record.name}
                        </td>
                        <td className="border border-black px-1 py-1.5">
                          {samePatient ? "" : displayAge(record)}
                        </td>
                        <td className="border border-black px-1 py-1.5">
                          {samePatient
                            ? ""
                            : record.sex || "—"}
                        </td>
                        <td className="border border-black px-1 py-1.5">
                          {samePatient
                            ? ""
                            : record.requesting_institution ||
                              "—"}
                        </td>
                        <td className="border border-black px-1 py-1.5">
                          {samePatient
                            ? ""
                            : fmt(record.date)}
                        </td>
                        {(isGeneric || isPanel) && (
                          <td className="border border-black px-1 py-1.5">
                            {sameSample
                              ? ""
                              : sample.sample_type || "—"}
                          </td>
                        )}
                        {isPanel && (
                          <td className="border border-black px-1 py-1.5">
                            {sameSample ? "" : panelName}
                          </td>
                        )}
                        {(isGeneric ||
                          isPanel ||
                          isSurveillance ||
                          showExtra) && (
                          <td className="border border-black px-1 py-1.5 font-medium">
                            {test.test}
                          </td>
                        )}
                        <td className="border border-black px-1 py-1.5 font-semibold">
                          {test.result1 || "—"}
                        </td>
                        {showExtra && (
                          <>
                            <td className="border border-black px-1 py-1.5">
                              {test.result2 || "—"}
                            </td>
                            <td className="border border-black px-1 py-1.5">
                              {printedTestRemarks(test, sample, record?.dataset)}
                            </td>
                          </>
                        )}
                      </tr>
                    );
                  }
                )}
              </tbody>
            </table>

            {isLastPage && reportRemarks && (
              <section className="mt-4">
                <div className="font-semibold">Remarks:</div>
                <div className="mt-1 whitespace-pre-wrap">
                  {reportRemarks}
                </div>
              </section>
            )}

            <ReportPageFooter
              dateText={fmt(consolidatedReportDate)}
              pageText={`${pageIndex + 1} of ${totalPages}`}
            />
          </main>
        );
      })}
    </div>
  );
}
const Info = ({ label, value }) => (
  <div>
    <span className="font-semibold">{label}: </span>
    <span>{value || "—"}</span>
  </div>
);

const InfoCell = ({ label, value }) => (
  <div className="border-r border-black p-2 last:border-r-0">
    <div className="text-[8.75pt] font-semibold uppercase">{label}</div>
    <div className="mt-1 font-medium">{value}</div>
  </div>
);


const ReportPageFooter = ({ dateText, pageText = "1 of 1" }) => (
  <div className="report-page-footer">
    <div>{dateText}</div>
    <div>{pageText}</div>
    <div className="text-right">
      Computer-generated report – Signature not required
    </div>
  </div>
);
