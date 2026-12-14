"use client";

import React, { useState } from 'react';
import { GitBranch, RotateCcw, FileCode2, FileJson, ShieldCheck, X, Layers, Cpu } from 'lucide-react';
import { analysisApi, SessionLineageResponse } from '../../lib/api/analysis';

interface LineageAuditDrawerProps {
  sessionId: string;
  onUndoSuccess?: () => void;
  buttonLabel?: string;
}

export function LineageHistoryButton({ sessionId, onUndoSuccess, buttonLabel = 'Lineage & Audit' }: LineageAuditDrawerProps) {
  const [open, setOpen] = useState(false);
  const [lineage, setLineage] = useState<SessionLineageResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);
  const [error, setError] = useState('');

  const fetchLineage = async () => {
    if (!sessionId) return;
    setLoading(true);
    setError('');
    try {
      const data = await analysisApi.getSessionLineage(sessionId);
      setLineage(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to load lineage.');
    } finally {
      setLoading(false);
    }
  };

  const handleOpen = () => {
    setOpen(true);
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

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        className="flex items-center space-x-2 px-3.5 py-1.5 rounded-xl text-xs font-bold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 shadow-xs transition-all active:scale-95"
      >
        <GitBranch className="w-3.5 h-3.5 text-indigo-600" />
        <span>{buttonLabel}</span>
      </button>

      {open && (
        <div className="fixed inset-0 z-50 overflow-hidden animate-in fade-in duration-200">
          <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-xs" onClick={() => setOpen(false)} />

          <div className="fixed inset-y-0 right-0 max-w-full flex pl-10">
            <div className="w-screen max-w-lg bg-white shadow-2xl border-l border-slate-100 flex flex-col">
              {/* Header */}
              <div className="p-6 border-b border-slate-100 flex items-center justify-between bg-slate-50/70">
                <div>
                  <h3 className="text-lg font-black text-slate-900 flex items-center gap-2">
                    <GitBranch className="w-5 h-5 text-indigo-600" />
                    <span>Data Lineage & Audit Trail</span>
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Version snapshots, SHA-256 checksums, ML lineage & reproducible recipe
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="p-2 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {/* Body */}
              <div className="flex-1 overflow-y-auto p-6 space-y-6">
                {error && (
                  <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
                    {error}
                  </div>
                )}

                {loading || !lineage ? (
                  <div className="flex flex-col items-center justify-center py-16">
                    <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-3" />
                    <p className="text-xs font-bold text-slate-400 uppercase tracking-wider">Loading Lineage...</p>
                  </div>
                ) : (
                  <>
                    {/* Sources */}
                    <section className="space-y-2">
                      <h4 className="text-xs font-black uppercase tracking-wider text-slate-400">Source Datasets</h4>
                      <div className="space-y-2">
                        {lineage.sources.map((src) => (
                          <div key={src.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50/50 flex items-center justify-between text-xs">
                            <span className="font-bold text-slate-800 truncate">{src.filename}</span>
                            <span className="text-slate-500 font-mono shrink-0">{(src.file_size_bytes / 1024).toFixed(1)} KB</span>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Dataset Versions + Undo */}
                    <section className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                          <Layers className="w-3.5 h-3.5 text-indigo-500" />
                          <span>Dataset Versions ({lineage.versions.length})</span>
                        </h4>
                        {lineage.can_undo_cleaning && (
                          <button
                            type="button"
                            onClick={handleUndo}
                            disabled={undoBusy}
                            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 text-[11px] font-bold transition-colors disabled:opacity-50"
                          >
                            <RotateCcw className="w-3 h-3" />
                            <span>{undoBusy ? 'Reverting...' : 'Undo Last Cleaning'}</span>
                          </button>
                        )}
                      </div>
                      <div className="space-y-2">
                        {lineage.versions.map((v) => (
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
                        {lineage.versions.length === 0 && (
                          <p className="text-xs text-slate-400 italic">No transformation versions recorded yet.</p>
                        )}
                      </div>
                    </section>

                    {/* ML Model Lineage */}
                    {lineage.ml_lineage?.best_model && (
                      <section className="space-y-2">
                        <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                          <Cpu className="w-3.5 h-3.5 text-purple-500" />
                          <span>ML Artifact Binding</span>
                        </h4>
                        <div className="p-3.5 rounded-xl border border-indigo-100 bg-indigo-50/40 text-xs space-y-1.5">
                          <div className="flex items-center justify-between">
                            <span className="font-bold text-indigo-950">{lineage.ml_lineage.best_model}</span>
                            {lineage.ml_lineage.retrain_triggered && (
                              <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 text-[10px] font-bold">
                                Auto-Retrained
                              </span>
                            )}
                          </div>
                          <div className="text-slate-600">
                            Target: <span className="font-mono font-semibold">{lineage.ml_lineage.target || 'Unsupervised'}</span>
                            {lineage.ml_lineage.best_cv_score !== null && (
                              <> · CV Score: <span className="font-mono font-bold text-indigo-700">{Number(lineage.ml_lineage.best_cv_score).toFixed(4)}</span></>
                            )}
                          </div>
                        </div>
                      </section>
                    )}

                    {/* Audit Trail */}
                    <section className="space-y-2">
                      <h4 className="text-xs font-black uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                        <span>Audit Events ({lineage.audit_trail.length})</span>
                      </h4>
                      <div className="space-y-2">
                        {lineage.audit_trail.map((log) => (
                          <div key={log.id} className="p-3 rounded-xl border border-slate-100 bg-slate-50/60 text-xs space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="font-bold text-slate-800">{log.agent_name} · {log.action}</span>
                              <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold ${
                                log.status === 'completed' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800'
                              }`}>
                                {log.status}
                              </span>
                            </div>
                            {log.result_hash && (
                              <div className="text-[10px] font-mono text-slate-400 truncate">
                                digest: {log.result_hash}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </section>
                  </>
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
