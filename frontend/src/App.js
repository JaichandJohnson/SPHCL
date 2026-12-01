import React from "react";
import "@/App.css";
import "@/mds-theme.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider } from "@/context/AuthContext";
import ProtectedRoute from "@/components/ProtectedRoute";
import Layout from "@/components/Layout";
import Login from "@/pages/Login";
import Dashboard from "@/pages/Dashboard";
import DataEntry from "@/pages/DataEntry";
import Records from "@/pages/Records";
import Reports from "@/pages/Reports";
import ReportPrint from "@/pages/ReportPrint";
import BulkImport from "@/pages/BulkImport";
import BulkResult from "@/pages/BulkResult";
import IndividualResult from "@/pages/IndividualResult";
import DiphtheriaAST from "@/pages/DiphtheriaAST";
import Settings from "@/pages/Settings";
import BackupRestore from "@/pages/BackupRestore";

function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<Login />} />

      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/entry" element={<DataEntry />} />
        <Route path="/entry/:id" element={<DataEntry />} />
        <Route path="/records" element={<Records />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/print" element={<ReportPrint />} />
        <Route path="/import" element={<BulkImport />} />
        <Route path="/individual-result" element={<IndividualResult />} />
        <Route path="/diphtheria-ast/:id" element={<DiphtheriaAST />} />
        <Route path="/bulk-result" element={<BulkResult />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/backup" element={<BackupRestore />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
      
    </Routes>
  );
}

export default function App() {
  return (
    <div className="App">
      <BrowserRouter>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </BrowserRouter>
    </div>
  );
}
