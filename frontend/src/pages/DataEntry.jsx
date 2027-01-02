import { displayAge } from "@/lib/age";
import NotTestedReasonEditor from "@/components/NotTestedReasonEditor";
import { isNotTested } from "@/lib/notTestedReasons";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { scheduleDriveSync } from "@/lib/drive";
import { useNavigate, useParams } from "react-router-dom";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  CheckCircle,
  FloppyDisk,
  MagnifyingGlass,
  PencilSimple,
  Plus,
  Trash,
  UsersThree,
  X,
} from "@phosphor-icons/react";
import { RECORDS } from "@/constants/testIds";
import { localDateValue, millisecondsUntilNextDay } from "@/lib/localDate";

const DATASETS = [
  { key: "routine", label: "Routine", prefix: "MDS" },
  { key: "mr_surveillance", label: "MR Surveillance", prefix: "MR" },
  { key: "diphtheria", label: "Diphtheria", prefix: "WD" },
  { key: "pertussis", label: "Pertussis", prefix: "WP" },
  { key: "rabies", label: "Rabies", prefix: "R" },
  { key: "fla", label: "FLA", prefix: "FLA" },
  { key: "special_serology", label: "Special Serology", prefix: "VPD" },
  { key: "typhoid_surveillance", label: "Typhoid Surveillance", prefix: "TSP" },
];

const EPID_TAGS = {
  mr_surveillance: "MR",
  diphtheria: "DTH",
  pertussis: "PTS",
  typhoid_surveillance: "TYF",
};

const DISTRICT_CODES = {
  trivandrum: "TRM",
  thiruvananthapuram: "TRM",
  kollam: "KLM",
  pathanamthitta: "PTM",
  idukki: "IDK",
  alappuzha: "APZ",
  kottayam: "KOT",
  ernakulam: "ENK",
  thrissur: "THR",
  palakkad: "PLK",
  malappuram: "MPM",
  kozhikode: "KZK",
  kannur: "KNU",
  wayanad: "WYD",
  kasaragod: "KSG",
  kasargod: "KSG",
  lakshadweep: "LKD",
  mahe: "MAE",
  "mahe, py": "MAE",
  "mahe, puducherry": "MAE",
};

const PATIENT_EPID_DATASETS = new Set([
  "mr_surveillance",
  "diphtheria",
  "pertussis",
  "typhoid_surveillance",
]);

const DEFAULT_SAMPLE_BY_DATASET = {
  special_serology: "Serum",
  typhoid_surveillance: "Whole Blood",
  diphtheria: "Throat Swab",
};

const patientEpidDataset = (form, defaultDataset) => {
  const values = [
    ...(form.samples || []).map((sample) => sample.dataset),
    defaultDataset,
  ];
  return values.find((value) =>
    PATIENT_EPID_DATASETS.has(value)
  ) || "";
};

const getSavedDataset = () =>
  localStorage.getItem("mds_last_dataset") || "routine";

const makeId = (prefix) =>
  `${prefix}_${crypto.randomUUID?.() || Date.now()}`;

const newTest = (name = "", sources = []) => ({
  id: makeId("test"),
  test: name,
  result1: "",
  result2: "",
  result_date: "",
  remarks: "",
  sources,
});

const newSample = (dataset = getSavedDataset()) => ({
  id: makeId("sample"),
  dataset,
  lab_number: "",
  epid_number: "",
  sample_type: DEFAULT_SAMPLE_BY_DATASET[dataset] || "",
  tests: [],
  assigned_panels: [],
  nvhcp_program: false,
  sample_quality: "",
  transport_condition: "",
  remarks: "",
  testSearch: "",
});

const emptyForm = (dataset = getSavedDataset()) => ({
  dataset,
  date: localDateValue(),
  name: "",
  age_years: "",
  age_months: "",
  age_days: "",
  sex: "",
  district: "Trivandrum",
  requesting_institution: "",
  epid_number: "",
  samples: [],
  remarks: "",
});

const datasetInfo = (key) =>
  DATASETS.find((item) => item.key === key) || DATASETS[0];

const epidPrefix = (dataset, district) => {
  const tag = EPID_TAGS[dataset];
  const normalizedDistrict = String(district || "")
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  const code = DISTRICT_CODES[normalizedDistrict];

  if (!tag || !code) return "";

  const year = String(new Date().getFullYear()).slice(-2);

  if (code === "MAE") return `${tag} IND PD MAE ${year}`;

  return normalizedDistrict === "lakshadweep"
    ? `${tag} IND LK LKD ${year}`
    : `${tag} IND KE ${code} ${year}`;
};

const epidSuffix = (fullValue, dataset, district) => {
  const prefix = epidPrefix(dataset, district);
  const value = String(fullValue || "").trim();

  if (!prefix) return value;
  if (value.startsWith(prefix)) {
    return value.slice(prefix.length).trim();
  }
  return value;
};

