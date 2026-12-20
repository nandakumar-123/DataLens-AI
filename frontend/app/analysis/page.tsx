"use client";

import React, { useState, useRef, useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  UploadCloud,
  Database,
  FileSpreadsheet,
  Trash2,
  CheckCircle2,
  ArrowRight,
  Zap,
  Unplug,
  FolderOpen,
  AlertCircle,
  Sparkles,
} from 'lucide-react';
import { AppLayout, PageContainer } from '../../components/layout/AppLayout';
import { AgentWorkflow } from '../../components/workflow/AgentWorkflow';
import { AgentDetailPanel } from '../../components/workflow/AgentDetailPanel';
import { Button } from '../../components/ui/Button';
import { Card, CardContent } from '../../components/ui/Card';
import { DatabaseConnectorModal } from '../../components/connectors/DatabaseConnectorModal';
import { DatasetValidationChecklist } from '../../components/upload/DatasetValidationChecklist';
import { mockAgents, mockEvents } from '../../lib/mock/workflow';
import { AgentDefinition } from '../../types/workflow';
import { datasetsApi, ValidateDatasetsResponse } from '../../lib/api/datasets';
import { analysisApi } from '../../lib/api/analysis';
import { fetchApi } from '../../lib/api/client';
import {
  connectorsApi,
  ConnectResponse,
  ImportDatasetResponse,
} from '../../lib/api/connectors';
import { useToast } from '../../components/ui/Toast';

