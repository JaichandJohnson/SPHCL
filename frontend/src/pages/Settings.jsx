import React, { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import InstitutionMaster from "@/components/InstitutionMaster";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { FloppyDisk, Plus, Trash, LockKey, LockOpen, PencilSimple, X } from "@phosphor-icons/react";

const TABS = [
  { key: "dataset", label: "Dataset Master" },
  { key: "test", label: "Test Master" },
  { key: "test_reference", label: "Test Reference Ranges" },
  { key: "district", label: "District Master" },
  { key: "sample_type", label: "Sample Master" },
  { key: "panel", label: "Panel Master" },
  { key: "report_remark", label: "Report Remarks Master" },
  { key: "tat_threshold", label: "TAT Threshold Master" },
  { key: "institution", label: "Institution Master" },
];

const uniqueSorted = (values) =>
  [...new Set((values || []).map((v) => String(v || "").trim()).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b));

export default function Settings() {
  const [activeTab, setActiveTab] = useState("dataset");
  const [datasets, setDatasets] = useState([]);
  const [masters, setMasters] = useState({
    test: [],
    district: [],
    sample_type: [],
    report_remark: [],
  });
  const [selectedKey, setSelectedKey] = useState("");
  const [datasetForm, setDatasetForm] = useState({
    key: "",
    name: "",
    prefix: "",
    next_number: 1,
    active: true,
    tests: [],
    sample_types: [],
    sample_mappings: [],
  });
  const [newValue, setNewValue] = useState("");
  const [panels, setPanels] = useState([]);
  const [panelForm, setPanelForm] = useState({ id: "", name: "", dataset: "", tests: [], active: true });
  const [saving, setSaving] = useState(false);
  const [masterUnlocked, setMasterUnlocked] = useState(false);
  const [checkingAccess, setCheckingAccess] = useState(true);
  const [adminPassword, setAdminPassword] = useState("");
  const [unlocking, setUnlocking] = useState(false);
  const [editingTest, setEditingTest] = useState("");
  const [editingTestValue, setEditingTestValue] = useState("");
  const [tatThresholds, setTatThresholds] = useState([]);
  const [tatDataset, setTatDataset] = useState("");
  const [tatValues, setTatValues] = useState({});
  const [savingTat, setSavingTat] = useState(false);
  const [testReferences, setTestReferences] = useState([]);
  const [referenceDataset, setReferenceDataset] = useState("");
  const [referenceTest, setReferenceTest] = useState("");
  const [referenceForm, setReferenceForm] = useState({normal_range: "", reference_remarks: "", unit: "", display_on_report: true});
  const [savingReference, setSavingReference] = useState(false);


  useEffect(() => {
    const found = testReferences.find(item => item.dataset === referenceDataset && item.test === referenceTest);
    setReferenceForm({
      normal_range: found?.normal_range || "",
      reference_remarks: found?.reference_remarks || "",
      unit: found?.unit || "",
      display_on_report: found?.display_on_report !== false,
    });
  }, [referenceDataset, referenceTest, testReferences]);

  const saveTestReference = async () => {
    if (!referenceDataset || !referenceTest) return toast.error("Select a dataset and test");
    setSavingReference(true);
    try {
      const response = await api.post("/test-references", {dataset: referenceDataset, test: referenceTest, ...referenceForm});
      setTestReferences(current => [...current.filter(item => !(item.dataset === response.data.dataset && item.test === response.data.test)), response.data]);
      toast.success("Test reference information saved");
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to save test reference information");
    } finally { setSavingReference(false); }
  };

  const selectDataset = (dataset) => {
    setSelectedKey(dataset.key);
    setDatasetForm({
      key: dataset.key || "",
      name: dataset.name || "",
      prefix: dataset.prefix || "",
      next_number: dataset.next_number || 1,
      active: dataset.active !== false,
      tests: uniqueSorted(dataset.tests),
      sample_types: uniqueSorted(dataset.sample_types),
      sample_mappings:
        Array.isArray(dataset.sample_mappings) && dataset.sample_mappings.length
          ? dataset.sample_mappings.map((mapping) => ({
              sample_type: mapping.sample_type || "",
              tests: uniqueSorted(mapping.tests),
              auto_assign: !!mapping.auto_assign,
              panels: uniqueSorted(mapping.panels),
              auto_assign_panels: !!mapping.auto_assign_panels,
            }))
          : uniqueSorted(dataset.sample_types).map((sampleType) => ({
              sample_type: sampleType,
              tests: [],
              auto_assign: false,
            })),
    });
  };

  const load = async () => {
    try {
      const [
        datasetResponse,
        masterResponse,
        panelResponse,
        tatResponse,
        referencesResponse,
      ] = await Promise.all([
        api.get("/datasets"),
        api.get("/masters"),
        api.get("/panels"),
        api.get("/tat-thresholds"),
        api.get("/test-references"),
      ]);

      const loadedDatasets = datasetResponse.data || [];
      setDatasets(loadedDatasets);
      setPanels(panelResponse.data || []);
      setTatThresholds(tatResponse.data || []);
      setTestReferences(referencesResponse.data || []);
      setReferenceDataset(current => current || loadedDatasets[0]?.key || "");
      setTatDataset((current) =>
        current || loadedDatasets[0]?.key || ""
      );
      setMasters({
        test: uniqueSorted(masterResponse.data?.test),
        district: uniqueSorted(masterResponse.data?.district),
        sample_type: uniqueSorted(masterResponse.data?.sample_type),
        report_remark: uniqueSorted(
          masterResponse.data?.report_remark
        ),
      });

      if (loadedDatasets.length) {
        selectDataset(
          loadedDatasets.find((dataset) => dataset.key === selectedKey) ||
            loadedDatasets[0]
        );
      }
    } catch (error) {
      toast.error("Failed to load master data");
    }
  };

  useEffect(() => {
    const checkAccess = async () => {
      try {
        const response = await api.get("/master/status");
        if (response.data?.unlocked) {
          setMasterUnlocked(true);
          await load();
        } else {
          setMasterUnlocked(false);
        }
      } catch {
        setMasterUnlocked(false);
      } finally {
        setCheckingAccess(false);
      }
    };

    checkAccess();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const unlockMasterData = async (event) => {
    event.preventDefault();
    if (!adminPassword) return toast.error("Enter the admin password");

    setUnlocking(true);
    try {
      await api.post("/master/unlock", { password: adminPassword });
      setAdminPassword("");
      setMasterUnlocked(true);
      await load();
      toast.success("Master Data unlocked");
    } catch (error) {
      setMasterUnlocked(false);
      toast.error(error?.response?.data?.detail || "Unable to unlock Master Data");
    } finally {
      setUnlocking(false);
    }
  };

  const lockMasterData = async () => {
    try {
      await api.post("/master/lock");
    } finally {
      setMasterUnlocked(false);
      setDatasets([]);
      setPanels([]);
    }
  };

  const updateDataset = (field, value) =>
    setDatasetForm((current) => ({ ...current, [field]: value }));

  const toggleMapping = (field, value, checked) => {
    setDatasetForm((current) => ({
      ...current,
      [field]: checked
        ? uniqueSorted([...(current[field] || []), value])
        : (current[field] || []).filter((item) => item !== value),
    }));
  };

  const toggleDatasetSample = (sampleType, checked) => {
    setDatasetForm((current) => {
      const existing = current.sample_mappings || [];
      const sample_mappings = checked
        ? existing.some((mapping) => mapping.sample_type === sampleType)
          ? existing
          : [
              ...existing,
              {
                sample_type: sampleType,
                tests: [],
                auto_assign: false,
                panels: [],
                auto_assign_panels: false,
              },
            ]
        : existing.filter((mapping) => mapping.sample_type !== sampleType);

      return {
        ...current,
        sample_mappings,
        sample_types: sample_mappings.map((mapping) => mapping.sample_type),
      };
    });
  };

  const updateSampleMapping = (sampleType, updater) => {
    setDatasetForm((current) => {
      const sample_mappings = (current.sample_mappings || []).map((mapping) =>
        mapping.sample_type === sampleType ? updater(mapping) : mapping
      );
      return {
        ...current,
        sample_mappings,
        sample_types: sample_mappings.map((mapping) => mapping.sample_type),
        tests: uniqueSorted(
          sample_mappings.flatMap((mapping) => mapping.tests || [])
        ),
      };
    });
  };

  const toggleSampleTest = (sampleType, test, checked) => {
    updateSampleMapping(sampleType, (mapping) => ({
      ...mapping,
      tests: checked
        ? uniqueSorted([...(mapping.tests || []), test])
        : (mapping.tests || []).filter((item) => item !== test),
    }));
  };

  const toggleSampleAutoAssign = (sampleType, checked) => {
    updateSampleMapping(sampleType, (mapping) => ({
      ...mapping,
      auto_assign: !!checked,
    }));
  };

  const toggleSamplePanel = (sampleType, panelId, checked) => {
    updateSampleMapping(sampleType, (mapping) => ({
      ...mapping,
      panels: checked
        ? uniqueSorted([...(mapping.panels || []), panelId])
        : (mapping.panels || []).filter(
            (item) => item !== panelId
          ),
    }));
  };

  const toggleSampleAutoAssignPanels = (
    sampleType,
    checked
  ) => {
    updateSampleMapping(sampleType, (mapping) => ({
      ...mapping,
      auto_assign_panels: !!checked,
    }));
  };

  const saveDataset = async () => {
    if (!datasetForm.key || !datasetForm.name || !datasetForm.prefix) {
      toast.error("Dataset key, name and prefix are required");
      return;
    }

    setSaving(true);
    try {
      const sampleMappings = (datasetForm.sample_mappings || []).map(
        (mapping) => ({
          sample_type: mapping.sample_type,
          tests: uniqueSorted(mapping.tests),
          auto_assign: !!mapping.auto_assign,
          panels: uniqueSorted(mapping.panels),
          auto_assign_panels: !!mapping.auto_assign_panels,
        })
      );

      await api.post("/datasets", {
        ...datasetForm,
        next_number: Number(datasetForm.next_number) || 1,
        sample_mappings: sampleMappings,
        sample_types: sampleMappings.map((mapping) => mapping.sample_type),
        tests: uniqueSorted(
          sampleMappings.flatMap((mapping) => mapping.tests || [])
        ),
      });
      toast.success("Dataset Master updated");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const currentValues = useMemo(
    () =>
      activeTab === "dataset" ||
      activeTab === "panel" ||
      activeTab === "tat_threshold"
        ? []
        : masters[activeTab] || [],
    [activeTab, masters]
  );

  const addValue = async () => {
    const value = newValue.trim();
    if (!value) return toast.error("Enter a value");

    if (currentValues.some((item) => item.toLowerCase() === value.toLowerCase())) {
      return toast.error("This value already exists");
    }

    try {
      await api.post("/options", { type: activeTab, value });
      setNewValue("");
      toast.success("Master value added");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to add value");
    }
  };

  const deleteValue = async (value) => {
    const mapped =
      activeTab === "test"
        ? datasets.some(
            (dataset) =>
              (dataset.tests || []).includes(value) ||
              (dataset.sample_mappings || []).some((mapping) =>
                (mapping.tests || []).includes(value)
              )
          )
        : activeTab === "sample_type"
          ? datasets.some(
              (dataset) =>
                (dataset.sample_types || []).includes(value) ||
                (dataset.sample_mappings || []).some(
                  (mapping) => mapping.sample_type === value
                )
            )
          : false;

    if (mapped) {
      return toast.error(
        "Remove this value from all Dataset Master mappings before deleting it"
      );
    }

    try {
      await api.delete("/options", {
        params: { type: activeTab, value },
      });
      toast.success("Master value deleted");
      await load();
    } catch (error) {
      toast.error(error?.response?.data?.detail || "Unable to delete value");
    }
  };

  const selectPanel = (panel) => setPanelForm({ id: panel.id || "", name: panel.name || "", dataset: panel.dataset || "", tests: panel.tests || [], active: panel.active !== false });
  const newPanel = () => setPanelForm({ id: "", name: "", dataset: datasets[0]?.key || "", tests: [], active: true });
  const togglePanelTest = (test, checked) => setPanelForm((current) => ({ ...current, tests: checked ? uniqueSorted([...(current.tests || []), test]) : (current.tests || []).filter((item) => item !== test) }));
  const savePanel = async () => {
    const payload = {
      ...panelForm,
      id: panelForm.id || null,
      name: panelForm.name.trim(),
      dataset: panelForm.dataset || datasets[0]?.key || "",
      tests: panelForm.tests || [],
    };

    if (!payload.name || !payload.dataset || !payload.tests.length) {
      toast.error("Panel name, dataset and at least one test are required");
      return;
    }

    try {
      await api.post("/panels", payload);
      toast.success("Panel saved");
      setPanelForm({
        id: "",
        name: "",
        dataset: payload.dataset,
        tests: [],
        active: true,
      });
      await load();
    } catch (error) {
      console.error("Panel save failed", error?.response?.data || error);
      toast.error(
        error?.response?.data?.detail ||
        error?.message ||
        "Unable to save panel"
      );
    }
  };
  const deletePanel = async (id) => { try { await api.delete(`/panels/${id}`); toast.success("Panel deleted"); newPanel(); await load(); } catch (error) { toast.error(error?.response?.data?.detail || "Unable to delete panel"); } };

  const saveEditedTest = async () => {
    const value = editingTestValue.trim();
    if (!editingTest || !value) {
      toast.error("Enter the revised test name");
      return;
    }

    try {
      await api.put("/options/rename", {
        type: "test",
        old_value: editingTest,
        new_value: value,
      });
      setEditingTest("");
      setEditingTestValue("");
      toast.success("Test name updated");
      await load();
    } catch (error) {
      toast.error(
        error?.response?.data?.detail || "Unable to update test name"
      );
    }
  };


  const tatItemsForDataset = useMemo(() => {
    const dataset = datasets.find(
      (item) => item.key === tatDataset
    );

    const tests = uniqueSorted(dataset?.tests || []).map(
      (name) => ({
        key: `test::${name}`,
        name,
        item_type: "test",
      })
    );

    const panelItems = panels
      .filter(
        (panel) =>
          panel.dataset === tatDataset &&
          panel.active !== false
      )
      .sort((a, b) =>
        String(a.name).localeCompare(String(b.name))
      )
      .map((panel) => ({
        key: `panel::${panel.name}`,
        name: panel.name,
        item_type: "panel",
      }));

    return [...tests, ...panelItems];
  }, [datasets, panels, tatDataset]);

  useEffect(() => {
    if (!tatDataset) return;

    const next = {};
    tatItemsForDataset.forEach((item) => {
      const existing = tatThresholds.find(
        (threshold) =>
          threshold.dataset === tatDataset &&
          (threshold.item_type || "test") === item.item_type &&
          threshold.test === item.name
      );

      next[item.key] =
        existing?.threshold_days === undefined
          ? ""
          : String(existing.threshold_days);
    });

    setTatValues(next);
  }, [tatDataset, tatItemsForDataset, tatThresholds]);

  const saveTatDataset = async () => {
    if (!tatDataset) {
      toast.error("Select a dataset");
      return;
    }

    setSavingTat(true);
    try {
      await api.post("/tat-thresholds/bulk", {
        dataset: tatDataset,
        items: tatItemsForDataset.map((item) => {
          const value = String(tatValues[item.key] ?? "").trim();
          return {
            test: item.name,
            item_type: item.item_type,
            threshold_days:
              value === "" ? null : Number(value),
          };
        }),
      });

      toast.success("TAT thresholds saved");
      await load();
    } catch (error) {
      toast.error(
        error?.response?.data?.detail ||
          "Unable to save TAT thresholds"
      );
    } finally {
      setSavingTat(false);
    }
  };


  if (checkingAccess) {
    return (
      <Card className="mx-auto max-w-md border border-slate-200 bg-white p-8 text-center shadow-none">
        <LockKey size={36} className="mx-auto text-slate-400" />
        <p className="mt-3 font-medium text-slate-700">Checking access…</p>
      </Card>
    );
  }

  if (!masterUnlocked) {
    return (
      <div className="mx-auto max-w-md">
        <Card className="border border-slate-200 bg-white p-6 shadow-none">
          <div className="text-center">
            <LockKey size={40} className="mx-auto text-teal-700" />
            <h1 className="mt-3 text-2xl font-semibold text-slate-900">
              Master Data Locked
            </h1>
            <p className="mt-2 text-sm text-slate-500">
              Enter the administrator password to continue.
            </p>
          </div>
          <form onSubmit={unlockMasterData} className="mt-5 space-y-4">
            <Field label="Admin Password">
              <Input
                type="password"
                autoFocus
                value={adminPassword}
                onChange={(event) => setAdminPassword(event.target.value)}
              />
            </Field>
            <Button type="submit" disabled={unlocking} className="w-full">
              <LockOpen size={16} className="mr-2" />
              {unlocking ? "Unlocking…" : "Unlock Master Data"}
            </Button>
          </form>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
            Settings
          </div>
          <h1 className="mt-1 font-heading text-3xl font-semibold text-slate-900">
            Master Data
          </h1>
        </div>
        <Button type="button" variant="outline" onClick={lockMasterData}>
          <LockKey size={16} className="mr-2" />
          Lock
        </Button>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {TABS.map((tab) => (
          <Button
            key={tab.key}
            type="button"
            variant={activeTab === tab.key ? "default" : "outline"}
            onClick={() => {
              setActiveTab(tab.key);
              setNewValue("");
            }}
            className={activeTab === tab.key ? "bg-blue-600 hover:bg-blue-700" : ""}
          >
            {tab.label}
          </Button>
        ))}
      </div>

      {activeTab === "institution" ? (
        <InstitutionMaster />
      ) : activeTab === "dataset" ? (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
          <Card className="p-3 border border-slate-200 shadow-none">
            <div className="space-y-1">
              {datasets.map((dataset) => (
                <button
                  key={dataset.key}
                  type="button"
                  onClick={() => selectDataset(dataset)}
                  className={`w-full text-left rounded px-3 py-2 text-sm border ${
                    selectedKey === dataset.key
                      ? "border-teal-300 bg-teal-50 text-teal-800"
                      : "border-transparent hover:bg-slate-50"
                  }`}
                >
                  <div className="font-medium">{dataset.name}</div>
                  <div className="text-xs text-slate-500">
                    {dataset.prefix} · Next {dataset.next_number || 1}
                  </div>
                </button>
              ))}
            </div>
          </Card>

          <Card className="lg:col-span-3 p-5 border border-slate-200 shadow-none">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Field label="Dataset key">
                <Input
                  value={datasetForm.key}
                  onChange={(e) => updateDataset("key", e.target.value)}
                />
              </Field>
              <Field label="Dataset name">
                <Input
                  value={datasetForm.name}
                  onChange={(e) => updateDataset("name", e.target.value)}
                />
              </Field>
              <Field label="Lab number prefix">
                <Input
                  value={datasetForm.prefix}
                  onChange={(e) => updateDataset("prefix", e.target.value)}
                />
              </Field>
              <Field label="Next number">
                <Input
                  type="number"
                  min="1"
                  value={datasetForm.next_number}
                  onChange={(e) => updateDataset("next_number", e.target.value)}
                />
              </Field>

              <div className="md:col-span-2">
                <label className="inline-flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={datasetForm.active}
                    onCheckedChange={(checked) =>
                      updateDataset("active", !!checked)
                    }
                  />
                  Active
                </label>
              </div>

              <div className="md:col-span-2">
                <MappingList
                  title="Valid Sample Types"
                  values={masters.sample_type}
                  selected={(datasetForm.sample_mappings || []).map(
                    (mapping) => mapping.sample_type
                  )}
                  onToggle={toggleDatasetSample}
                />
              </div>

              <div className="md:col-span-2">
                <SampleTestMappings
                  mappings={datasetForm.sample_mappings || []}
                  tests={masters.test}
                  panels={panels.filter(
                    (panel) =>
                      panel.dataset === datasetForm.key &&
                      panel.active !== false
                  )}
                  onToggleTest={toggleSampleTest}
                  onToggleAutoAssign={toggleSampleAutoAssign}
                  onTogglePanel={toggleSamplePanel}
                  onToggleAutoAssignPanels={
                    toggleSampleAutoAssignPanels
                  }
                />
              </div>
            </div>

            <div className="mt-5 flex justify-end">
              <Button
                onClick={saveDataset}
                disabled={saving}
                className="bg-teal-600 hover:bg-teal-700 text-white"
              >
                <FloppyDisk size={16} className="mr-2" />
                {saving ? "Saving…" : "Save Dataset"}
              </Button>
            </div>
          </Card>
        </div>
      ) : activeTab === "panel" ? (
        <PanelMaster panels={panels} datasets={datasets} tests={masters.test} form={panelForm} selectPanel={selectPanel} newPanel={newPanel} setForm={setPanelForm} toggleTest={togglePanelTest} save={savePanel} remove={deletePanel} />
      ) : activeTab === "tat_threshold" ? (
        <Card className="border border-slate-200 p-5 shadow-none">
          <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
            <div>
              <h2 className="font-heading text-xl font-semibold text-slate-900">
                TAT Threshold Master
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Enter the acceptable TAT for every test and panel in the
                selected dataset, then save the dataset once.
              </p>
            </div>

            <div className="w-full md:w-80">
              <Field label="Dataset">
                <select
                  value={tatDataset}
                  onChange={(event) =>
                    setTatDataset(event.target.value)
                  }
                  className="w-full rounded border bg-white p-2"
                >
                  <option value="">Select dataset</option>
                  {datasets.map((dataset) => (
                    <option key={dataset.key} value={dataset.key}>
                      {dataset.name}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </div>

          <div className="mt-5 overflow-hidden rounded-md border border-slate-200">
            <table className="w-full text-sm">
              <thead className="bg-slate-50">
                <tr className="text-left text-xs uppercase tracking-wide text-slate-500">
                  <th className="w-28 px-4 py-3">Type</th>
                  <th className="px-4 py-3">Test / Panel</th>
                  <th className="w-52 px-4 py-3">
                    TAT Threshold (days)
                  </th>
                </tr>
              </thead>
              <tbody>
                {!tatDataset ? (
                  <tr>
                    <td
                      colSpan={3}
                      className="p-8 text-center text-slate-500"
                    >
                      Select a dataset to enter TAT thresholds.
                    </td>
                  </tr>
                ) : tatItemsForDataset.length === 0 ? (
                  <tr>
                    <td
                      colSpan={3}
                      className="p-8 text-center text-slate-500"
                    >
                      No tests or panels are configured for this dataset.
                    </td>
                  </tr>
                ) : (
                  tatItemsForDataset.map((item) => (
                    <tr key={item.key} className="border-t">
                      <td className="px-4 py-2">
                        <span
                          className={`inline-flex rounded-full px-2 py-1 text-[11px] font-semibold ${
                            item.item_type === "panel"
                              ? "bg-indigo-50 text-indigo-700"
                              : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {item.item_type === "panel"
                            ? "Panel"
                            : "Test"}
                        </span>
                      </td>
                      <td className="px-4 py-2 font-medium text-slate-800">
                        {item.name}
                      </td>
                      <td className="px-4 py-2">
                        <Input
                          type="number"
                          min="0"
                          step="0.5"
                          value={tatValues[item.key] ?? ""}
                          onChange={(event) =>
                            setTatValues((current) => ({
                              ...current,
                              [item.key]: event.target.value,
                            }))
                          }
                          placeholder="e.g. 3"
                        />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="mt-5 flex justify-end">
            <Button
              type="button"
              onClick={saveTatDataset}
              disabled={!tatDataset || savingTat}
              className="bg-teal-600 text-white hover:bg-teal-700"
            >
              <FloppyDisk size={16} className="mr-2" />
              {savingTat
                ? "Saving…"
                : "Save / Update Dataset Thresholds"}
            </Button>
          </div>
        </Card>
      ) : activeTab === "test_reference" ? (
        <Card className="p-5 border border-slate-200 shadow-none space-y-4">
          <h2 className="font-heading text-xl font-semibold">Test Reference Ranges and Remarks</h2>
          <p className="text-sm text-slate-600">Select a dataset and test. These values appear in the printed test remarks column. Individual test remarks remain separate.</p>
          <div className="grid gap-3 md:grid-cols-2">
            <div><Label>Dataset</Label><select className="w-full border rounded p-2" value={referenceDataset} onChange={e => {setReferenceDataset(e.target.value);setReferenceTest("");}}>{datasets.map(d => <option key={d.key} value={d.key}>{d.name}</option>)}</select></div>
            <div><Label>Test</Label><select className="w-full border rounded p-2" value={referenceTest} onChange={e => setReferenceTest(e.target.value)}><option value="">Select test</option>{uniqueSorted(datasets.find(d => d.key === referenceDataset)?.tests || []).map(t => <option key={t} value={t}>{t}</option>)}</select></div>
            <div><Label>Normal / Reference Range</Label><Input value={referenceForm.normal_range} onChange={e => setReferenceForm(f => ({...f,normal_range:e.target.value}))} placeholder="e.g. 0–37" /></div>
            <div><Label>Unit (optional)</Label><Input value={referenceForm.unit} onChange={e => setReferenceForm(f => ({...f,unit:e.target.value}))} placeholder="e.g. U/mL" /></div>
          </div>
          <div><Label>Reference Range Remarks</Label><textarea className="w-full min-h-24 border rounded p-2" value={referenceForm.reference_remarks} onChange={e => setReferenceForm(f => ({...f,reference_remarks:e.target.value}))} placeholder="e.g. Negative: 0–40; Intermediate: >40–100; Positive: >100" /></div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={referenceForm.display_on_report} onChange={e => setReferenceForm(f => ({...f,display_on_report:e.target.checked}))}/>Display on printed report</label>
          <Button onClick={saveTestReference} disabled={!referenceTest || savingReference}>{savingReference ? "Saving…" : "Save Test Reference"}</Button>
        </Card>
      ) : (
        <Card className="p-5 border border-slate-200 shadow-none">
          <h2 className="font-heading text-xl font-semibold text-slate-900">
            {TABS.find((tab) => tab.key === activeTab)?.label}
          </h2>

          <div className="mt-4 flex flex-col sm:flex-row gap-2 max-w-2xl">
            <Input
              value={newValue}
              onChange={(e) => setNewValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addValue();
                }
              }}
              placeholder="Enter a new master value"
            />
            <Button
              onClick={addValue}
              className="bg-teal-600 hover:bg-teal-700 text-white"
            >
              <Plus size={16} className="mr-2" />
              Add
            </Button>
          </div>

          <div className="mt-5 border border-slate-200 rounded-md overflow-hidden max-w-3xl">
            {currentValues.length === 0 ? (
              <div className="p-6 text-center text-sm text-slate-500">
                No values available.
              </div>
            ) : (
              currentValues.map((value) => (
                <div
                  key={value}
                  className="flex items-center justify-between px-4 py-2 border-b last:border-b-0 border-slate-100"
                >
                  {activeTab === "test" && editingTest === value ? (
                    <div className="flex flex-1 items-center gap-2">
                      <Input
                        autoFocus
                        value={editingTestValue}
                        onChange={(event) =>
                          setEditingTestValue(event.target.value)
                        }
                        onKeyDown={(event) => {
                          if (event.key === "Enter") saveEditedTest();
                          if (event.key === "Escape") {
                            setEditingTest("");
                            setEditingTestValue("");
                          }
                        }}
                      />
                      <Button
                        type="button"
                        size="sm"
                        onClick={saveEditedTest}
                      >
                        Save
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setEditingTest("");
                          setEditingTestValue("");
                        }}
                      >
                        <X size={16} />
                      </Button>
                    </div>
                  ) : (
                    <>
                      <span className="text-sm text-slate-800">
                        {value}
                      </span>
                      <div className="flex items-center">
                        {activeTab === "test" && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            onClick={() => {
                              setEditingTest(value);
                              setEditingTestValue(value);
                            }}
                            className="text-slate-500 hover:text-blue-600"
                          >
                            <PencilSimple size={16} />
                          </Button>
                        )}
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          onClick={() => deleteValue(value)}
                          className="text-slate-500 hover:text-red-600"
                        >
                          <Trash size={16} />
                        </Button>
                      </div>
                    </>
                  )}
                </div>
              ))
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

function PanelMaster({ panels, datasets, tests, form, selectPanel, newPanel, setForm, toggleTest, save, remove }) {
  const allowed = datasets.find((d) => d.key === form.dataset)?.tests || tests;
  return <div className="grid grid-cols-1 lg:grid-cols-4 gap-4"><Card className="p-3 border shadow-none"><Button variant="outline" onClick={newPanel} className="w-full mb-3"><Plus size={16} className="mr-2"/>New Panel</Button><div className="space-y-1">{panels.map(p=><button key={p.id} type="button" onClick={()=>selectPanel(p)} className={`w-full text-left rounded px-3 py-2 text-sm border ${form.id===p.id?"border-blue-300 bg-blue-50":"border-transparent hover:bg-slate-50"}`}><div className="font-medium">{p.name}</div><div className="text-xs text-slate-500">{datasets.find(d=>d.key===p.dataset)?.name||p.dataset}</div></button>)}</div></Card><Card className="lg:col-span-3 p-5 border shadow-none"><div className="grid grid-cols-1 md:grid-cols-2 gap-4"><Field label="Panel name"><Input value={form.name} onChange={e=>setForm(f=>({...f,name:e.target.value}))}/></Field><Field label="Dataset"><select value={form.dataset} onChange={e=>setForm(f=>({...f,dataset:e.target.value,tests:[]}))} className="w-full border rounded p-2 bg-white"><option value="">Select dataset</option>{datasets.map(d=><option key={d.key} value={d.key}>{d.name}</option>)}</select></Field><div className="md:col-span-2"><label className="inline-flex gap-2"><Checkbox checked={form.active} onCheckedChange={x=>setForm(f=>({...f,active:!!x}))}/>Active</label></div><div className="md:col-span-2"><MappingList title="Tests in Panel" values={allowed} selected={form.tests} onToggle={toggleTest}/></div></div><div className="mt-5 flex justify-end gap-2">{form.id&&<Button variant="outline" onClick={()=>remove(form.id)} className="text-red-600"><Trash size={16} className="mr-2"/>Delete Panel</Button>}<Button onClick={save} className="bg-blue-600 text-white"><FloppyDisk size={16} className="mr-2"/>Save Panel</Button></div></Card></div>;
}

function SampleTestMappings({
  mappings,
  tests,
  panels,
  onToggleTest,
  onToggleAutoAssign,
  onTogglePanel,
  onToggleAutoAssignPanels,
}) {
  if (!mappings.length) {
    return (
      <div className="rounded-md border border-dashed border-slate-300 p-5 text-sm text-slate-500">
        Select one or more valid sample types to configure their permitted tests.
      </div>
    );
  }

  return (
    <div>
      <Label className="text-xs font-semibold tracking-[0.05em] uppercase text-slate-500">
        Sample–Test Mapping
      </Label>
      <div className="mt-2 space-y-3">
        {mappings.map((mapping) => (
          <Card
            key={mapping.sample_type}
            className="border border-slate-200 p-4 shadow-none"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="font-semibold text-slate-900">
                  {mapping.sample_type}
                </h3>
                <p className="text-xs text-slate-500">
                  Choose the tests permitted for this sample type.
                </p>
              </div>
              <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                <Checkbox
                  checked={!!mapping.auto_assign}
                  onCheckedChange={(checked) =>
                    onToggleAutoAssign(mapping.sample_type, !!checked)
                  }
                />
                Auto-assign mapped tests
              </label>
            </div>

            <div className="mt-3 grid max-h-60 grid-cols-1 gap-1 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 p-2 sm:grid-cols-2 lg:grid-cols-3">
              {tests.length === 0 ? (
                <div className="p-2 text-sm text-slate-500">
                  Add tests in Test Master first.
                </div>
              ) : (
                tests.map((test) => (
                  <label
                    key={test}
                    className="flex items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-white"
                  >
                    <Checkbox
                      checked={(mapping.tests || []).includes(test)}
                      onCheckedChange={(checked) =>
                        onToggleTest(mapping.sample_type, test, !!checked)
                      }
                    />
                    <span>{test}</span>
                  </label>
                ))
              )}
            </div>

            <div className="mt-4 border-t border-slate-200 pt-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="text-sm font-semibold text-slate-800">
                    Allowed Test Panels
                  </div>
                  <p className="text-xs text-slate-500">
                    Select panels valid for this sample type.
                  </p>
                </div>
                <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                  <Checkbox
                    checked={!!mapping.auto_assign_panels}
                    onCheckedChange={(checked) =>
                      onToggleAutoAssignPanels(
                        mapping.sample_type,
                        !!checked
                      )
                    }
                  />
                  Auto-assign mapped panels
                </label>
              </div>
              <div className="mt-3 grid max-h-48 grid-cols-1 gap-1 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 p-2 sm:grid-cols-2 lg:grid-cols-3">
                {panels.length === 0 ? (
                  <div className="p-2 text-sm text-slate-500">
                    No active panels available for this dataset.
                  </div>
                ) : (
                  panels.map((panel) => (
                    <label
                      key={panel.id}
                      className="flex items-start gap-2 rounded px-2 py-1.5 text-sm hover:bg-white"
                    >
                      <Checkbox
                        checked={(mapping.panels || []).includes(
                          panel.id
                        )}
                        onCheckedChange={(checked) =>
                          onTogglePanel(
                            mapping.sample_type,
                            panel.id,
                            !!checked
                          )
                        }
                      />
                      <span>
                        <span className="font-medium">
                          {panel.name}
                        </span>
                        <span className="block text-[11px] text-slate-500">
                          {(panel.tests || []).length} tests
                        </span>
                      </span>
                    </label>
                  ))
                )}
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}


function MappingList({ title, values, selected, onToggle }) {
  return (
    <div>
      <Label className="text-xs font-semibold tracking-[0.05em] uppercase text-slate-500">
        {title}
      </Label>
      <div className="mt-1.5 border border-slate-200 rounded-md bg-slate-50 max-h-72 overflow-y-auto p-2">
        {values.length === 0 ? (
          <div className="text-sm text-slate-500 p-2">
            No master values available. Add them in the corresponding master.
          </div>
        ) : (
          values.map((value) => (
            <label
              key={value}
              className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-white text-sm"
            >
              <Checkbox
                checked={(selected || []).includes(value)}
                onCheckedChange={(checked) => onToggle(value, !!checked)}
              />
              <span>{value}</span>
            </label>
          ))
        )}
      </div>
    </div>
  );
}

const Field = ({ label, children }) => (
  <div>
    <Label className="text-xs font-semibold tracking-[0.05em] uppercase text-slate-500">
      {label}
    </Label>
    <div className="mt-1.5">{children}</div>
  </div>
);
