"use client";

import React, { useMemo, useState } from 'react';
import {
  GitBranch,
  RotateCcw,
  FileCode2,
  FileJson,
  ShieldCheck,
  ShieldAlert,
  ShieldQuestion,
  X,
  Layers,
  Cpu,
  Database,
  ArrowDown,
  CheckCircle2,
  Clock,
  Activity,
} from 'lucide-react';
import { analysisApi, FullLineageResponse, SessionLineageResponse } from '../../lib/api/analysis';

interface LineageAuditDrawerProps {
  sessionId: string;
  onUndoSuccess?: () => void;
  buttonLabel?: string;
}

type LineageNodeKind = 'source' | 'version' | 'audit' | 'experiment' | 'integrity';

interface LineageGraphNode {
  id: string;
  kind: LineageNodeKind;
  stage: string;
  title: string;
  subtitle: string;
  status: string;
  timestamp: string | null;
  relatedId: string | null;
  recordedHash: string | null;
  computedHash?: string | null;
  integrityStatus?: 'verified' | 'failed' | 'unavailable';
  extra?: Record<string, string | number | null | undefined>;
}

function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return 'Not recorded';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}

function StatusBadge({ status }: { status: string }) {
  const lower = status.toLowerCase();
  const style =
    lower === 'verified' || lower === 'completed' || lower === 'approved' || lower === 'success'
      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : lower === 'failed' || lower === 'error' || lower === 'rejected'
      ? 'bg-red-50 text-red-700 border-red-200'
      : lower === 'unavailable' || lower === 'pending'
      ? 'bg-amber-50 text-amber-800 border-amber-200'
      : 'bg-indigo-50 text-indigo-700 border-indigo-200';
  return (
    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold uppercase tracking-wide ${style}`}>
      {status}
    </span>
  );
}

export function LineageHistoryButton({ sessionId, onUndoSuccess, buttonLabel = 'Lineage & Audit' }: LineageAuditDrawerProps) {
  const [open, setOpen] = useState(false);
  const [lineage, setLineage] = useState<SessionLineageResponse | null>(null);
  const [fullLineage, setFullLineage] = useState<FullLineageResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);
  const [error, setError] = useState('');
  const [activeTab, setActiveTab] = useState<'graph' | 'details'>('graph');
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const fetchLineage = async () => {
    if (!sessionId) return;
    setLoading(true);
    setError('');
    try {
      const [basicRes, fullRes] = await Promise.allSettled([
        analysisApi.getSessionLineage(sessionId),
        analysisApi.getFullLineage(sessionId),
      ]);

      if (basicRes.status === 'fulfilled') {
        setLineage(basicRes.value);
      } else {
        setLineage(null);
      }

      if (fullRes.status === 'fulfilled') {
        setFullLineage(fullRes.value);
      } else {
        setFullLineage(null);
      }

      if (basicRes.status === 'rejected' && fullRes.status === 'rejected') {
        const reason = fullRes.reason instanceof Error ? fullRes.reason.message : 'Unable to load lineage.';
        setError(reason);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to load lineage.');
    } finally {
      setLoading(false);
    }
  };

  const handleOpen = () => {
    setOpen(true);
    setSelectedNodeId(null);
    void fetchLineage();
  };

  const handleUndo = async () => {
    if (!sessionId) return;
    setUndoBusy(true);
    setError('');
    try {
      await analysisApi.undoAgent2Clean(sessionId);
      await fetchLineage();
      if (onUndoSuccess) {
        onUndoSuccess();
      } else {
        window.location.reload();
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Undo failed.');
    } finally {
      setUndoBusy(false);
    }
  };

  const handleDownloadRecipe = async (format: 'json' | 'py') => {
    try {
      const data = await analysisApi.getSessionRecipe(sessionId);
      const content = format === 'py' ? data.python_script : JSON.stringify(data.recipe_json, null, 2);
      const blob = new Blob([content], { type: format === 'py' ? 'text/x-python' : 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = format === 'py' ? `datalens_recipe_${sessionId.slice(0, 8)}.py` : `datalens_recipe_${sessionId.slice(0, 8)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to export recipe.');
    }
  };

  const graphNodes = useMemo<LineageGraphNode[]>(() => {
    const nodes: LineageGraphNode[] = [];

    if (lineage?.sources?.length) {
      for (const src of lineage.sources) {
        nodes.push({
          id: `source-${src.id}`,
          kind: 'source',
          stage: 'Source Dataset',
          title: src.filename,
          subtitle: `${(src.file_size_bytes / 1024).toFixed(1)} KB${src.mime_type ? ` · ${src.mime_type}` : ''}`,
          status: 'recorded',
          timestamp: src.created_at,
          relatedId: src.id,
          recordedHash: null,
        });
      }
    }

    const fullVersions = fullLineage?.dataset_versions ?? [];
    const basicVersionsByNum = new Map((lineage?.versions ?? []).map((v) => [v.version_number, v]));

    if (fullVersions.length > 0) {
      for (const fv of fullVersions) {
        const bv = basicVersionsByNum.get(fv.version);
        nodes.push({
          id: `version-${fv.version}`,
          kind: 'version',
          stage: 'Dataset Version',
          title: `Version v${fv.version}${bv?.operation ? ` · ${bv.operation}` : ''}`,
          subtitle: fv.path || 'Snapshot recorded',
          status: bv?.quality_score !== null && bv?.quality_score !== undefined ? `Quality ${bv.quality_score}` : 'recorded',
          timestamp: fv.created_at ?? bv?.created_at ?? null,
          relatedId: `v${fv.version}`,
          recordedHash: fv.sha256 ?? bv?.file_hash ?? null,
          extra: {
            Path: fv.path,
            Quality: bv?.quality_score ?? null,
          },
        });
      }
    } else if (lineage?.versions?.length) {
      for (const bv of lineage.versions) {
        nodes.push({
          id: `version-${bv.version_number}`,
          kind: 'version',
          stage: 'Dataset Version',
          title: `Version v${bv.version_number} · ${bv.operation}`,
          subtitle: 'Dataset transformation snapshot',
          status: bv.quality_score !== null && bv.quality_score !== undefined ? `Quality ${bv.quality_score}` : 'recorded',
          timestamp: bv.created_at,
          relatedId: `v${bv.version_number}`,
          recordedHash: bv.file_hash,
        });
      }
    }

    const auditEvents = fullLineage?.audit_events ?? [];
    if (auditEvents.length > 0) {
      for (const ev of auditEvents) {
        nodes.push({
          id: `audit-${ev.id}`,
          kind: 'audit',
          stage: 'Workflow & Approval',
          title: `${ev.agent} · ${ev.action}`,
          subtitle: `Audit event (${ev.status})`,
          status: ev.status,
          timestamp: ev.created_at,
          relatedId: ev.id,
          recordedHash: null,
        });
      }
    } else if (lineage?.audit_trail?.length) {
      for (const ev of lineage.audit_trail) {
        nodes.push({
          id: `audit-${ev.id}`,
          kind: 'audit',
          stage: 'Workflow & Approval',
          title: `${ev.agent_name} · ${ev.action}`,
          subtitle: `Audit event (${ev.status})`,
          status: ev.status,
          timestamp: ev.created_at,
          relatedId: ev.id,
          recordedHash: ev.result_hash,
        });
      }
    }

    const integrityByExp = new Map((fullLineage?.integrity_checks ?? []).map((ic) => [ic.experiment_id, ic]));

    if (fullLineage?.experiments?.length) {
      for (const exp of fullLineage.experiments) {
        const ic = integrityByExp.get(exp.experiment_id);
        nodes.push({
          id: `experiment-${exp.experiment_id}`,
          kind: 'experiment',
          stage: 'Model Training & Artifact',
          title: exp.model_name,
          subtitle: `${exp.problem_type} · ${exp.status}`,
          status: ic?.integrity_status ?? exp.status,
          timestamp: null,
          relatedId: exp.experiment_id,
          recordedHash: ic?.recorded_hash ?? exp.artifact_hash,
          computedHash: ic?.computed_hash ?? null,
          integrityStatus: ic?.integrity_status,
          extra: {
            ProblemType: exp.problem_type,
            RunStatus: exp.status,
          },
        });
      }
    } else if (lineage?.ml_lineage?.best_model) {
      nodes.push({
        id: `ml-${lineage.ml_lineage.best_model_id || 'best'}`,
        kind: 'experiment',
        stage: 'Model Training & Artifact',
        title: lineage.ml_lineage.best_model,
        subtitle: `Target: ${lineage.ml_lineage.target || 'Unsupervised'}`,
        status: 'completed',
        timestamp: null,
        relatedId: lineage.ml_lineage.best_model_id,
        recordedHash: null,
      });
    }

    return nodes;
  }, [lineage, fullLineage]);

  const selectedNode = useMemo(() => {
    if (!graphNodes.length) return null;
    if (selectedNodeId) {
      return graphNodes.find((n) => n.id === selectedNodeId) ?? graphNodes[0];
    }
    return graphNodes[0];
  }, [graphNodes, selectedNodeId]);

  const kindColor = (kind: LineageNodeKind) => {
    switch (kind) {
      case 'source':
        return 'border-sky-200 bg-sky-50/70 text-sky-800';
      case 'version':
        return 'border-indigo-200 bg-indigo-50/70 text-indigo-800';
      case 'audit':
        return 'border-amber-200 bg-amber-50/70 text-amber-900';
      case 'experiment':
        return 'border-purple-200 bg-purple-50/70 text-purple-900';
      case 'integrity':
        return 'border-emerald-200 bg-emerald-50/70 text-emerald-900';
    }
  };

  const kindIcon = (kind: LineageNodeKind) => {
    switch (kind) {
      case 'source':
        return <Database className="w-4 h-4 text-sky-600 shrink-0" />;
      case 'version':
        return <Layers className="w-4 h-4 text-indigo-600 shrink-0" />;
      case 'audit':
        return <Activity className="w-4 h-4 text-amber-600 shrink-0" />;
      case 'experiment':
        return <Cpu className="w-4 h-4 text-purple-600 shrink-0" />;
      case 'integrity':
        return <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />;
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        data-testid="lineage-drawer-trigger"
        className="flex items-center space-x-2 px-3.5 py-1.5 rounded-xl text-xs font-bold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 shadow-xs transition-all active:scale-95"
      >
        <GitBranch className="w-3.5 h-3.5 text-indigo-600" />
        <span>{buttonLabel}</span>
      </button>

      {open && (
        <div className="fixed inset-0 z-50 overflow-hidden animate-in fade-in duration-200" data-testid="lineage-drawer">
          <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-xs" onClick={() => setOpen(false)} />

          <div className="fixed inset-y-0 right-0 max-w-full flex sm:pl-10">
            <div className="w-screen max-w-2xl bg-white shadow-2xl border-l border-slate-100 flex flex-col">
              {/* Header */}
              <div className="p-5 sm:p-6 border-b border-slate-100 flex items-center justify-between bg-slate-50/70 gap-3">
                <div className="min-w-0">
                  <h3 className="text-base sm:text-lg font-black text-slate-900 flex items-center gap-2">
                    <GitBranch className="w-5 h-5 text-indigo-600 shrink-0" />
                    <span className="truncate">Data Lineage & Audit Trail</span>
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5 truncate">
                    Interactive dataset-to-model graph, SHA-256 integrity checks & reproducible recipe
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close lineage drawer"
                  className="p-2 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors shrink-0"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {/* View Tabs */}
              <div className="px-5 sm:px-6 pt-3 pb-0 border-b border-slate-100 flex items-center justify-between gap-3 bg-white">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveTab('graph')}
                    className={`px-3 py-2 text-xs font-bold border-b-2 transition-colors ${
                      activeTab === 'graph'
                        ? 'border-indigo-600 text-indigo-700'
                        : 'border-transparent text-slate-500 hover:text-slate-800'
                    }`}
                  >
                    Lineage Graph ({graphNodes.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('details')}
                    className={`px-3 py-2 text-xs font-bold border-b-2 transition-colors ${
                      activeTab === 'details'
                        ? 'border-indigo-600 text-indigo-700'
                        : 'border-transparent text-slate-500 hover:text-slate-800'
                    }`}
                  >
                    Audit & Integrity
                  </button>
                </div>
                {lineage?.can_undo_cleaning && (
                  <button
                    type="button"
                    onClick={handleUndo}
                    disabled={undoBusy}
                    className="mb-1.5 inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 text-[11px] font-bold transition-colors disabled:opacity-50"
                  >
                    <RotateCcw className="w-3 h-3" />
                    <span>{undoBusy ? 'Reverting...' : 'Undo Last Cleaning'}</span>
                  </button>
                )}
              </div>

              {/* Body */}
              <div className="flex-1 overflow-y-auto p-5 sm:p-6 space-y-5">
                {error && (
                  <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
                    {error}
                  </div>
                )}

                {loading ? (
                  <div className="flex flex-col items-center justify-center py-16">
                    <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-3" />
                    <p className="text-xs font-bold text-slate-400 uppercase tracking-wider">Loading Lineage...</p>
                  </div>
                ) : graphNodes.length === 0 ? (
                  <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/70 p-8 text-center space-y-2">
                    <GitBranch className="w-7 h-7 text-slate-300 mx-auto" />
                    <p className="text-sm font-bold text-slate-700">No lineage records available yet</p>
                    <p className="text-xs text-slate-500">
                      Upload a dataset, run cleaning or analysis agents, or train a model to record verifiable lineage nodes.
                    </p>
                  </div>
                ) : activeTab === 'graph' ? (
                  <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
                    {/* Interactive Node Graph */}
                    <div className="md:col-span-3 space-y-2">
                      <div className="text-[11px] font-black uppercase tracking-wider text-slate-400 mb-2">
                        Recorded Execution Graph
                      </div>
                      {graphNodes.map((node, idx) => {
                        const isSelected = selectedNode?.id === node.id;
                        return (
                          <React.Fragment key={node.id}>
                            <button
                              type="button"
                              onClick={() => setSelectedNodeId(node.id)}
                              data-testid={`lineage-node-${node.kind}`}
                              className={`w-full text-left p-3 rounded-xl border transition-all ${
                                isSelected
                                  ? 'ring-2 ring-indigo-500 border-indigo-400 bg-white shadow-sm'
                                  : 'border-slate-200 bg-white hover:border-indigo-300'
                              }`}
                            >
                              <div className="flex items-start justify-between gap-2">
                                <div className="flex items-start gap-2.5 min-w-0">
                                  <div className={`p-1.5 rounded-lg border ${kindColor(node.kind)}`}>
                                    {kindIcon(node.kind)}
                                  </div>
                                  <div className="min-w-0">
                                    <div className="text-[10px] font-black uppercase tracking-wider text-slate-400">
                                      {node.stage}
                                    </div>
                                    <div className="text-xs font-bold text-slate-900 truncate">{node.title}</div>
                                    <div className="text-[11px] text-slate-500 truncate">{node.subtitle}</div>
                                  </div>
                                </div>
                                <StatusBadge status={node.status} />
                              </div>
                            </button>
                            {idx < graphNodes.length - 1 && (
                              <div className="flex justify-center py-0.5">
                                <ArrowDown className="w-3.5 h-3.5 text-slate-300" />
                              </div>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </div>

                    {/* Selected Node Inspector */}
                    <div className="md:col-span-2">
                      <div className="sticky top-0 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 space-y-3">
                        <div className="text-[11px] font-black uppercase tracking-wider text-slate-400">
                          Node Details
                        </div>
                        {selectedNode ? (
                          <div className="space-y-3 text-xs">
                            <div>
                              <div className="flex items-center gap-2 mb-1">
                                {kindIcon(selectedNode.kind)}
                                <span className="font-black text-slate-900 break-words">{selectedNode.title}</span>
                              </div>
                              <StatusBadge status={selectedNode.status} />
                            </div>

                            <div className="space-y-1.5 pt-2 border-t border-slate-200/80">
                              <div className="flex items-center gap-1.5 text-slate-600">
                                <Clock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                                <span className="font-semibold">Timestamp:</span>
                              </div>
                              <div className="font-mono text-[11px] text-slate-700 break-all">
                                {formatTimestamp(selectedNode.timestamp)}
                              </div>
                            </div>

                            {selectedNode.relatedId && (
                              <div className="space-y-1 pt-2 border-t border-slate-200/80">
                                <div className="font-semibold text-slate-600">Related ID</div>
                                <div className="font-mono text-[11px] text-slate-700 break-all bg-white px-2 py-1 rounded border border-slate-200">
                                  {selectedNode.relatedId}
                                </div>
                              </div>
                            )}

                            {selectedNode.recordedHash && (
                              <div className="space-y-1 pt-2 border-t border-slate-200/80">
                                <div className="font-semibold text-slate-600">Recorded SHA-256</div>
                                <div className="font-mono text-[10px] text-slate-600 break-all bg-white px-2 py-1 rounded border border-slate-200">
                                  {selectedNode.recordedHash}
                                </div>
                              </div>
                            )}

                            {selectedNode.computedHash && (
                              <div className="space-y-1 pt-2 border-t border-slate-200/80">
                                <div className="font-semibold text-slate-600">Computed SHA-256</div>
                                <div className="font-mono text-[10px] text-slate-600 break-all bg-white px-2 py-1 rounded border border-slate-200">
                                  {selectedNode.computedHash}
                                </div>
                              </div>
                            )}

                            {selectedNode.integrityStatus && (
                              <div className="pt-2 border-t border-slate-200/80 flex items-center gap-2">
                                {selectedNode.integrityStatus === 'verified' ? (
                                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                                ) : selectedNode.integrityStatus === 'failed' ? (
                                  <ShieldAlert className="w-4 h-4 text-red-600 shrink-0" />
                                ) : (
                                  <ShieldQuestion className="w-4 h-4 text-amber-600 shrink-0" />
                                )}
                                <span className="font-bold text-slate-700 capitalize">
                                  Integrity: {selectedNode.integrityStatus}
                                </span>
                              </div>
                            )}
                          </div>
                        ) : (
                          <p className="text-xs text-slate-400">Select a node to inspect details.</p>
                        )}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-5">
                    {fullLineage?.integrity_note && (
                      <div className="p-3 rounded-xl bg-indigo-50/70 border border-indigo-100 text-[11px] text-indigo-900">
                        {fullLineage.integrity_note}
                      </div>
                    )}

                    {/* Integrity Verification */}
                    <section className="space-y-2">
                      <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                        <span>Artifact Integrity Verification ({fullLineage?.integrity_checks?.length ?? 0})</span>
                      </h4>
                      <div className="space-y-2">
                        {(fullLineage?.integrity_checks ?? []).map((chk) => (
                          <div key={chk.experiment_id} className="p-3 rounded-xl border border-slate-200 bg-white text-xs space-y-1.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-bold text-slate-900 truncate">{chk.model_name}</span>
                              <StatusBadge status={chk.integrity_status} />
                            </div>
                            <div className="text-[10px] font-mono text-slate-500 break-all">
                              Recorded: {chk.recorded_hash || 'none'}
                            </div>
                            <div className="text-[10px] font-mono text-slate-500 break-all">
                              Computed: {chk.computed_hash || 'unavailable'}
                            </div>
                          </div>
                        ))}
                        {(fullLineage?.integrity_checks?.length ?? 0) === 0 && (
                          <p className="text-xs text-slate-400 italic">No model artifact integrity checks recorded yet.</p>
                        )}
                      </div>
                    </section>

                    {/* Dataset Versions */}
                    <section className="space-y-2">
                      <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                        <Layers className="w-3.5 h-3.5 text-indigo-500" />
                        <span>Dataset Versions ({fullLineage?.dataset_versions?.length ?? lineage?.versions?.length ?? 0})</span>
                      </h4>
                      <div className="space-y-2">
                        {(lineage?.versions ?? []).map((v) => (
                          <div key={v.version_number} className="p-3 rounded-xl border border-slate-200 bg-white space-y-1">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-bold text-slate-900">
                                v{v.version_number} · <span className="text-indigo-700">{v.operation}</span>
                              </span>
                              {v.quality_score !== null && v.quality_score !== undefined && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-bold text-[11px]">
                                  Score: {v.quality_score}
                                </span>
                              )}
                            </div>
                            {v.file_hash && (
                              <div className="text-[10px] font-mono text-slate-400 truncate">
                                sha256: {v.file_hash}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Audit Trail */}
                    <section className="space-y-2">
                      <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                        <Activity className="w-3.5 h-3.5 text-amber-600" />
                        <span>Audit Events ({fullLineage?.audit_events?.length ?? lineage?.audit_trail?.length ?? 0})</span>
                      </h4>
                      <div className="space-y-2">
                        {(fullLineage?.audit_events ?? []).map((log) => (
                          <div key={log.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50/60 text-xs space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-bold text-slate-800">{log.agent} · {log.action}</span>
                              <StatusBadge status={log.status} />
                            </div>
                            <div className="text-[10px] font-mono text-slate-400">
                              {formatTimestamp(log.created_at)}
                            </div>
                          </div>
                        ))}
                      </div>
                    </section>
                  </div>
                )}
              </div>

              {/* Footer: Export Recipe */}
              <div className="p-5 border-t border-slate-100 bg-slate-50/70 grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => handleDownloadRecipe('json')}
                  className="inline-flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-bold text-xs shadow-xs transition-colors"
                >
                  <FileJson className="w-4 h-4 text-indigo-600" />
                  <span>Recipe (.json)</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleDownloadRecipe('py')}
                  className="inline-flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-xs shadow-sm transition-colors"
                >
                  <FileCode2 className="w-4 h-4" />
                  <span>Pipeline (.py)</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