export default function AnalysisPage() {
  const router = useRouter();
  const { showToast } = useToast();
  const [agents, setAgents] = useState<AgentDefinition[]>(
    mockAgents.map((a, idx) => ({
      ...a,
      status: idx === 0 ? 'active' : 'pending',
    }))
  );

  // Upload & validation state
  const [files, setFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<'idle' | 'uploading' | 'success' | 'error'>('idle');
  const [isValidatingFiles, setIsValidatingFiles] = useState(false);
  const [validationResult, setValidationResult] = useState<ValidateDatasetsResponse | null>(null);
  const [permissionConfirmed, setPermissionConfirmed] = useState(false);
  const [confidentialityConfirmed, setConfidentialityConfirmed] = useState(false);

  // Database connector state
  const [isConnectorModalOpen, setIsConnectorModalOpen] = useState(false);

  // Session Search, Filter, Sort & Pagination State
  const [sessionQuery, setSessionQuery] = useState('');
  const [sessionStatus, setSessionStatus] = useState('');
  const [sessionDateFrom, setSessionDateFrom] = useState('');
  const [sessionDateTo, setSessionDateTo] = useState('');
  const [sessionSort, setSessionSort] = useState<'newest' | 'oldest'>('newest');
  const [sessionOffset, setSessionOffset] = useState(0);
  const SESSION_LIMIT = 5;
  const [sessionList, setSessionList] = useState<any[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const timer = setTimeout(async () => {
      setLoadingSessions(true);
      setSessionError(null);
      try {
        const params = new URLSearchParams({
          limit: String(SESSION_LIMIT),
          offset: String(sessionOffset),
          sort: sessionSort,
        });
        if (sessionQuery.trim()) params.set('q', sessionQuery.trim());
        if (sessionStatus) params.set('status', sessionStatus);
        if (sessionDateFrom) params.set('date_from', sessionDateFrom);
        if (sessionDateTo) params.set('date_to', sessionDateTo);
        const rows = await fetchApi<any[]>(`/datasets/sessions?${params.toString()}`, { method: 'GET' });
        if (active) setSessionList(Array.isArray(rows) ? rows : []);
      } catch (err: any) {
        if (active) setSessionError(err.message || 'Failed to load sessions');
      } finally {
        if (active) setLoadingSessions(false);
      }
    }, 300);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [sessionQuery, sessionStatus, sessionDateFrom, sessionDateTo, sessionSort, sessionOffset]);
  const [webTopic, setWebTopic] = useState('');
  const [webHistorical, setWebHistorical] = useState(false);
  const [planningWeb, setPlanningWeb] = useState(false);
  const [webPlan, setWebPlan] = useState<{
    found: boolean;
    warning?: string;
    message?: string;
    table_name: string;
    proposed_columns: string[];
    sources_preview: string[];
  } | null>(null);
  const [collectingWeb, setCollectingWeb] = useState(false);
  const [webCollectError, setWebCollectError] = useState('');
  const [webCollected, setWebCollected] = useState<{
    session_id: string;
    filename: string;
    rows: number;
    columns: string[];
    source_urls: string[];
    preview: Record<string, unknown>[];
    progress?: { sources_found: number; records_collected: number; duplicates_removed: number; records_rejected: number };
    quality?: { quality_score: number; missing_cells: number };
  } | null>(null);
  const [activeConnection, setActiveConnection] = useState<ConnectResponse | null>(null);
  const [importedDataset, setImportedDataset] = useState<ImportDatasetResponse | null>(null);
  const [disconnecting, setDisconnecting] = useState(false);

  // Shared workflow state
  const [errorMessage, setErrorMessage] = useState('');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [inputSource, setInputSource] = useState<'upload' | 'database' | 'demo' | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [loadingDemoKey, setLoadingDemoKey] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const activeAgent = agents[0];

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const runValidation = async (targetFiles: File[]) => {
    if (targetFiles.length === 0) {
      setValidationResult(null);
      return;
    }
    setIsValidatingFiles(true);
    try {
      const res = await datasetsApi.validate(targetFiles);
      setValidationResult(res);
      if (res.has_media_files) {
        showToast(
          'Video/audio files require dedicated media-processing support and cannot be analyzed as tabular datasets.',
          'warning',
          'Media File Detected'
        );
      } else if (!res.can_proceed) {
        showToast('One or more files failed validation checks.', 'error', 'Validation Blocked');
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Validation check failed.';
      setErrorMessage(msg);
      setValidationResult(null);
    } finally {
      setIsValidatingFiles(false);
    }
  };

  const validateFiles = (selectedFiles: File[]) => {
    const newFiles = [...files];
    for (const file of selectedFiles) {
      if (!newFiles.some((f) => f.name === file.name)) {
        newFiles.push(file);
      }
    }
    setErrorMessage('');
    setFiles(newFiles);
    void runValidation(newFiles);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (uploadStatus === 'success') return;

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      validateFiles(Array.from(e.dataTransfer.files));
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      validateFiles(Array.from(e.target.files));
    }
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const removeFile = (fileName: string) => {
    const nextFiles = files.filter((f) => f.name !== fileName);
    setFiles(nextFiles);
    void runValidation(nextFiles);
  };

  const canUpload =
    files.length > 0 &&
    !isValidatingFiles &&
    Boolean(validationResult?.can_proceed) &&
    permissionConfirmed &&
    confidentialityConfirmed;

  const handleUpload = async () => {
    if (!canUpload) return;

    setUploadStatus('uploading');
    setErrorMessage('');

    try {
      const response = await datasetsApi.upload(files);
      setSessionId(response.session_id);
      setInputSource('upload');
      setUploadStatus('success');
      showToast('Files uploaded successfully! Ready for Agent 1 profiling.', 'success', 'Upload Complete');
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Upload failed. Please try again.';
      setUploadStatus('error');
      setErrorMessage(msg);
      showToast(msg || 'Upload failed', 'error', 'Error');
    }
  };

  const handleDatabaseImported = (
    result: ImportDatasetResponse,
    connection: ConnectResponse | null
  ) => {
    setSessionId(result.session_id);
    setImportedDataset(result);
    setActiveConnection(connection);
    setInputSource('database');
    setErrorMessage('');
    showToast(
      `Imported ${result.rows_imported.toLocaleString()} rows from ${result.original_filename}.`,
      'success',
      'Database Import Complete'
    );
  };

  const handleDisconnectDatabase = async () => {
    if (!activeConnection) return;
    setDisconnecting(true);
    try {
      await connectorsApi.disconnect(
        activeConnection.connection_id,
        activeConnection.owner_token
      );
      setActiveConnection(null);
      showToast('Database connection closed and credentials cleared.', 'info', 'Disconnected');
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to disconnect cleanly.';
      showToast(msg, 'error', 'Error');
    } finally {
      setDisconnecting(false);
    }
  };

  const handleDemoSelect = async (demoKey: string, demoTitle: string) => {
    setLoadingDemoKey(demoKey);
    setErrorMessage('');
    showToast(`Loading ${demoTitle} sample dataset...`, 'info', 'Loading Demo');
    try {
      const res = await datasetsApi.loadDemo(demoKey);
      setSessionId(res.session_id);
      setInputSource('demo');
      setUploadStatus('success');
      showToast(`${demoTitle} ready! Launching Agent 1 profiling.`, 'success', 'Demo Loaded');
      setIsProcessing(true);
      await analysisApi.runAgent1(res.session_id);
      router.push(`/analysis/${res.session_id}/agent-1`);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to load demo dataset.';
      setLoadingDemoKey(null);
      setErrorMessage(msg);
      showToast('Failed to load demo dataset.', 'error', 'Error');
    }
  };

  const runAgent1 = async () => {
    if (!sessionId) return;
    setIsProcessing(true);
    setErrorMessage('');

    setAgents(
      agents.map((a, idx) => ({
        ...a,
        status: idx === 0 ? 'processing' : 'pending',
      }))
    );

    try {
      await analysisApi.runAgent1(sessionId);
      showToast('Agent 1 dataset profiling finished!', 'success', 'Profiling Complete');
      router.push(`/analysis/${sessionId}/agent-1`);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Agent 1 processing failed.';
      setIsProcessing(false);
      setErrorMessage(msg);
      showToast(msg, 'error', 'Agent 1 Error');
      setAgents(
        agents.map((a, idx) => ({
          ...a,
          status: idx === 0 ? 'active' : 'pending',
        }))
      );
    }
  };

  return (
    <AppLayout>
      {/* Top Workflow Stepper */}
      <div className="bg-white border-b border-gray-200 pt-5 pb-2">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 mb-1">
            <div>
              <h1 className="text-lg font-bold text-gray-900">DataLens AI Workspace</h1>
              <p className="text-xs text-gray-500">
                Choose a data source to launch the 8-agent analytical pipeline
              </p>
            </div>
            <div className="flex items-center gap-2 self-start sm:self-auto">
              <a
                href="/benchmarks"
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 hover:bg-indigo-100 border border-indigo-200 transition-colors"
              >
                ML Benchmarks
              </a>
              {sessionId && (
                <a
                  href={`/analysis/${sessionId}/experiments`}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-purple-50 text-purple-700 hover:bg-purple-100 border border-purple-200 transition-colors"
                >
                  Experiments
                </a>
              )}
              {sessionId && (
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Session Ready ({sessionId.slice(0, 8)})
                </span>
              )}
            </div>
          </div>
          <AgentWorkflow agents={agents} />
        </div>
      </div>

      <PageContainer className="space-y-8">
        {/* Global Error Banner */}
        {errorMessage && (
          <div className="p-4 bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl flex items-start gap-3">
            <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
            <span>{errorMessage}</span>
          </div>
        )}

        {isProcessing ? (
          <Card>
            <CardContent className="p-12 text-center">
              <svg
                className="animate-spin h-10 w-10 text-indigo-600 mx-auto mb-5"
                xmlns="http://www.w3.org/2000/svg"
                fill="none"
                viewBox="0 0 24 24"
              >
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path
                  className="opacity-75"
                  fill="currentColor"
                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                />
              </svg>
              <h3 className="text-lg font-bold text-gray-900 mb-1.5">Agent 1 is profiling your dataset</h3>
              <p className="text-sm text-gray-500">
                Inspecting schema, detecting key relationships, and preparing quality diagnostics...
              </p>
            </CardContent>
          </Card>
        ) : (
          <>
            {/* PRIMARY DATASET INPUT SECTION: Two Balanced Cards Side by Side */}
            <section aria-label="Dataset Input Options">
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-stretch">
                {/* OPTION A: UPLOAD DATASET */}
                <Card className="flex flex-col h-full border-gray-200 hover:border-indigo-200 transition-colors">
                  <CardContent className="p-6 sm:p-7 flex flex-col flex-1 justify-between space-y-6">
                    <div className="space-y-5">
                      <div className="flex items-start gap-4">
                        <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100 flex items-center justify-center shrink-0">
                          <UploadCloud className="w-5 h-5" />
                        </div>
                        <div>
                          <h2 className="text-lg font-bold text-gray-900">Upload Dataset</h2>
                          <p className="text-sm text-gray-500 mt-0.5">
                            Upload CSV, XLSX, XLS, JSON, Parquet, or TXT files.
                          </p>
                        </div>
                      </div>

                      {uploadStatus === 'success' && inputSource === 'upload' ? (
                        <div className="p-6 rounded-xl bg-emerald-50/70 border border-emerald-200 text-center space-y-3">
                          <div className="w-12 h-12 rounded-full bg-emerald-100 text-emerald-600 flex items-center justify-center mx-auto">
                            <CheckCircle2 className="w-6 h-6" />
                          </div>
                          <div>
                            <p className="text-sm font-bold text-gray-900">Dataset upload complete</p>
                            <p className="text-xs text-gray-600 mt-0.5">
                              {files.length} file{files.length !== 1 ? 's' : ''} ready for Agent 1 profiling.
                            </p>
                          </div>
                          <div className="text-left space-y-1.5 pt-2">
                            {files.map((file) => (
                              <div
                                key={file.name}
                                className="flex items-center justify-between px-3 py-2 rounded-lg bg-white border border-emerald-200 text-xs"
                              >
                                <span className="font-medium text-gray-800 truncate">{file.name}</span>
                                <span className="text-gray-500 shrink-0 ml-2">
                                  {(file.size / (1024 * 1024)).toFixed(2)} MB · Uploaded
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : (
                        <>
                          <div
                            className={`border-2 border-dashed rounded-xl p-6 text-center transition-colors cursor-pointer ${
                              isDragging
                                ? 'border-indigo-500 bg-indigo-50/50'
                                : 'border-gray-300 bg-gray-50/70 hover:border-indigo-400 hover:bg-white'
                            }`}
                            onDragOver={handleDragOver}
                            onDragLeave={handleDragLeave}
                            onDrop={handleDrop}
                            onClick={() => fileInputRef.current?.click()}
                          >
                            <input
                              type="file"
                              multiple
                              accept=".csv,.xlsx,.xls,.json,.parquet,.txt"
                              className="hidden"
                              ref={fileInputRef}
                              onChange={handleFileChange}
                            />
                            <div className="flex flex-col items-center gap-2.5">
                              <div className="w-10 h-10 rounded-full bg-white border border-gray-200 flex items-center justify-center text-indigo-600">
                                <FolderOpen className="w-5 h-5" />
                              </div>
                              <div className="text-sm text-gray-600">
                                Drag & drop files here, or{' '}
                                <span className="font-semibold text-indigo-600">browse from device</span>
                              </div>
                              <p className="text-xs text-gray-400">CSV, XLSX, XLS, JSON, Parquet, TXT · Max 50 MB</p>
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="mt-1"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  fileInputRef.current?.click();
                                }}
                              >
                                Browse Files
                              </Button>
                            </div>
                          </div>

                          {files.length > 0 && (
                            <div className="border border-gray-200 rounded-xl divide-y divide-gray-100 bg-white overflow-hidden">
                              {files.map((file) => (
                                <div
                                  key={file.name}
                                  className="flex items-center justify-between px-3.5 py-2.5 text-sm hover:bg-gray-50"
                                >
                                  <div className="flex items-center gap-3 min-w-0">
                                    <FileSpreadsheet className="w-4 h-4 text-indigo-600 shrink-0" />
                                    <div className="min-w-0">
                                      <p className="text-xs font-semibold text-gray-900 truncate">{file.name}</p>
                                      <p className="text-[11px] text-gray-500">
                                        {(file.size / (1024 * 1024)).toFixed(2)} MB ·{' '}
                                        {uploadStatus === 'uploading' ? 'Uploading...' : 'Ready'}
                                      </p>
                                    </div>
                                  </div>
                                  <button
                                    type="button"
                                    onClick={() => removeFile(file.name)}
                                    disabled={uploadStatus === 'uploading'}
                                    className="p-1.5 text-gray-400 hover:text-red-600 rounded-lg transition-colors"
                                    title="Remove file"
                                  >
                                    <Trash2 className="w-4 h-4" />
                                  </button>
                                </div>
                              ))}
                            </div>
                          )}

                          <DatasetValidationChecklist
                            reports={validationResult?.files || []}
                            isValidating={isValidatingFiles}
                            hasMediaFiles={validationResult?.has_media_files}
                            mediaWarnings={validationResult?.media_warnings}
                            permissionConfirmed={permissionConfirmed}
                            onPermissionChange={setPermissionConfirmed}
                            confidentialityConfirmed={confidentialityConfirmed}
                            onConfidentialityChange={setConfidentialityConfirmed}
                          />
                        </>
                      )}
                    </div>

                    <div className="pt-4 border-t border-gray-100 flex items-center justify-between gap-3">
                      <span className="text-xs text-gray-500">
                        {uploadStatus === 'success' && inputSource === 'upload'
                          ? 'Ready to profile'
                          : `${files.length} file${files.length !== 1 ? 's' : ''} selected`}
                      </span>
                      {uploadStatus === 'success' && inputSource === 'upload' ? (
                        <Button variant="primary" onClick={runAgent1}>
                          Continue to Agent 1 <ArrowRight className="w-4 h-4 ml-1.5" />
                        </Button>
                      ) : (
                        <Button
                          variant="primary"
                          onClick={handleUpload}
                          disabled={!canUpload}
                          isLoading={uploadStatus === 'uploading'}
                        >
                          Upload Dataset
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>

                {/* OPTION B: CONNECT DATABASE */}
                <Card className="flex flex-col h-full border-gray-200 hover:border-indigo-200 transition-colors">
                  <CardContent className="p-6 sm:p-7 flex flex-col flex-1 justify-between space-y-6">
                    <div className="space-y-5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-start gap-4">
                          <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100 flex items-center justify-center shrink-0">
                            <Database className="w-5 h-5" />
                          </div>
                          <div>
                            <h2 className="text-lg font-bold text-gray-900">Connect Database</h2>
                            <p className="text-sm text-gray-500 mt-0.5">
                              Connect your database and import data directly into DataLens AI.
                            </p>
                          </div>
                        </div>
                        <span className="px-2.5 py-1 rounded-md bg-indigo-50 text-indigo-700 border border-indigo-100 text-[11px] font-bold shrink-0">
                          MCP Powered
                        </span>
                      </div>

                      {importedDataset && inputSource === 'database' ? (
                        <div className="p-5 rounded-xl bg-emerald-50/70 border border-emerald-200 space-y-3">
                          <div className="flex items-center justify-between">
                            <span className="inline-flex items-center gap-1.5 text-sm font-bold text-emerald-800">
                              <CheckCircle2 className="w-4 h-4" />
                              Dataset Imported
                            </span>
                            {activeConnection && (
                              <span className="text-xs font-medium text-emerald-700">
                                {activeConnection.display_label}
                              </span>
                            )}
                          </div>
                          <div className="p-3 rounded-lg bg-white border border-emerald-200 text-xs space-y-1">
                            <div className="font-semibold text-gray-900">
                              {importedDataset.datasets && importedDataset.datasets.length > 1
                                ? `${importedDataset.datasets.length} Tables Imported`
                                : importedDataset.original_filename}
                            </div>
                            <div className="text-gray-500">
                              {importedDataset.rows_imported.toLocaleString()} total rows ·{' '}
                              {importedDataset.datasets && importedDataset.datasets.length > 1
                                ? importedDataset.datasets.map((d) => d.original_filename).join(', ')
                                : `${importedDataset.columns.length} columns · ${(importedDataset.file_size_bytes / 1024).toFixed(1)} KB`}
                            </div>
                          </div>
                        </div>
                      ) : (
                        <div className="p-5 rounded-xl bg-gray-50/80 border border-gray-200 space-y-3.5">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-semibold text-gray-600 uppercase tracking-wider">
                              11 Supported Connectors
                            </span>
                            <span className="text-[11px] font-semibold text-indigo-600">
                              SQL · NoSQL · Cloud
                            </span>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {[
                              'MySQL',
                              'PostgreSQL',
                              'SQLite',
                              'SQL Server',
                              'MariaDB',
                              'MongoDB',
                              'Redis',
                              'ClickHouse',
                              'DuckDB',
                              'Supabase',
                              'Neon',
                            ].map((dbName) => (
                              <span
                                key={dbName}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white border border-gray-200 text-xs font-medium text-gray-700"
                              >
                                <Database className="w-3 h-3 text-indigo-500" />
                                {dbName}
                              </span>
                            ))}
                          </div>
                          <p className="text-xs text-gray-500 leading-relaxed">
                            Explore schemas, preview up to 100 rows, run read-only queries, and import single or multiple tables directly into the 8-agent workflow.
                          </p>
                        </div>
                      )}
                    </div>

                    <div className="pt-4 border-t border-gray-100 flex flex-wrap items-center justify-between gap-3">
                      {activeConnection ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={handleDisconnectDatabase}
                          isLoading={disconnecting}
                          className="text-red-600 border-red-200 hover:bg-red-50"
                        >
                          <Unplug className="w-3.5 h-3.5 mr-1.5" />
                          Disconnect
                        </Button>
                      ) : (
                        <span className="text-xs text-gray-500">Read-only · Encrypted credentials</span>
                      )}

                      <div className="flex items-center gap-2.5 ml-auto">
                        {importedDataset && inputSource === 'database' ? (
                          <>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setIsConnectorModalOpen(true)}
                            >
                              Import Another
                            </Button>
                            <Button variant="primary" onClick={runAgent1}>
                              Continue to Agent 1 <ArrowRight className="w-4 h-4 ml-1.5" />
                            </Button>
                          </>
                        ) : (
                          <Button variant="primary" onClick={() => setIsConnectorModalOpen(true)}>
                            <Database className="w-4 h-4 mr-1.5" />
                            Connect Database
                          </Button>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>

                {/* OPTION C: COLLECT FROM WEB (REAL DATA, MAX 50 ROWS) */}
                <Card className="flex flex-col h-full border-gray-200 hover:border-emerald-200 transition-colors">
                  <CardContent className="p-6 sm:p-7 flex flex-col flex-1 justify-between space-y-5">
                    <div className="space-y-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-start gap-4">
                          <div className="w-11 h-11 rounded-xl bg-emerald-50 text-emerald-600 border border-emerald-100 flex items-center justify-center shrink-0">
                            <Sparkles className="w-5 h-5" />
                          </div>
                          <div>
                            <h2 className="text-lg font-bold text-gray-900">Collect from Web</h2>
                            <p className="text-sm text-gray-500 mt-0.5">
                              Search real public tables &amp; open data APIs (max 50 rows, zero fake data).
                            </p>
                          </div>
                        </div>
                        <span className="px-2.5 py-1 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-100 text-[11px] font-bold shrink-0">
                          Max 50 Rows
                        </span>
                      </div>

                      <div className="space-y-2.5">
                        <input
                          type="text"
                          value={webTopic}
                          onChange={(e) => {
                            setWebTopic(e.target.value);
                            setWebPlan(null);
                            setWebCollected(null);
                          }}
                          placeholder="e.g. List of countries by GDP"
                          className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-xs font-medium text-slate-800 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                        />
                        <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={webHistorical}
                            onChange={(e) => setWebHistorical(e.target.checked)}
                            className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600"
                          />
                          <span>Include Historical Years (multi-year trend)</span>
                        </label>
                        {webCollectError && (
                          <p className="text-xs text-rose-600 font-medium">{webCollectError}</p>
                        )}
                      </div>

                      {webPlan && !webPlan.found && (
                        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 font-medium">
                          {webPlan.warning}
                        </div>
                      )}

                      {webPlan && webPlan.found && !webCollected && (
                        <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 space-y-2 text-xs">
                          <div className="font-bold text-indigo-900">
                            Proposed Table: {webPlan.table_name}
                          </div>
                          <div className="text-[11px] text-slate-600">
                            <span className="font-semibold">Columns:</span> {webPlan.proposed_columns.join(', ')}
                          </div>
                          <div className="text-[11px] text-emerald-700 font-semibold">
                            {webPlan.message}
                          </div>
                        </div>
                      )}

                      {webCollected && (
                        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 space-y-2 text-xs">
                          <div className="flex items-center justify-between font-bold text-emerald-800">
                            <span>✓ {webCollected.rows} rows • Quality {webCollected.quality?.quality_score ?? 100}%</span>
                            <span className="font-mono text-[11px]">{webCollected.columns.length} cols</span>
                          </div>
                          {webCollected.progress && (
                            <div className="text-[11px] text-slate-600">
                              Sources: {webCollected.progress.sources_found} • Deduped: {webCollected.progress.duplicates_removed}
                            </div>
                          )}
                          {webCollected.source_urls[0] && (
                            <p className="text-[11px] text-slate-600 truncate">
                              Source: {webCollected.source_urls[0]}
                            </p>
                          )}
                          <div className="flex flex-wrap gap-2 pt-1">
                            <a
                              href={datasetsApi.getCollectedDownloadUrl(webCollected.session_id, 'csv')}
                              className="px-2.5 py-1 rounded-lg bg-white border border-emerald-200 text-emerald-700 font-bold hover:bg-emerald-50"
                            >
                              Download CSV
                            </a>
                            <a
                              href={datasetsApi.getCollectedDownloadUrl(webCollected.session_id, 'xlsx')}
                              className="px-2.5 py-1 rounded-lg bg-white border border-indigo-200 text-indigo-700 font-bold hover:bg-indigo-50"
                            >
                              Download Excel
                            </a>
                            <button
                              type="button"
                              onClick={async () => {
                                setCollectingWeb(true);
                                try {
                                  const res = await datasetsApi.collectWeb(webTopic.trim(), 50, webHistorical);
                                  setWebCollected(res);
                                  setSessionId(res.session_id);
                                } finally {
                                  setCollectingWeb(false);
                                }
                              }}
                              className="px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-slate-700 font-bold hover:bg-slate-50"
                            >
                              ↻ Refresh
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="flex items-center justify-between gap-3 pt-2 border-t border-gray-100">
                      <span className="text-xs text-gray-500">Wikipedia &amp; World Bank</span>
                      {webCollected ? (
                        <Button
                          variant="primary"
                          onClick={() => router.push(`/analysis/${webCollected.session_id}/agent-1`)}
                        >
                          Approve &amp; Continue <ArrowRight className="w-4 h-4 ml-1.5" />
                        </Button>
                      ) : webPlan?.found ? (
                        <Button
                          variant="success"
                          disabled={collectingWeb}
                          isLoading={collectingWeb}
                          onClick={async () => {
                            setCollectingWeb(true);
                            setWebCollectError('');
                            try {
                              const res = await datasetsApi.collectWeb(webTopic.trim(), 50, webHistorical);
                              setWebCollected(res);
                              setSessionId(res.session_id);
                              setInputSource('upload');
                            } catch (err: unknown) {
                              setWebCollectError(err instanceof Error ? err.message : 'Failed to collect web data.');
                            } finally {
                              setCollectingWeb(false);
                            }
                          }}
                        >
                          Confirm &amp; Collect
                        </Button>
                      ) : (
                        <Button
                          variant="success"
                          disabled={planningWeb || !webTopic.trim()}
                          isLoading={planningWeb}
                          onClick={async () => {
                            setPlanningWeb(true);
                            setWebCollectError('');
                            setWebPlan(null);
                            try {
                              const plan = await datasetsApi.planWebCollection(webTopic.trim(), webHistorical);
                              setWebPlan(plan);
                            } catch (err: unknown) {
                              setWebCollectError(err instanceof Error ? err.message : 'Failed to preview sources.');
                            } finally {
                              setPlanningWeb(false);
                            }
                          }}
                        >
                          Preview Columns
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              </div>
            </section>

            {/* SECONDARY ROW: One-Click Demo Datasets + Active Agent Panel */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
              <div className="lg:col-span-2 space-y-5">
                <Card className="border-indigo-100 bg-white">
                  <CardContent className="p-6">
                    <div className="flex items-center justify-between mb-4">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center">
                          <Zap className="w-4 h-4" />
                        </div>
                        <div>
                          <h3 className="text-sm font-bold text-gray-900">One-Click Demo Datasets</h3>
                          <p className="text-xs text-gray-500">
                            Test the full 8-agent pipeline immediately with sample benchmarks
                          </p>
                        </div>
                      </div>
                      <span className="hidden sm:inline-flex px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700 bg-indigo-50 border border-indigo-100 rounded-md">
                        Instant Launch
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <button
                        type="button"
                        onClick={() => handleDemoSelect('churn', 'Customer Churn')}
                        disabled={loadingDemoKey !== null || isProcessing}
                        className="p-4 bg-gray-50/70 hover:bg-indigo-50/50 border border-gray-200 hover:border-indigo-300 rounded-xl text-left transition-all disabled:opacity-50"
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-bold text-gray-900">Customer Churn</span>
                          <span className="text-[10px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded">
                            Classification
                          </span>
                        </div>
                        <p className="text-xs text-gray-500 line-clamp-2">
                          300 users, contract terms, tenure, charges, tickets & churn labels.
                        </p>
                        <div className="mt-2.5 text-xs font-semibold text-indigo-600">
                          {loadingDemoKey === 'churn' ? 'Loading...' : 'Launch Demo →'}
                        </div>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleDemoSelect('sales', 'E-Commerce Sales')}
                        disabled={loadingDemoKey !== null || isProcessing}
                        className="p-4 bg-gray-50/70 hover:bg-indigo-50/50 border border-gray-200 hover:border-indigo-300 rounded-xl text-left transition-all disabled:opacity-50"
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-bold text-gray-900">E-Commerce Sales</span>
                          <span className="text-[10px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 rounded">
                            Regression
                          </span>
                        </div>
                        <p className="text-xs text-gray-500 line-clamp-2">
                          350 campaigns, ad spend, web visits, conversion rate & revenue.
                        </p>
                        <div className="mt-2.5 text-xs font-semibold text-indigo-600">
                          {loadingDemoKey === 'sales' ? 'Loading...' : 'Launch Demo →'}
                        </div>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleDemoSelect('health', 'Healthcare Diagnostics')}
                        disabled={loadingDemoKey !== null || isProcessing}
                        className="p-4 bg-gray-50/70 hover:bg-indigo-50/50 border border-gray-200 hover:border-indigo-300 rounded-xl text-left transition-all disabled:opacity-50"
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-bold text-gray-900">Healthcare Risk</span>
                          <span className="text-[10px] font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 px-1.5 py-0.5 rounded">
                            Diagnosis
                          </span>
                        </div>
                        <p className="text-xs text-gray-500 line-clamp-2">
                          250 patients, BMI, glucose, blood pressure, insulin & outcome risk.
                        </p>
                        <div className="mt-2.5 text-xs font-semibold text-indigo-600">
                          {loadingDemoKey === 'health' ? 'Loading...' : 'Launch Demo →'}
                        </div>
                      </button>
                    </div>
                  </CardContent>
                </Card>

                {/* Session Search, Filter & Pagination */}
                <Card>
                  <CardContent className="p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-bold text-gray-900">Recent Analysis Sessions</h3>
                        <p className="text-xs text-gray-500">Search by session ID or dataset name, filter by status/date, and resume any workflow.</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSessionQuery('');
                          setSessionStatus('');
                          setSessionDateFrom('');
                          setSessionDateTo('');
                          setSessionSort('newest');
                          setSessionOffset(0);
                        }}
                        className="px-3 py-1 rounded-lg text-xs font-semibold bg-gray-100 hover:bg-gray-200 text-gray-700"
                      >
                        Clear Filters
                      </button>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
                      <input
                        type="text"
                        value={sessionQuery}
                        onChange={(e) => { setSessionQuery(e.target.value); setSessionOffset(0); }}
                        placeholder="Search dataset or session..."
                        className="lg:col-span-2 px-3 py-2 text-xs border border-gray-200 rounded-lg focus:outline-none focus:border-blue-500"
                      />
                      <select
                        value={sessionStatus}
                        onChange={(e) => { setSessionStatus(e.target.value); setSessionOffset(0); }}
                        className="px-3 py-2 text-xs border border-gray-200 rounded-lg bg-white"
                      >
                        <option value="">All Statuses</option>
                        <option value="uploaded">Uploaded</option>
                        <option value="agent_7_completed">Agent 7 Completed</option>
                        <option value="completed">Completed</option>
                      </select>
                      <input
                        type="date"
                        value={sessionDateFrom}
                        onChange={(e) => { setSessionDateFrom(e.target.value); setSessionOffset(0); }}
                        title="From Date"
                        className="px-2.5 py-2 text-xs border border-gray-200 rounded-lg"
                      />
                      <select
                        value={sessionSort}
                        onChange={(e) => { setSessionSort(e.target.value as 'newest' | 'oldest'); setSessionOffset(0); }}
                        className="px-3 py-2 text-xs border border-gray-200 rounded-lg bg-white"
                      >
                        <option value="newest">Newest First</option>
                        <option value="oldest">Oldest First</option>
                      </select>
                    </div>

                    {loadingSessions ? (
                      <p className="text-xs text-gray-500 py-3">Loading sessions...</p>
                    ) : sessionError ? (
                      <p className="text-xs text-rose-600 bg-rose-50 border border-rose-200 p-2.5 rounded-lg">{sessionError}</p>
                    ) : sessionList.length === 0 ? (
                      <p className="text-xs text-gray-500 py-3">No matching analysis sessions found.</p>
                    ) : (
                      <div className="divide-y divide-gray-100 border border-gray-100 rounded-xl overflow-hidden">
                        {sessionList.map((s: any) => (
                          <div key={s.session_id} className="p-3 bg-white hover:bg-slate-50 flex flex-wrap items-center justify-between gap-2 text-xs">
                            <div>
                              <div className="font-bold text-gray-900">
                                {(s.datasets && s.datasets.length > 0) ? s.datasets.join(', ') : s.session_id}
                              </div>
                              <div className="text-[11px] text-gray-500 font-mono">
                                {s.session_id.slice(0, 8)}... · {s.status} · {s.created_at ? s.created_at.slice(0, 10) : ''}
                              </div>
                            </div>
                            <Link
                              href={`/analysis/${s.session_id}/agent-1`}
                              className="px-3 py-1.5 rounded-lg bg-blue-50 text-blue-700 hover:bg-blue-100 font-bold"
                            >
                              Open →
                            </Link>
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="flex items-center justify-between pt-1 text-xs">
                      <button
                        type="button"
                        disabled={sessionOffset === 0 || loadingSessions}
                        onClick={() => setSessionOffset(Math.max(0, sessionOffset - SESSION_LIMIT))}
                        className="px-3 py-1 rounded-lg border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40"
                      >
                        ← Prev
                      </button>
                      <span className="text-gray-500 font-mono">
                        Showing {sessionOffset + 1}–{sessionOffset + sessionList.length}
                      </span>
                      <button
                        type="button"
                        disabled={sessionList.length < SESSION_LIMIT || loadingSessions}
                        onClick={() => setSessionOffset(sessionOffset + SESSION_LIMIT)}
                        className="px-3 py-1 rounded-lg border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-40"
                      >
                        Next →
                      </button>
                    </div>
                  </CardContent>
                </Card>

                <div className="flex items-center justify-between pt-2">
                  <Link href="/">
                    <Button variant="ghost">Back to Home</Button>
                  </Link>
                  {sessionId && (
                    <Button variant="primary" onClick={runAgent1}>
                      Launch Agent 1 Profiling <ArrowRight className="w-4 h-4 ml-1.5" />
                    </Button>
                  )}
                </div>
              </div>

              <div className="lg:col-span-1">
                <AgentDetailPanel agent={activeAgent} events={[]} sessionId={sessionId} />
              </div>
            </div>
          </>
        )}
      </PageContainer>

      <DatabaseConnectorModal
        isOpen={isConnectorModalOpen}
        onClose={() => setIsConnectorModalOpen(false)}
        onImported={handleDatabaseImported}
      />
    </AppLayout>
  );
}