// Permit visually identical stored test names despite legacy Unicode and
// whitespace, while preserving backend verification of the unique test ID.
const normalizeTestConfirmationName = (value) =>
  String(value ?? "")
    .normalize("NFKC")
    .replace(/[\u200B-\u200D\u2060\uFEFF]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLocaleLowerCase("en-US");

const normalizeTest = (test, recordResultDate = "") => ({
  id: test.id || makeId("test"),
  test: test.test || test.name || "",
  result1: test.result1 || test.result_1 || test.result || "",
  result2: test.result2 || test.result_2 || "",
  result_date: (String(test.result1 || test.result_1 || test.result || "").trim() ||
    String(test.result2 || test.result_2 || "").trim())
    ? (test.result_date || recordResultDate || "")
    : "",
  remarks: test.remarks || "",
  sources: test.sources || [],
});

const normalizeSamples = (record) => {
  if (Array.isArray(record.samples) && record.samples.length) {
    return record.samples.map((sample) => ({
      id: sample.id || makeId("sample"),
      dataset: sample.dataset || record.dataset || "routine",
      lab_number: sample.lab_number || "",
      epid_number: sample.epid_number || "",
      sample_type: sample.sample_type || "",
      tests: (sample.tests || []).map((test) =>
        normalizeTest(test, record.result_date)
      ),
      assigned_panels: sample.assigned_panels || [],
      nvhcp_program: Boolean(sample.nvhcp_program),
      sample_quality: sample.sample_quality || "",
      transport_condition: sample.transport_condition || "",
      remarks: sample.remarks || "",
      testSearch: "",
    }));
  }

  const tests = (record.tests || []).map((test) =>
    normalizeTest(test, record.result_date)
  );

  return record.sample_type || tests.length
    ? [
        {
          id: makeId("sample"),
          dataset: record.dataset || "routine",
          lab_number: record.lab_number || "",
          epid_number: record.epid_number || "",
          sample_type: record.sample_type || "",
          tests,
          assigned_panels: [],
          sample_quality: "",
          transport_condition: "",
          remarks: "",
          testSearch: "",
        },
      ]
    : [];
};

export default function DataEntry() {
  const { id } = useParams();
  const nav = useNavigate();
  const nameRef = useRef(null);

  const [form, setForm] = useState(emptyForm());
  const [defaultDataset, setDefaultDataset] = useState(getSavedDataset());
  const [opts, setOpts] = useState({
    test: [],
    district: [],
    sample_type: [],
    tests_by_dataset: {},
    sample_types_by_dataset: {},
    sample_mappings_by_dataset: {},
    panels_by_dataset: {},
  });
  const [institutions, setInstitutions] = useState([]);
  const [saving, setSaving] = useState(false);
  const [backdateConfirmation, setBackdateConfirmation] = useState(null);
  const [adminBackdateOverride, setAdminBackdateOverride] = useState(false);
  const [adminBackdateReason, setAdminBackdateReason] = useState("");
  const [existingBackdateAudit, setExistingBackdateAudit] = useState(null);
  const [masterUnlocked, setMasterUnlocked] = useState(false);
  const [sampleRemovalTarget, setSampleRemovalTarget] = useState(null);
  const [sampleRemovalReason, setSampleRemovalReason] = useState("");
  const [sampleRemovalConfirmation, setSampleRemovalConfirmation] = useState("");
  const [sampleRemovalHistory, setSampleRemovalHistory] = useState([]);
  const [testRemovalHistory, setTestRemovalHistory] = useState([]);
  const [removingSample, setRemovingSample] = useState(false);
  const [testRemovalTarget, setTestRemovalTarget] = useState(null);
  const [testRemovalEligibility, setTestRemovalEligibility] = useState(null);
  const [testRemovalReportAcknowledged, setTestRemovalReportAcknowledged] = useState(false);
  const [reportRevisionRequired, setReportRevisionRequired] = useState(false);
  const [testRemovalChecking, setTestRemovalChecking] = useState(false);
  const [testRemovalReason, setTestRemovalReason] = useState("");
  const [testRemovalLabConfirmation, setTestRemovalLabConfirmation] = useState("");
  const [testRemovalNameConfirmation, setTestRemovalNameConfirmation] = useState("");
  const [removingTest, setRemovingTest] = useState(false);
  const [nextLabNumber, setNextLabNumber] = useState(null);

  const [sampleDialogOpen, setSampleDialogOpen] = useState(false);
  const [editingSampleIndex, setEditingSampleIndex] = useState(-1);
  const [sampleDraft, setSampleDraft] = useState(
    newSample(getSavedDataset())
  );

  const [patientDialogOpen, setPatientDialogOpen] = useState(false);
  const [patientSearch, setPatientSearch] = useState("");
  const [patientMatches, setPatientMatches] = useState([]);
  const [patientSearching, setPatientSearching] = useState(false);
  const [pendingDataset, setPendingDataset] = useState(null);
  const cleanSnapshot = useRef(JSON.stringify(emptyForm(getSavedDataset())));
  const cleanRecordId = useRef(null);
  const [formReady, setFormReady] = useState(false);

  const isDirty = formReady && JSON.stringify(form) !== cleanSnapshot.current;

  const switchToBlank = (dataset) => {
    localStorage.setItem("mds_last_dataset", dataset);
    setDefaultDataset(dataset);
    const blank = emptyForm(dataset);
    cleanSnapshot.current = JSON.stringify(blank);
    cleanRecordId.current = null;
    setForm(blank);
    setAdminBackdateOverride(false);
    setAdminBackdateReason("");
    setExistingBackdateAudit(null);
    setSampleDialogOpen(false);
    setEditingSampleIndex(-1);
    setSampleDraft(newSample(dataset));
    setPatientDialogOpen(false);
    setPendingDataset(null);
    if (id) nav("/entry");
    window.setTimeout(() => nameRef.current?.focus(), 0);
  };

  useEffect(() => {
    if (!id) {
      window.setTimeout(() => nameRef.current?.focus(), 0);
    }
  }, [id]);

  useEffect(() => {
    let timer;

    const schedule = () => {
      timer = window.setTimeout(() => {
        const today = localDateValue();
        setForm((current) => {
          const previousDefault = localDateValue(
            new Date(Date.now() - 24 * 60 * 60 * 1000)
          );
          return !id && current.date === previousDefault
            ? { ...current, date: today }
            : current;
        });
        schedule();
      }, millisecondsUntilNextDay());
    };

    schedule();
    return () => window.clearTimeout(timer);
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    // A route change from Edit to New must clear every edit-only field.
    const blank = emptyForm(getSavedDataset());
    cleanSnapshot.current = JSON.stringify(blank);
    cleanRecordId.current = id || null;
    setFormReady(false);
    setForm(blank);
    setAdminBackdateOverride(false);
    setAdminBackdateReason("");
    setExistingBackdateAudit(null);
    setSampleDialogOpen(false);
    setEditingSampleIndex(-1);
    setSampleDraft(newSample(getSavedDataset()));
    setPatientDialogOpen(false);
    setPatientSearch("");
    setPatientMatches([]);
    setNextLabNumber(null);
    setSampleRemovalHistory([]);
    setTestRemovalHistory([]);
    setSampleRemovalTarget(null);
    setTestRemovalTarget(null);
    setReportRevisionRequired(false);

    const load = async () => {
      try {
        const [optionsResponse, masterResponse] = await Promise.all([
          api.get("/options"),
          api.get("/master/status"),
        ]);
        if (cancelled) return;
        setMasterUnlocked(Boolean(masterResponse.data?.unlocked));
        setOpts((current) => ({
          ...current,
          ...optionsResponse.data,
        }));

        if (id) {
          const response = await api.get(`/records/${id}`);
          if (cancelled) return;
          const record = response.data;
          const loadedDataset =
            record.samples?.[0]?.dataset ||
            record.dataset ||
            "routine";

          setDefaultDataset(loadedDataset);
          const loadedForm = {
            dataset: loadedDataset,
            date: record.date || "",
            name: record.name || "",
            age_years: record.age_years ?? record.age ?? "",
            age_months: record.age_months ?? "",
            age_days: record.age_days ?? "",
            sex: record.sex || "",
            district: record.district || "Trivandrum",
            requesting_institution:
              record.requesting_institution || "",
            epid_number: record.epid_number || "",
            samples: normalizeSamples(record),
            remarks: record.remarks || "",
            expected_updated_at: record.updated_at || "",
          };
          cleanSnapshot.current = JSON.stringify(loadedForm);
          setForm(loadedForm);
          setExistingBackdateAudit(record.admin_backdate_registration || null);
          setSampleRemovalHistory(Array.isArray(record.sample_removal_history) ? record.sample_removal_history : []);
          setTestRemovalHistory(Array.isArray(record.test_removal_history) ? record.test_removal_history : []);
          setReportRevisionRequired(Boolean(record.report_revision_required));
        }
        if (!cancelled) setFormReady(true);
      } catch (error) {
        if (!cancelled) {
          console.error(error);
          toast.error("Failed to load New Record data");
        }
      }
    };

    load();
    return () => { cancelled = true; };
  }, [id]);

  useEffect(() => {
    if (id || !defaultDataset) {
      setNextLabNumber(null);
      return;
    }

    let cancelled = false;
    api
      .get("/lab-number/preview", {
        params: { dataset: defaultDataset },
      })
      .then((response) => {
        if (!cancelled) setNextLabNumber(response.data);
      })
      .catch(() => {
        if (!cancelled) setNextLabNumber(null);
      });

    return () => {
      cancelled = true;
    };
  }, [defaultDataset, id]);

  useEffect(() => {
    const query = form.requesting_institution.trim();
    if (!query) {
      setInstitutions([]);
      return;
    }

    const timer = window.setTimeout(async () => {
      try {
        const response = await api.get("/institutions", {
          params: { search: query },
        });
        setInstitutions(response.data?.items || response.data || []);
      } catch {
        setInstitutions([]);
      }
    }, 250);

    return () => window.clearTimeout(timer);
  }, [form.requesting_institution]);

  const mappingsForDataset = (dataset) =>
    opts.sample_mappings_by_dataset?.[dataset] || [];

  const sampleTypesForDataset = (dataset) => {
    const mappings = mappingsForDataset(dataset);
    if (mappings.length) {
      return mappings
        .map((mapping) => mapping.sample_type)
        .filter(Boolean);
    }

    const values = opts.sample_types_by_dataset?.[dataset];
    return Array.isArray(values) && values.length
      ? values
      : opts.sample_type || [];
  };

  const mappingForDraft = useMemo(
    () =>
      mappingsForDataset(sampleDraft.dataset).find(
        (mapping) =>
          String(mapping.sample_type || "").toLowerCase() ===
          String(sampleDraft.sample_type || "").toLowerCase()
      ),
    [sampleDraft.dataset, sampleDraft.sample_type, opts]
  );

  const testsForDraft = useMemo(() => {
    if (mappingForDraft) return mappingForDraft.tests || [];

    const values = opts.tests_by_dataset?.[sampleDraft.dataset];
    return Array.isArray(values) && values.length
      ? values
      : opts.test || [];
  }, [mappingForDraft, opts, sampleDraft.dataset]);

  const selectableItems = useMemo(() => {
    if (!sampleDraft.sample_type) return [];

    const query = String(sampleDraft.testSearch || "")
      .trim()
      .toLowerCase();

    const explicitlyMappedPanels = new Set(
      mappingForDraft?.panels || []
    );
    const allowedTests = new Set(
      (testsForDraft || []).map((test) =>
        String(test || "").trim().toLowerCase()
      )
    );
    const hasExplicitPanelMapping =
      explicitlyMappedPanels.size > 0;

    const uniquePanels = new Map();

    (
      opts.panels_by_dataset?.[sampleDraft.dataset] || []
    ).forEach((panel) => {
      const panelTests = [...new Set(
        (panel.tests || [])
          .map((test) => String(test || "").trim())
          .filter(Boolean)
      )];

      const fullyCompatible =
        panelTests.length > 0 &&
        allowedTests.size > 0 &&
        panelTests.every((test) =>
          allowedTests.has(test.toLowerCase())
        );

      const permitted = hasExplicitPanelMapping
        ? explicitlyMappedPanels.has(panel.id)
        : fullyCompatible;

      if (!permitted) return;

      const key =
        panel.id || String(panel.name || "").trim().toLowerCase();
      if (!key || uniquePanels.has(key)) return;

      uniquePanels.set(key, {
        key: `panel::${panel.id}`,
        name: panel.name,
        kind: "panel",
        tests: panelTests,
      });
    });

    const panels = [...uniquePanels.values()].sort((left, right) =>
      String(left.name).localeCompare(String(right.name), undefined, {
        sensitivity: "base",
      })
    );

    const tests = [...new Set(testsForDraft)]
      .sort((left, right) =>
        String(left).localeCompare(String(right), undefined, {
          sensitivity: "base",
        })
      )
      .map((test) => ({
        key: `test::${test}`,
        name: test,
        kind: "test",
        tests: [],
      }));

    return [...panels, ...tests].filter(
      (item) =>
        !query ||
        String(item.name).toLowerCase().includes(query)
    );
  }, [
    opts,
    sampleDraft.dataset,
    sampleDraft.testSearch,
    mappingForDraft,
    testsForDraft,
  ]);

  const updateDefaultDataset = (dataset) => {
    if (dataset === defaultDataset || saving || !formReady) return;
    if (isDirty) {
      setPendingDataset(dataset);
      return;
    }
    switchToBlank(dataset);
  };

  const searchExistingPatients = async () => {
    const query = patientSearch.trim();

    if (!query) {
      toast.error("Enter a patient name, patient ID, lab number or EPID number");
      return;
    }

    setPatientSearching(true);

    try {
      const response = await api.get("/records", {
        params: {
          search: query,
          page: 1,
          page_size: 50,
        },
      });

      setPatientMatches(response.data?.items || []);

      if (!(response.data?.items || []).length) {
        toast.info("No matching patients found");
      }
    } catch {
      toast.error("Failed to search existing patients");
    } finally {
      setPatientSearching(false);
    }
  };

  const selectExistingPatient = (record) => {
    setPatientDialogOpen(false);
    nav(`/entry/${record.id}`);
  };

  const openNewSample = () => {
    setEditingSampleIndex(-1);
    const draft = newSample(defaultDataset);
    setSampleDraft(applyAutoAssignments(draft));
    setSampleDialogOpen(true);
  };

  const openEditSample = (index) => {
    setEditingSampleIndex(index);
    setSampleDraft(structuredClone(form.samples[index]));
    setSampleDialogOpen(true);
  };

  const assignPanelToDraft = (next, panel) => {
    if (!panel) return next;

    next.assigned_panels = next.assigned_panels || [];
    next.tests = next.tests || [];

    if (
      !next.assigned_panels.some(
        (item) => item.panel_id === panel.id
      )
    ) {
      next.assigned_panels.push({
        panel_id: panel.id,
        panel_name: panel.name,
        tests: [...new Set(panel.tests || [])],
        source: "sample_mapping",
      });
    }

    (panel.tests || []).forEach((name) => {
      const existing = next.tests.find(
        (test) => test.test === name
      );
      const source = {
        type: "panel",
        id: panel.id,
        name: panel.name,
      };

      if (existing) {
        existing.sources = existing.sources || [];
        if (
          !existing.sources.some(
            (item) =>
              item.type === "panel" &&
              item.id === panel.id
          )
        ) {
          existing.sources.push(source);
        }
      } else {
        next.tests.push(newTest(name, [source]));
      }
    });

    return next;
  };

  // Populate the actual tests when a sample type is chosen, not just a hint.
  // A panel contributes its component tests without requiring separate
  // standalone test mapping for those components.
  const applyAutoAssignments = (draft) => {
    const mapping = (opts.sample_mappings_by_dataset?.[draft.dataset] || [])
      .find((item) =>
        String(item.sample_type || "").trim().toLowerCase() ===
        String(draft.sample_type || "").trim().toLowerCase()
      );
    if (!mapping) return draft;

    if (mapping.auto_assign) {
      (mapping.tests || []).forEach((name) => {
        if (!draft.tests.some((test) => test.test === name)) {
          draft.tests.push(newTest(name, [
            { type: "mapping", id: null, name: null },
          ]));
        }
      });
    }

    if (mapping.auto_assign_panels) {
      const approvedPanels = new Set(mapping.panels || []);
      (opts.panels_by_dataset?.[draft.dataset] || []).forEach((panel) => {
        if (
          approvedPanels.has(panel.id) &&
          panel.active !== false &&
          (panel.tests || []).length
        ) {
          assignPanelToDraft(draft, panel);
        }
      });
    }
    return draft;
  };

  const updateDraft = (key, value) => {
    setSampleDraft((current) => {
      const next = { ...current, [key]: value };

      if (key === "dataset") {
        next.sample_type = DEFAULT_SAMPLE_BY_DATASET[value] || "";
        next.tests = [];
        next.assigned_panels = [];
        next.epid_number = "";
        next.testSearch = "";
        applyAutoAssignments(next);
      }

      if (key === "sample_type" && String(current.sample_type || "").trim().toLowerCase() !== String(value || "").trim().toLowerCase()) {
        // Never silently retain tests from another sample type.
        next.tests = [];
        next.assigned_panels = [];
        next.testSearch = "";
        applyAutoAssignments(next);
      }

      return next;
    });
  };

  const addSelection = (value) => {
    if (!value) return;

    setSampleDraft((current) => {
      const next = structuredClone(current);
      if (value.startsWith("panel::")) {
        const panelId = value.slice(7);
        const explicitlyMapped = new Set(
          mappingForDraft?.panels || []
        );
        const panel = (
          opts.panels_by_dataset?.[next.dataset] || []
        ).find((item) => item.id === panelId);

        if (!panel) return current;

        const allowedTests = new Set(
          (testsForDraft || []).map((test) =>
            String(test || "").trim().toLowerCase()
          )
        );
        const fullyCompatible =
          (panel.tests || []).length > 0 &&
          (panel.tests || []).every((test) =>
            allowedTests.has(
              String(test || "").trim().toLowerCase()
            )
          );

        if (
          explicitlyMapped.size > 0
            ? !explicitlyMapped.has(panelId)
            : !fullyCompatible
        ) {
          toast.error(
            "This panel is not valid for the selected sample type"
          );
          return current;
        }

        assignPanelToDraft(next, panel);
      } else {
        const name = value.startsWith("test::")
          ? value.slice(6)
          : value;

        if (!next.tests.some((test) => test.test === name)) {
          next.tests.push(
            newTest(name, [{ type: "manual", id: null, name: null }])
          );
        } else {
          toast.info("The selected test is already added");
          return current;
        }
      }

      next.testSearch = "";
      return next;
    });
  };

  const removeDraftTest = (index) => {
    setSampleDraft((current) => ({
      ...current,
      tests: current.tests.filter(
        (_, testIndex) => testIndex !== index
      ),
    }));
  };

  const conditionRequiredDatasets = new Set([
    "mr_surveillance",
    "diphtheria",
    "pertussis",
  ]);

  const sampleSupportsNvhcp = (sample) =>
    (sample.tests || []).some((test) =>
      [
        "Hepatitis B Virus quantitation",
        "Hepatitis C Virus quantitation",
      ].includes(test.test)
    );

  const saveSampleDraft = () => {
    if (!sampleDraft.dataset || !sampleDraft.sample_type) {
      toast.error("Select the dataset and sample type");
      return;
    }

    if (!sampleDraft.tests.length) {
      toast.error("Select at least one test");
      return;
    }

    const duplicateIndex = form.samples.findIndex((sample, index) =>
      index !== editingSampleIndex &&
      String(sample.sample_type || "").trim().toLowerCase() === String(sampleDraft.sample_type || "").trim().toLowerCase()
    );
    if (duplicateIndex >= 0) {
      toast.error("This specimen type has already been added to this patient record. If needed, open a new record.");
      return;
    }

    const normalizedSampleQuality = String(
      sampleDraft.sample_quality || ""
    ).trim();
    const normalizedTransportCondition = String(
      sampleDraft.transport_condition || ""
    ).trim();

    if (
      conditionRequiredDatasets.has(sampleDraft.dataset) &&
      !normalizedSampleQuality
    ) {
      toast.error("Sample Quality is required for this dataset");
      return;
    }

    if (
      conditionRequiredDatasets.has(sampleDraft.dataset) &&
      !normalizedTransportCondition
    ) {
      toast.error("Transport Condition is required for this dataset");
      return;
    }

    if (
      EPID_TAGS[sampleDraft.dataset] &&
      !epidPrefix(sampleDraft.dataset, form.district)
    ) {
      toast.error(
        "The selected district does not have a configured EPID code"
      );
      return;
    }

    const prefix = epidPrefix(
      sampleDraft.dataset,
      form.district
    );
    const suffix = epidSuffix(
      sampleDraft.epid_number,
      sampleDraft.dataset,
      form.district
    );
    const savedDraft = {
      ...sampleDraft,
      sample_quality: normalizedSampleQuality,
      transport_condition: normalizedTransportCondition,
      nvhcp_program: sampleSupportsNvhcp(sampleDraft)
        ? Boolean(sampleDraft.nvhcp_program)
        : false,
      epid_number:
        prefix && suffix ? `${prefix} ${suffix}` : prefix || "",
      testSearch: "",
    };

    setForm((current) => {
      const samples = [...current.samples];

      if (editingSampleIndex >= 0) {
        samples[editingSampleIndex] = savedDraft;
      } else {
        samples.push(savedDraft);
      }

      return {
        ...current,
        dataset: samples[0]?.dataset || current.dataset,
        samples,
      };
    });

    setSampleDialogOpen(false);
  };

  const removeSample = (index) => {
    const sample = form.samples[index];
    if (id && sample?.lab_number) {
      if (!masterUnlocked) {
        toast.error("Unlock Master Data to remove a registered sample.");
        return;
      }
      if (isDirty) {
        toast.error("Save or discard other edits before removing a registered sample.");
        return;
      }
      if (form.samples.length <= 1) {
        toast.error("The last remaining registered sample cannot be removed.");
        return;
      }
      if ((sample.tests || []).some((test) =>
        ["result1", "result2", "result_date", "remarks"].some((field) =>
          String(test[field] || "").trim()
        )
      ) || String(sample.remarks || "").trim()) {
        toast.error("Samples with results, result dates, or remarks cannot be removed.");
        return;
      }
      setSampleRemovalTarget({
        id: sample.id,
        labNumber: sample.lab_number,
        sampleType: sample.sample_type,
        dataset: sample.dataset,
      });
      setSampleRemovalReason("");
      setSampleRemovalConfirmation("");
      return;
    }
    setForm((current) => ({
      ...current,
      samples: current.samples.filter(
        (_, sampleIndex) => sampleIndex !== index
      ),
    }));
  };

  const confirmAdminSampleRemoval = async () => {
    const target = sampleRemovalTarget;
    if (!id || !target || removingSample) return;
    const reason = sampleRemovalReason.trim();
    if (isDirty) {
      toast.error("Reload or save other changes before removing the sample.");
      return;
    }
    if (reason.length < 10 || sampleRemovalConfirmation.trim() !== target.labNumber) {
      toast.error("Enter a reason and type the exact laboratory number to confirm.");
      return;
    }
    setRemovingSample(true);
    try {
      await api.post(
        "/records/" + encodeURIComponent(id) + "/samples/" +
          encodeURIComponent(target.id) + "/admin-remove",
        {
          reason,
          confirm_lab_number: sampleRemovalConfirmation.trim(),
          expected_updated_at: form.expected_updated_at,
        }
      );
      setSampleRemovalTarget(null);
      toast.success("Registered sample " + target.labNumber + " removed; audit history preserved.");
      nav("/records");
    } catch (error) {
      if (error?.response?.status === 403) setMasterUnlocked(false);
      toast.error(
        error?.response?.data?.detail ||
        "Sample could not be removed. Refresh the record and try again."
      );
    } finally {
      setRemovingSample(false);
    }
  };

  const requestAdminTestRemoval = async (sample, test) => {
    if (!id || !masterUnlocked || isDirty) {
      toast.error("Unlock Master Data and save or discard other edits first.");
      return;
    }
    if (!sample.lab_number || !sample.id || !test.id) {
      toast.error("Select an existing registered test.");
      return;
    }
    setTestRemovalTarget({
      sampleId: sample.id, testId: test.id,
      labNumber: sample.lab_number, name: test.test,
    });
    setTestRemovalReason("");
    setTestRemovalLabConfirmation("");
    setTestRemovalNameConfirmation("");
    setTestRemovalEligibility(null);
    setTestRemovalReportAcknowledged(false);
    setTestRemovalChecking(true);
    try {
      const response = await api.get(
        "/records/" + encodeURIComponent(id) + "/samples/" +
        encodeURIComponent(sample.id) + "/tests/" +
        encodeURIComponent(test.id) + "/admin-remove-check"
      );
      setTestRemovalEligibility(response.data);
    } catch (error) {
      setTestRemovalEligibility({
        eligible: false,
        reasons: [error?.response?.data?.detail || "Unable to verify the stored test. Reload the record."]
      });
      if (error?.response?.status === 403) setMasterUnlocked(false);
    } finally {
      setTestRemovalChecking(false);
    }
  };

  const confirmAdminTestRemoval = async () => {
    const target = testRemovalTarget;
    if (!id || !target || removingTest) return;
    if (testRemovalChecking || !testRemovalEligibility?.eligible) {
      toast.error("Removal eligibility has not been confirmed. Reload and check the saved test.");
      return;
    }
    if (isDirty) {
      toast.error("Save or discard other changes before removing a test.");
      return;
    }
    if (testRemovalEligibility.requires_report_revision_ack && !testRemovalReportAcknowledged) {
      toast.error("Confirm the report revision obligation before removing this test.");
      return;
    }
    if (testRemovalReason.trim().length < 10) {
      toast.error("Enter a removal reason with at least 10 characters.");
      return;
    }
    if (testRemovalLabConfirmation.trim() !== String(target.labNumber || "").trim()) {
      toast.error("Laboratory number does not match. Type the exact lab number shown at the top of this dialog.");
      return;
    }
    const savedTestName = String(testRemovalEligibility?.test_name || "");
    if (!savedTestName ||
        normalizeTestConfirmationName(testRemovalNameConfirmation) !==
        normalizeTestConfirmationName(savedTestName)) {
      toast.error(
        "Test-name confirmation does not match the assigned saved test. " +
        "Check that the full name is entered."
      );
      return;
    }
    setRemovingTest(true);
    try {
      await api.post(
        "/records/" + encodeURIComponent(id) + "/samples/" +
          encodeURIComponent(target.sampleId) + "/tests/" +
          encodeURIComponent(target.testId) + "/admin-remove",
        {
          reason: testRemovalReason.trim(),
          confirm_lab_number: testRemovalLabConfirmation.trim(),
          confirm_test_name: savedTestName,
          expected_updated_at: form.expected_updated_at,
          acknowledge_report_revision: Boolean(testRemovalEligibility.requires_report_revision_ack &&
            testRemovalReportAcknowledged),
        }
      );
      toast.success("Test removed with audit history; all other tests retained.");
      setTestRemovalTarget(null);
      window.location.reload();
    } catch (error) {
      if (error?.response?.status === 403) setMasterUnlocked(false);
      toast.error(error?.response?.data?.detail ||
        "Test could not be removed. Reload the record and check whether results remain.");
    } finally {
      setRemovingTest(false);
    }
  };

  const save = async (event, switchDataset = null, backdateConfirmed = false) => {
    event?.preventDefault?.();

    if (!form.name || !form.date || !form.district) {
      toast.error("Patient Name, Date and District are required");
      return false;
    }

    if (!form.samples.length) {
      toast.error("Add at least one sample");
      return false;
    }

    const keys = form.samples.map((sample) => String(sample.sample_type || "").trim().toLowerCase());
    if (new Set(keys).size !== keys.length) {
      toast.error("Duplicate sample types are not allowed. Add tests to the existing sample.");
      return false;
    }

    if (!id && adminBackdateOverride && (!masterUnlocked || form.date >= localDateValue())) {
      toast.error("Administrator backdating requires an earlier date and an active Master Data unlock.");
      return false;
    }
    if (!id && adminBackdateOverride &&
      (adminBackdateReason.trim().length < 10 || adminBackdateReason.trim().length > 1000)) {
      toast.error("Enter an override reason between 10 and 1000 characters.");
      return false;
    }

    // Confirm backdating before any write, including Save & Switch.
    // Existing server-side date and lab-number validations still apply.
    if (!backdateConfirmed && form.date < localDateValue()) {
      setBackdateConfirmation({ switchDataset });
      return false;
    }

    setSaving(true);

    try {
      const samples = form.samples.map((sample) => ({
        id: sample.id,
        dataset: sample.dataset,
        lab_number: sample.lab_number || null,
        sample_type: sample.sample_type,
        remarks: sample.remarks || null,
        assigned_panels: sample.assigned_panels || [],
        nvhcp_program: Boolean(sample.nvhcp_program),
        sample_quality: sample.sample_quality || null,
        transport_condition: sample.transport_condition || null,
        tests: sample.tests.map((test) => ({
          id: test.id,
          test: test.test,
          result1: test.result1 || "",
          result2: test.result2 || "",
          result_date: (String(test.result1 || "").trim() || String(test.result2 || "").trim())
            ? test.result_date || null
            : null,
          remarks: test.remarks || null,
          sources: test.sources || [],
        })),
      }));

      const firstSample = samples[0];
      const firstTests = firstSample.tests || [];

      const payload = {
        dataset: firstSample.dataset,
        date: form.date,
        name: form.name,
        age:
          form.age_years === "" &&
          form.age_months === "" &&
          form.age_days === ""
            ? null
            : Number(form.age_years || 0),
        age_years:
          form.age_years === "" ? null : Number(form.age_years),
        age_months:
          form.age_months === "" ? null : Number(form.age_months),
        age_days:
          form.age_days === "" ? null : Number(form.age_days),
        sex: form.sex || null,
        district: form.district,
        requesting_institution:
          form.requesting_institution || null,
        epid_number: form.epid_number || null,
        samples,
        ...(id ? { expected_updated_at: form.expected_updated_at || undefined } : {}),
        ...(!id && adminBackdateOverride && masterUnlocked && form.date < localDateValue() ? {
          admin_backdate_override: true,
          admin_backdate_reason: adminBackdateReason.trim(),
        } : {}),
        remarks: form.remarks || null,

        sample_type: firstSample.sample_type,
        tests: firstTests,
        test: firstTests[0]?.test || "",
        result_date: firstTests[0]?.result_date || null,
        results: firstTests.map((test) => ({
          name: test.result1 || "",
          value: test.result2 || "",
        })),
      };

      // Ordinary record editing must not change previously recorded test results.
      // Submit their original values first; then use the separately authorized
      // administrator endpoint for result/date corrections.
      if (id && masterUnlocked) {
        const original = JSON.parse(cleanSnapshot.current || "{}");
        const originalSamples = original.samples || [];
        const originalsBySample = new Map(originalSamples.map((sample) => [String(sample.id), sample]));
        payload.samples = payload.samples.map((sample) => {
          const previousSample = originalsBySample.get(String(sample.id));
          if (!previousSample) return sample;
          const originalsByTest = new Map((previousSample.tests || []).map((test) => [String(test.id), test]));
          return {
            ...sample,
            tests: sample.tests.map((test) => {
              const previousTest = originalsByTest.get(String(test.id));
              return previousTest ? {
                ...test,
                result1: previousTest.result1 || "",
                result2: previousTest.result2 || "",
                result_date: previousTest.result_date || null,
              } : test;
            }),
          };
        });
        const firstOriginalTest = payload.samples[0]?.tests?.[0];
        payload.tests = payload.samples[0]?.tests || [];
        payload.result_date = firstOriginalTest?.result_date || null;
        payload.results = payload.tests.map((test) => ({
          name: test.result1 || "",
          value: test.result2 || "",
        }));
      }

      // An administrator correcting only test results, dates or remarks must
      // not submit an ordinary record update first. That endpoint intentionally
      // rejects edits to existing results.
      const adminCorrectionOnly = Boolean(id && masterUnlocked && (() => {
        const original = JSON.parse(cleanSnapshot.current || "{}");
        const stripCorrections = (value) => ({
          ...value,
          samples: (value.samples || []).map((sample) => ({
            ...sample,
            tests: (sample.tests || []).map((test) => ({
              ...test,
              result1: "",
              result2: "",
              result_date: null,
              remarks: "",
            })),
          })),
        });
        return JSON.stringify(stripCorrections(form)) ===
          JSON.stringify(stripCorrections(original));
      })());

      const response = adminCorrectionOnly
        ? { data: {} }
        : id
          ? await api.put(`/records/${id}`, payload)
          : await api.post("/records", payload);

      if (id && masterUnlocked) {
        await api.put(`/records/${id}/admin-results`, {
          corrections: form.samples.flatMap((sample) =>
            (sample.tests || []).map((test) => ({
              sample_id: sample.id,
              test_id: test.id || null,
              test: test.test,
              result1: test.result1 || "",
              result2: test.result2 || "",
              result_date: test.result_date || null,
              remarks: test.remarks || "",
            }))
          ),
        });
      }

      toast.success(id ? "Record updated" : "Record saved");
      scheduleDriveSync();

      if (switchDataset) {
        switchToBlank(switchDataset);
        return true;
      }

      if (id) {
        nav("/records");
        return true;
      }

      const savedRecord = response.data || {};
      const blank = emptyForm(defaultDataset);
      cleanSnapshot.current = JSON.stringify(blank);
      setForm(blank);
      setAdminBackdateOverride(false);
      setAdminBackdateReason("");
      api
        .get("/lab-number/preview", {
          params: { dataset: defaultDataset },
        })
        .then((previewResponse) =>
          setNextLabNumber(previewResponse.data)
        )
        .catch(() => {});
      window.setTimeout(() => nameRef.current?.focus(), 0);

      const numbers = (savedRecord.samples || [])
        .map((sample) => sample.lab_number)
        .filter(Boolean);

      if (numbers.length) {
        toast.success(`Lab Number${numbers.length > 1 ? "s" : ""}: ${numbers.join(", ")}`, {
          duration: 6000,
        });
      }
      return true;
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Save failed");
      return false;
    } finally {
      setSaving(false);
    }
  };

  const prefixForDraft = epidPrefix(
    sampleDraft.dataset,
    form.district
  );
  const suffixForDraft = epidSuffix(
    sampleDraft.epid_number,
    sampleDraft.dataset,
    form.district
  );

  return (
    <div className="max-w-7xl">
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
            {id ? "Edit" : "New"}
          </div>
          <h1 className="mt-1 font-heading text-3xl font-semibold text-slate-900">
            {id ? "Update Record" : "New Lab Record"}
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!id && (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setPatientSearch("");
                setPatientMatches([]);
                setPatientDialogOpen(true);
              }}
            >
              <UsersThree size={17} className="mr-2" />
              Add Sample to Existing Patient
            </Button>
          )}

          <Button
            type="submit"
            form="lab-record-form"
            disabled={saving}
            className="bg-blue-600 text-white hover:bg-blue-700"
          >
            <FloppyDisk size={16} className="mr-2" />
            {saving
              ? "Saving…"
              : id
                ? "Update Record"
                : "Save Record"}
          </Button>
        </div>
      </div>

      <Card className="rounded-2xl border border-slate-200 bg-white/95 p-6 shadow-sm">
        <form
          id="lab-record-form"
          onSubmit={save}
          className="grid grid-cols-1 gap-5 md:grid-cols-2"
        >
          <div className="md:col-span-2">
            <Label className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
              Default Dataset for New Samples
            </Label>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {DATASETS.map((dataset) => (
                <label
                  key={dataset.key}
                  className={`flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-2 text-xs font-medium transition ${
                    defaultDataset === dataset.key
                      ? "border-blue-300 bg-blue-50 text-blue-700"
                      : "border-slate-200 bg-white text-slate-700"
                  }`}
                >
                  <input
                    type="radio"
                    name="default-dataset"
                    checked={defaultDataset === dataset.key}
                    onChange={() =>
                      updateDefaultDataset(dataset.key)
                    }
                  />
                  {dataset.label}
                </label>
              ))}
            </div>
            {!id && nextLabNumber && (
              <div className="mt-2 inline-flex flex-wrap items-center gap-x-2 rounded-lg border border-blue-100 bg-blue-50 px-3 py-2 text-sm">
                <span className="font-medium text-slate-600">
                  Next auto-assigned lab number:
                </span>
                <span className="font-semibold text-blue-700">
                  {nextLabNumber.display}
                </span>
                {nextLabNumber.note && (
                  <span className="text-xs text-slate-500">
                    {nextLabNumber.note}
                  </span>
                )}
              </div>
            )}
          </div>

          <Field label="Patient Name *">
            <Input
              ref={nameRef}
              autoFocus={!id}
              data-testid={RECORDS.name}
              value={form.name}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  name: event.target.value,
                }))
              }
            />
          </Field>

          <Field label="Date *">
            <Input
              data-testid={RECORDS.date}
              type="date"
              value={form.date}
              onChange={(event) => {
                setAdminBackdateOverride(false);
                setAdminBackdateReason("");
                setForm((current) => ({
                  ...current,
                  date: event.target.value,
                }));
              }}
            />
          </Field>

          {!id && masterUnlocked && form.date && form.date < localDateValue() && (
            <div className="md:col-span-2 rounded-xl border border-amber-200 bg-amber-50 p-4">
              <label className="flex items-start gap-2 text-sm font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={adminBackdateOverride}
                  onChange={(event) => setAdminBackdateOverride(event.target.checked)}
                  className="mt-1"
                />
                Administrator — Override chronological lab-number/date restriction
              </label>
              <p className="mt-2 text-xs text-slate-700">
                The next unused laboratory number will still be allocated automatically.
                The earlier registration date, actual entry timestamp, reason, and authorized
                user will be recorded for audit. Existing numbers are never reused.
              </p>
              {adminBackdateOverride && (
                <div className="mt-3">
                  <Label htmlFor="admin-backdate-reason">Reason for backdated registration (required)</Label>
                  <Textarea
                    id="admin-backdate-reason"
                    rows={2}
                    maxLength={1000}
                    value={adminBackdateReason}
                    onChange={(event) => setAdminBackdateReason(event.target.value)}
                    placeholder="Explain why this specimen requires a historical registration date"
                  />
                </div>
              )}
            </div>
          )}

          <Field label="Age">
            <div className="grid grid-cols-3 gap-2">
              <div>
                <Input
                  data-testid={RECORDS.age}
                  type="number"
                  min="0"
                  value={form.age_years}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      age_years: event.target.value,
                    }))
                  }
                  placeholder="Years"
                />
                <div className="mt-1 text-[10px] text-slate-500">Years</div>
              </div>
              <div>
                <Input
                  type="number"
                  min="0"
                  max="11"
                  value={form.age_months}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      age_months: event.target.value,
                    }))
                  }
                  placeholder="Months"
                />
                <div className="mt-1 text-[10px] text-slate-500">Months</div>
              </div>
              <div>
                <Input
                  type="number"
                  min="0"
                  max="30"
                  value={form.age_days}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      age_days: event.target.value,
                    }))
                  }
                  placeholder="Days"
                />
                <div className="mt-1 text-[10px] text-slate-500">Days</div>
              </div>
            </div>
          </Field>

          <Field label="Sex">
            <select
              value={form.sex}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  sex: event.target.value,
                }))
              }
              className="w-full rounded border bg-white p-2"
            >
              <option value="">Select sex</option>
              <option value="Female">Female</option>
              <option value="Male">Male</option>
              <option value="Other">Other</option>
              <option value="Not specified">Not specified</option>
            </select>
          </Field>

          <Field label="District *">
            <select
              value={form.district}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  district: event.target.value,
                }))
              }
              className="w-full rounded border bg-white p-2"
            >
              <option value="">Select district</option>
              {!opts.district.includes("Trivandrum") && (
                <option value="Trivandrum">Trivandrum</option>
              )}
              {opts.district.map((district) => (
                <option key={district} value={district}>
                  {district}
                </option>
              ))}
            </select>
          </Field>

          {PATIENT_EPID_DATASETS.has(
            patientEpidDataset(form, defaultDataset)
          ) && (
            <Field label="EPID Number">
              <div className="flex">
                <div className="flex items-center whitespace-nowrap rounded-l border border-r-0 bg-slate-50 px-3 text-sm font-medium text-slate-700">
                  {epidPrefix(
                    patientEpidDataset(form, defaultDataset),
                    form.district
                  ) || "Select a valid district"}
                </div>
                <Input
                  value={epidSuffix(
                    form.epid_number,
                    patientEpidDataset(form, defaultDataset),
                    form.district
                  )}
                  onChange={(event) => {
                    const ds = patientEpidDataset(
                      form,
                      defaultDataset
                    );
                    const prefix = epidPrefix(ds, form.district);
                    setForm((current) => ({
                      ...current,
                      epid_number: prefix
                        ? `${prefix} ${event.target.value}`.trim()
                        : event.target.value,
                    }));
                  }}
                  placeholder="Enter serial number"
                  className="rounded-l-none"
                />
              </div>
            </Field>
          )}

          <Field label="Requesting Institution">
            <Input
              list="institution-suggestions"
              value={form.requesting_institution}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  requesting_institution: event.target.value,
                }))
              }
              placeholder="Type or select a previous institution"
            />
            <datalist id="institution-suggestions">
              {institutions.map((item) => {
                const value =
                  typeof item === "string"
                    ? item
                    : item.value || item.name;
                return value ? (
                  <option key={value} value={value} />
                ) : null;
              })}
            </datalist>
          </Field>

          <div className="space-y-3 md:col-span-2">
            <div className="flex items-center justify-between">
              <div>
                <Label className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
                  Samples *
                </Label>
                <p className="mt-1 text-xs text-slate-500">
                  Add samples in the popup. Different samples may use different datasets.
                </p>
              </div>

              <Button
                type="button"
                variant="outline"
                onClick={openNewSample}
              >
                <Plus size={16} className="mr-2" />
                Add Sample
              </Button>
            </div>

            <div className="overflow-hidden rounded-xl border border-slate-200">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50">
                    <tr className="text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      <th className="px-3 py-2">Lab No.</th>
                      <th className="px-3 py-2">Dataset</th>
                      <th className="px-3 py-2">Sample</th>
                      <th className="px-3 py-2">Tests</th>
                      <th className="px-3 py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {form.samples.length === 0 && (
                      <tr>
                        <td
                          colSpan={5}
                          className="px-3 py-8 text-center text-slate-500"
                        >
                          No samples added.
                        </td>
                      </tr>
                    )}

                    {form.samples.map((sample, index) => (
                      <tr
                        key={sample.id}
                        className="border-t border-slate-100"
                      >
                        <td className="px-3 py-2 font-mono text-xs">
                          {sample.lab_number || "Auto"}
                        </td>
                        <td className="px-3 py-2">
                          {datasetInfo(sample.dataset).label}
                        </td>
                        <td className="px-3 py-2">
                          {sample.sample_type}
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-medium">
                            {sample.tests.length} test
                            {sample.tests.length === 1 ? "" : "s"}
                          </div>
                          {(sample.assigned_panels || []).length > 0 && (
                            <div className="mt-0.5 text-xs font-medium text-indigo-700">
                              {(sample.assigned_panels || [])
                                .map((panel) => panel.panel_name)
                                .join(", ")}
                            </div>
                          )}
                          <div className="max-w-md text-xs text-slate-500">
                            {sample.tests.map((test) => (
                              <div key={test.id} className="flex items-center gap-2 py-0.5">
                                <span>{test.test}</span>
                                {id && masterUnlocked && sample.lab_number && (
                                  <Button type="button" variant="ghost" size="sm"
                                    className="h-6 px-1 text-xs text-red-700"
                                    disabled={isDirty || removingTest}
                                    onClick={() => requestAdminTestRemoval(sample, test)}>
                                    Remove test
                                  </Button>
                                )}
                              </div>
                            ))}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => openEditSample(index)}
                          >
                            <PencilSimple size={16} />
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => removeSample(index)}
                            className="text-slate-500 hover:text-red-600"
                          >
                            <Trash size={16} />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {id && reportRevisionRequired && (
              <div className="mt-4 rounded border border-amber-400 bg-amber-50 p-3 text-sm text-amber-900">
                <strong>Individual report revision required.</strong>
                A previously issued or snapshotted report was affected by an
                administrator test correction. Review any distributed copy and
                issue the corrected report with the amendment notice.
              </div>
            )}
            {id && masterUnlocked && testRemovalHistory.length > 0 && (
              <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-sm font-semibold text-slate-800">Administrator test removal history</div>
                <div className="mt-2 space-y-2">
                  {testRemovalHistory.map((entry, index) => (
                    <div key={entry.id || index} className="rounded border bg-white p-2 text-xs">
                      <div className="font-semibold">{entry.test_name} — {entry.lab_number}</div>
                      <div>Removed: {entry.removed_at ? new Date(entry.removed_at).toLocaleString() : "Unknown time"}</div>
                      <div>By: {entry.removed_by_email || entry.removed_by_user_id || "Unknown"}</div>
                      <div className="whitespace-pre-wrap">Reason: {entry.reason || "Not recorded"}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {id && masterUnlocked && sampleRemovalHistory.length > 0 && (
              <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-sm font-semibold text-slate-800">Administrator sample removal history</div>
                <div className="mt-2 space-y-2">
                  {sampleRemovalHistory.map((entry, index) => (
                    <div key={entry.id || index} className="rounded border bg-white p-2 text-xs">
                      <div className="font-semibold">
                        {entry.lab_number || "Unknown lab number"} — {entry.sample_type || "Sample"}
                      </div>
                      <div>Removed: {entry.removed_at ? new Date(entry.removed_at).toLocaleString() : "Unknown time"}</div>
                      <div>By: {entry.removed_by_email || entry.removed_by_user_id || "Unknown"}</div>
                      <div className="whitespace-pre-wrap">Reason: {entry.reason || "Not recorded"}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {id && masterUnlocked && existingBackdateAudit && (
            <div className="md:col-span-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
              <div className="text-sm font-semibold text-slate-800">Administrator backdated registration audit</div>
              <div className="mt-1 text-xs text-slate-700">
                Registration date: {existingBackdateAudit.record_date || "—"};
                actual entry: {existingBackdateAudit.actual_entry_at
                  ? new Date(existingBackdateAudit.actual_entry_at).toLocaleString()
                  : "—"}; authorized by {existingBackdateAudit.authorized_by_email ||
                    existingBackdateAudit.authorized_by_user_id || "—"}.
              </div>
              <div className="mt-1 whitespace-pre-wrap text-xs text-slate-700">
                Reason: {existingBackdateAudit.reason || "—"}
              </div>
            </div>
          )}

          <div className="md:col-span-2">
            <Field label="Overall Remarks">
              <Textarea
                data-testid={RECORDS.remarks}
                rows={3}
                value={form.remarks}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    remarks: event.target.value,
                  }))
                }
              />
            </Field>
          </div>

          {id && masterUnlocked && (
            <div className="md:col-span-2 rounded-xl border border-amber-200 bg-amber-50/60 p-4">
              <div className="font-semibold text-slate-900">
                Administrator Result Correction
              </div>
              <div className="mt-1 text-xs text-slate-600">
                Master Data is unlocked. Result, result date, and test remarks correction is enabled.
              </div>

              <div className="mt-3 overflow-x-auto rounded-lg border bg-white">
                <table className="w-full min-w-[850px] text-sm">
                  <thead className="bg-slate-50 text-left text-[11px] uppercase text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Lab No.</th>
                      <th className="px-3 py-2">Sample</th>
                      <th className="px-3 py-2">Test</th>
                      <th className="px-3 py-2">Result</th>
                      <th className="px-3 py-2">Additional Result</th>
                      <th className="px-3 py-2">Result Date</th>
                      <th className="px-3 py-2">Test Remarks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {form.samples.flatMap((sample, sampleIndex) =>
                      (sample.tests || []).map((test, testIndex) => (
                        <tr key={`${sample.id}-${test.id || testIndex}`} className="border-t">
                          <td className="px-3 py-2">{sample.lab_number || "—"}</td>
                          <td className="px-3 py-2">{sample.sample_type}</td>
                          <td className="px-3 py-2 font-medium">{test.test}</td>
                          <td className="px-3 py-2">
                            <Input
                              value={test.result1 || ""}
                              onChange={(event) =>
                                setForm((current) => {
                                  const samples = [...current.samples];
                                  const tests = [...(samples[sampleIndex].tests || [])];
                                  tests[testIndex] = { ...tests[testIndex], result1: event.target.value };
                                  samples[sampleIndex] = { ...samples[sampleIndex], tests };
                                  return { ...current, samples };
                                })
                              }
                            />
                          </td>
                          <td className="px-3 py-2">
                            <Input
                              value={test.result2 || ""}
                              onChange={(event) =>
                                setForm((current) => {
                                  const samples = [...current.samples];
                                  const tests = [...(samples[sampleIndex].tests || [])];
                                  tests[testIndex] = { ...tests[testIndex], result2: event.target.value };
                                  samples[sampleIndex] = { ...samples[sampleIndex], tests };
                                  return { ...current, samples };
                                })
                              }
                            />
                          </td>
                          <td className="px-3 py-2">
                            <Input
                              type="date"
                              value={test.result_date || ""}
                              onChange={(event) =>
                                setForm((current) => {
                                  const samples = [...current.samples];
                                  const tests = [...(samples[sampleIndex].tests || [])];
                                  tests[testIndex] = { ...tests[testIndex], result_date: event.target.value };
                                  samples[sampleIndex] = { ...samples[sampleIndex], tests };
                                  return { ...current, samples };
                                })
                              }
                            />
                          </td>
                          <td className="px-3 py-2">
                            {isNotTested(test.result1) || isNotTested(test.result2) ? (
                              <NotTestedReasonEditor
                                value={test.remarks || ""}
                                onChange={(value) =>
                                  setForm((current) => {
                                    const samples = [...current.samples];
                                    const tests = [...(samples[sampleIndex].tests || [])];
                                    tests[testIndex] = { ...tests[testIndex], remarks: value };
                                    samples[sampleIndex] = { ...samples[sampleIndex], tests };
                                    return { ...current, samples };
                                  })
                                }
                              />
                            ) : (
                              <Input
                                value={test.remarks || ""}
                                onChange={(event) =>
                                  setForm((current) => {
                                    const samples = [...current.samples];
                                    const tests = [...(samples[sampleIndex].tests || [])];
                                    tests[testIndex] = { ...tests[testIndex], remarks: event.target.value };
                                    samples[sampleIndex] = { ...samples[sampleIndex], tests };
                                    return { ...current, samples };
                                  })
                                }
                              />
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-slate-100 pt-3 md:col-span-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => nav("/records")}
            >
              <X size={14} className="mr-1.5" />
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={saving}
              className="bg-blue-600 text-white hover:bg-blue-700"
            >
              <FloppyDisk size={16} className="mr-2" />
              {saving
                ? "Saving…"
                : id
                  ? "Update Record"
                  : "Save Record"}
            </Button>
          </div>
        </form>
      </Card>

      <Dialog
        open={Boolean(sampleRemovalTarget)}
        onOpenChange={(open) => { if (!open && !removingSample) setSampleRemovalTarget(null); }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Administrator — Remove registered sample</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-slate-700">
            Remove only the <strong>{sampleRemovalTarget?.sampleType}</strong> sample
            with lab number <strong>{sampleRemovalTarget?.labNumber}</strong>?
            All other registered samples and their results will be retained.
          </p>
          <p className="text-xs text-amber-700">
            This action requires an active Master Data unlock, cannot remove samples
            with recorded results or remarks, and is recorded in the audit history.
            The laboratory number will not be reused.
          </p>
          <div className="space-y-1">
            <Label htmlFor="admin-sample-removal-reason">Reason for removal (required, minimum 10 characters)</Label>
            <Textarea
              id="admin-sample-removal-reason"
              value={sampleRemovalReason}
              onChange={(event) => setSampleRemovalReason(event.target.value)}
              maxLength={1000}
              rows={3}
              placeholder="Explain why this registered sample was added incorrectly"
              disabled={removingSample}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="admin-sample-removal-confirm">Type the laboratory number to confirm</Label>
            <Input
              id="admin-sample-removal-confirm"
              value={sampleRemovalConfirmation}
              onChange={(event) => setSampleRemovalConfirmation(event.target.value)}
              placeholder={sampleRemovalTarget?.labNumber || ""}
              autoComplete="off"
              disabled={removingSample}
            />
          </div>
          <DialogFooter className="flex gap-2">
            <Button type="button" variant="outline" disabled={removingSample} onClick={() => setSampleRemovalTarget(null)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={removingSample || sampleRemovalReason.trim().length < 10 ||
                sampleRemovalConfirmation.trim() !== sampleRemovalTarget?.labNumber}
              onClick={confirmAdminSampleRemoval}
            >
              {removingSample ? "Removing…" : "Remove registered sample"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(testRemovalTarget)}
        onOpenChange={(open) => { if (!open && !removingTest) setTestRemovalTarget(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Administrator — Remove assigned test</DialogTitle>
          </DialogHeader>
          <p className="text-sm">
            Remove <strong>{testRemovalEligibility?.test_name || testRemovalTarget?.name}</strong> from
            sample <strong>{testRemovalTarget?.labNumber}</strong>?
            All other tests and the laboratory number will be retained.
          </p>
          <p className="text-xs text-amber-700">
            Only pending tests without a result date or remarks and without
            panel/report dependencies may be removed. A removal snapshot and
            reason will be retained in the record audit history.
          </p>
          {testRemovalChecking && <p className="text-sm">Checking saved test details…</p>}
          {testRemovalEligibility && (
            <div className={testRemovalEligibility.eligible
              ? "rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800"
              : "rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800"}>
              {testRemovalEligibility.eligible
                ? "Removal eligible. The saved test has no result date, remarks, or blocking dependencies."
                : (
                  <>
                    <strong>Removal blocked:</strong>
                    <ul className="ml-5 list-disc">
                      {(testRemovalEligibility.reasons || []).map((reason, index) => (
                        <li key={index}>{reason}</li>
                      ))}
                    </ul>
                  </>
                )}
              <p className="mt-2 text-xs">Stored status: {testRemovalEligibility.stored_result_status || "Not verified"}.
                This check reads the saved database record; it does not remove the test.</p>
            </div>
          )}
          {testRemovalEligibility?.requires_report_revision_ack && (
            <label className="flex items-start gap-2 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              <input type="checkbox" className="mt-1"
                checked={testRemovalReportAcknowledged}
                onChange={(event) => setTestRemovalReportAcknowledged(event.target.checked)}
                disabled={removingTest} />
              <span>
                <strong>Confirm report revision obligation.</strong>
                A report reference snapshot was previously saved for this patient.
                I understand that a previously distributed report may include the
                incorrectly assigned test. I will review, withdraw/supersede as
                applicable, and reissue the corrected report. The previous report
                reference snapshot and test record will remain in the audit history.
              </span>
            </label>
          )}
          <div>
            <Label>Reason for removal (at least 10 characters)</Label>
            <Textarea value={testRemovalReason} rows={3} maxLength={1000}
              onChange={(event) => setTestRemovalReason(event.target.value)}
              placeholder="Explain why the test was assigned incorrectly"
              disabled={removingTest}/>
            {testRemovalReason.length > 0 && testRemovalReason.trim().length < 10 && (
              <p className="mt-1 text-xs text-red-700">
                Enter at least 10 characters ({testRemovalReason.trim().length}/10).
              </p>
            )}
          </div>
          <div>
            <Label>Type the exact laboratory number</Label>
            <Input value={testRemovalLabConfirmation}
              onChange={(event) => setTestRemovalLabConfirmation(event.target.value)}
              placeholder={testRemovalTarget?.labNumber || ""}
              autoComplete="off"
              disabled={removingTest}/>
            {testRemovalLabConfirmation.trim() && (
              <p className={testRemovalLabConfirmation.trim() === String(testRemovalTarget?.labNumber || "").trim()
                ? "mt-1 text-xs text-green-700" : "mt-1 text-xs text-red-700"}>
                {testRemovalLabConfirmation.trim() === String(testRemovalTarget?.labNumber || "").trim()
                  ? "Laboratory number matches."
                  : "Laboratory number does not match the saved record. Check spacing and characters."}
              </p>
            )}
          </div>
          <div>
            <Label>Type the exact test name</Label>
            <Input value={testRemovalNameConfirmation}
              onChange={(event) => setTestRemovalNameConfirmation(event.target.value)}
              placeholder={testRemovalEligibility?.test_name || testRemovalTarget?.name || ""}
              autoComplete="off"
              disabled={removingTest}/>
            {testRemovalNameConfirmation.trim() && (
              <p className={normalizeTestConfirmationName(testRemovalNameConfirmation) ===
                normalizeTestConfirmationName(testRemovalEligibility?.test_name || testRemovalTarget?.name)
                ? "mt-1 text-xs text-green-700" : "mt-1 text-xs text-red-700"}>
                {normalizeTestConfirmationName(testRemovalNameConfirmation) ===
                normalizeTestConfirmationName(testRemovalEligibility?.test_name || testRemovalTarget?.name)
                  ? "Test name matches."
                  : "Test name does not match the assigned test. Check spacing and characters."}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" type="button"
              onClick={() => setTestRemovalTarget(null)} disabled={removingTest}>Cancel</Button>
            <Button variant="destructive" type="button" onClick={confirmAdminTestRemoval}
              disabled={removingTest || testRemovalChecking || !testRemovalEligibility?.eligible}>
              {removingTest ? "Removing…" : "Remove assigned test"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={backdateConfirmation !== null}
        onOpenChange={(open) => {
          if (!open && !saving) setBackdateConfirmation(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Confirm backdated registration</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-slate-600">
            The registration date ({form.date}) is earlier than today ({localDateValue()}).
            {adminBackdateOverride && !id
              ? "Administrator override is selected. The next unused laboratory number will be assigned, the chronological date-sequence restriction will be bypassed, and the reason will be audited."
              : "Do you want to continue saving this record? Existing date and lab number sequencing validations will still apply."}
          </p>
          <DialogFooter className="flex gap-2">
            <Button type="button" variant="outline" disabled={saving} onClick={() => setBackdateConfirmation(null)}>
              Cancel
            </Button>
            <Button
              type="button"
              disabled={saving}
              onClick={() => {
                const targetDataset = backdateConfirmation?.switchDataset || null;
                setBackdateConfirmation(null);
                save(null, targetDataset, true);
              }}
            >
              Continue &amp; Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(pendingDataset)} onOpenChange={(open) => { if (!open && !saving) setPendingDataset(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Unsaved changes</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-slate-600">
            Switching datasets will close the current record and open a blank form. What would you like to do with your changes?
          </p>
          <DialogFooter className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" disabled={saving} onClick={() => setPendingDataset(null)}>Cancel</Button>
            <Button type="button" variant="outline" disabled={saving} onClick={() => switchToBlank(pendingDataset)}>Discard &amp; Switch</Button>
            <Button type="button" disabled={saving} onClick={() => save(null, pendingDataset)}>{saving ? "Saving…" : "Save & Switch"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={patientDialogOpen}
        onOpenChange={setPatientDialogOpen}
      >
        <DialogContent className="max-h-[85vh] max-w-4xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Add Sample to Existing Patient</DialogTitle>
          </DialogHeader>

          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <MagnifyingGlass
                size={17}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
              />
              <Input
                autoFocus
                value={patientSearch}
                onChange={(event) =>
                  setPatientSearch(event.target.value)
                }
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    searchExistingPatients();
                  }
                }}
                placeholder="Patient name, patient ID, lab number or EPID number"
                className="pl-9"
              />
            </div>

            <Button
              type="button"
              onClick={searchExistingPatients}
              disabled={patientSearching}
              className="bg-blue-600 text-white hover:bg-blue-700"
            >
              {patientSearching ? "Searching…" : "Search"}
            </Button>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-200">
            <table className="w-full text-sm">
              <thead className="bg-slate-50">
                <tr className="text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-3 py-2">Patient</th>
                  <th className="px-3 py-2">Patient ID</th>
                  <th className="px-3 py-2">District</th>
                  <th className="px-3 py-2">Existing Samples</th>
                  <th className="px-3 py-2 text-right">Action</th>
                </tr>
              </thead>

              <tbody>
                {!patientSearching && patientMatches.length === 0 && (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-3 py-8 text-center text-slate-500"
                    >
                      Search for an existing patient to add another sample.
                    </td>
                  </tr>
                )}

                {patientMatches.map((record) => (
                  <tr
                    key={record.id}
                    className="border-t border-slate-100"
                  >
                    <td className="px-3 py-2">
                      <div className="font-medium text-slate-900">
                        {record.name}
                      </div>
                      <div className="text-xs text-slate-500">
                        {displayAge(record)} · {record.sex || "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono text-xs">
                      {record.patient_id || "—"}
                    </td>
                    <td className="px-3 py-2">
                      {record.district || "—"}
                    </td>
                    <td className="px-3 py-2">
                      {(record.samples || []).length}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => selectExistingPatient(record)}
                      >
                        Select Patient
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="ghost"
              onClick={() => setPatientDialogOpen(false)}
            >
              Cancel
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={sampleDialogOpen}
        onOpenChange={setSampleDialogOpen}
      >
        <DialogContent className="max-h-[90vh] max-w-4xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {editingSampleIndex >= 0
                ? "Edit Sample"
                : "Add Sample"}
            </DialogTitle>
          </DialogHeader>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label="Dataset *">
              <select
                value={sampleDraft.dataset}
                onChange={(event) =>
                  updateDraft("dataset", event.target.value)
                }
                className="w-full rounded border bg-white p-2"
              >
                {DATASETS.map((dataset) => (
                  <option key={dataset.key} value={dataset.key}>
                    {dataset.label}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Lab Number">
              <Input
                readOnly
                value={
                  sampleDraft.lab_number ||
                  `${datasetInfo(sampleDraft.dataset).prefix} - auto generated on save`
                }
                className="bg-slate-50 text-slate-500"
              />
            </Field>

            <Field label="Sample Type *">
              <div className="flex flex-wrap gap-2">
                {sampleTypesForDataset(sampleDraft.dataset).length === 0 ? (
                  <div className="text-sm text-slate-500">
                    No samples are mapped to this dataset.
                  </div>
                ) : (
                  sampleTypesForDataset(sampleDraft.dataset).map((sample) => {
                    const selected =
                      sampleDraft.sample_type === sample;

                    return (
                      <Button
                        key={sample}
                        type="button"
                        variant={selected ? "default" : "outline"}
                        size="sm"
                        onClick={() =>
                          (() => {
                            if (sample === sampleDraft.sample_type) return;
                            if (editingSampleIndex >= 0 && sampleDraft.tests.some((t) => t.result1 || t.result2 || t.result_date)) {
                              toast.error("Sample type cannot be changed after results have been entered");
                              return;
                            }
                            if (sampleDraft.tests.length && !window.confirm("Changing sample type will clear all selected tests and panels. Continue?")) return;
                            updateDraft("sample_type", sample);
                          })()
                        }
                        className={`h-8 px-3 text-xs ${
                          selected
                            ? "bg-blue-600 text-white hover:bg-blue-700"
                            : "bg-white"
                        }`}
                      >
                        {sample}
                      </Button>
                    );
                  })
                )}
              </div>
            </Field>

            {sampleDraft.sample_type && mappingForDraft && (
              <div className="md:col-span-2 rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-700">
                {mappingForDraft.auto_assign || mappingForDraft.auto_assign_panels
                  ? "Configured tests and panels have been assigned automatically. Please verify the selection."
                  : "Only tests and panels mapped to this sample type are available."}
              </div>
            )}

            <div className="md:col-span-2">
              <div className="mb-3 flex justify-end">
                <Button
                  type="button"
                  onClick={saveSampleDraft}
                  className="bg-blue-600 text-white hover:bg-blue-700"
                >
                  Save Sample
                </Button>
              </div>
              <Label className="text-xs font-semibold uppercase tracking-[0.05em] text-slate-500">
                Valid Mapped Tests *
              </Label>

              <div className="mt-2 space-y-3 rounded-xl border border-slate-200 p-3">
                <div className="relative">
                  <MagnifyingGlass
                    size={17}
                    className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                  />
                  <Input
                    value={sampleDraft.testSearch}
                    onChange={(event) =>
                      updateDraft(
                        "testSearch",
                        event.target.value
                      )
                    }
                    placeholder="Search and select a test or panel"
                    className="pl-9"
                  />
                </div>

                <div className="grid max-h-56 grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
                  {selectableItems.map((item) => {
                    const alreadyAdded =
                      item.kind === "test" &&
                      sampleDraft.tests.some(
                        (test) => test.test === item.name
                      );

                    return (
                      <button
                        type="button"
                        key={item.key}
                        disabled={alreadyAdded}
                        onClick={() => addSelection(item.key)}
                        className={`rounded-lg border px-3 py-2 text-left text-sm ${
                          alreadyAdded
                            ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                            : item.kind === "panel"
                              ? "border-indigo-200 bg-indigo-50 text-indigo-900 hover:bg-indigo-100"
                              : "border-slate-200 bg-white hover:border-teal-300 hover:bg-teal-50"
                        }`}
                      >
                        <div className="flex items-center gap-2">
                          {alreadyAdded && (
                            <CheckCircle
                              size={16}
                              weight="fill"
                            />
                          )}
                          <span className="font-medium">
                            {item.name}
                          </span>
                        </div>
                        {item.kind === "panel" && (
                          <div className="mt-1 text-[11px] text-indigo-600">
                            {item.tests.length} tests
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>

                <div className="overflow-hidden rounded-lg border border-slate-200">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50">
                      <tr className="text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        <th className="px-3 py-2">Selected Test / Source</th>
                        <th className="px-3 py-2 text-right">
                          Remove
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {sampleDraft.tests.length === 0 && (
                        <tr>
                          <td
                            colSpan={2}
                            className="px-3 py-6 text-center text-slate-500"
                          >
                            No tests selected.
                          </td>
                        </tr>
                      )}

                      {sampleDraft.tests.map((test, index) => (
                        <tr
                          key={test.id}
                          className="border-t border-slate-100"
                        >
                          <td className="px-3 py-2 font-medium">
                            {test.test}
                            <div className="text-[11px] font-normal text-slate-500">
                              {(test.sources || [])
                                .map((source) =>
                                  source.type === "panel"
                                    ? `Panel: ${source.name}`
                                    : source.type === "mapping"
                                      ? "Auto-assigned mapping"
                                      : "Manually selected"
                                )
                                .join(" · ")}
                            </div>
                          </td>
                          <td className="px-3 py-2 text-right">
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              onClick={() =>
                                removeDraftTest(index)
                              }
                            >
                              <Trash size={16} />
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <Field
              label={`Sample Quality${
                conditionRequiredDatasets.has(sampleDraft.dataset) ? " *" : ""
              }`}
            >
              <input
                list="sample-quality-options"
                value={sampleDraft.sample_quality || ""}
                onInput={(event) =>
                  updateDraft("sample_quality", event.currentTarget.value)
                }
                onChange={(event) =>
                  updateDraft("sample_quality", event.currentTarget.value)
                }
                onBlur={(event) =>
                  updateDraft("sample_quality", event.currentTarget.value)
                }
                placeholder="Select or enter sample quality"
                className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
              />
              <datalist id="sample-quality-options">
                <option value="Good" />
                <option value="Poor" />
                <option value="Lysed" />
                <option value="Insufficient quantity" />
                <option value="Leaked" />
              </datalist>
            </Field>

            <Field
              label={`Transport Condition${
                conditionRequiredDatasets.has(sampleDraft.dataset) ? " *" : ""
              }`}
            >
              <input
                list="transport-condition-options"
                value={sampleDraft.transport_condition || ""}
                onInput={(event) =>
                  updateDraft("transport_condition", event.currentTarget.value)
                }
                onChange={(event) =>
                  updateDraft("transport_condition", event.currentTarget.value)
                }
                onBlur={(event) =>
                  updateDraft("transport_condition", event.currentTarget.value)
                }
                placeholder="Select or enter transport condition"
                className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
              />
              <datalist id="transport-condition-options">
                <option value="Proper cold chain" />
                <option value="Improper cold chain" />
              </datalist>
            </Field>

            {sampleSupportsNvhcp(sampleDraft) && (
              <div className="md:col-span-2 rounded-xl border border-blue-100 bg-blue-50/60 p-3">
                <Field label="NVHCP Programme">
                  <div className="flex gap-5 pt-1 text-sm">
                    <label className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="nvhcp-program"
                        checked={sampleDraft.nvhcp_program === true}
                        onChange={() => updateDraft("nvhcp_program", true)}
                      />
                      Yes
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="nvhcp-program"
                        checked={sampleDraft.nvhcp_program !== true}
                        onChange={() => updateDraft("nvhcp_program", false)}
                      />
                      No
                    </label>
                  </div>
                </Field>
                <p className="mt-1 text-xs text-slate-500">
                  Shown only for Hepatitis B Virus quantitation and Hepatitis C Virus quantitation samples.
                </p>
              </div>
            )}

            <div className="md:col-span-2">
              <Field label="Sample Remarks">
                <Textarea
                  rows={2}
                  value={sampleDraft.remarks || ""}
                  onChange={(event) =>
                    updateDraft("remarks", event.target.value)
                  }
                />
              </Field>
            </div>
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="ghost"
              onClick={() => setSampleDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={saveSampleDraft}
              className="bg-blue-600 text-white hover:bg-blue-700"
            >
              Save Sample
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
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
