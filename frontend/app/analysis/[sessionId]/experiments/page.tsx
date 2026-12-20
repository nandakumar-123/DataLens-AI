'use client';

import React, { useEffect, useState, use } from 'react';
import Link from 'next/link';
import { fetchApi } from '../../../../lib/api/client';

export default function ExperimentsPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = use(params);
  const [runs, setRuns] = useState<any[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [comparison, setComparison] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const data = await fetchApi<any[]>(`/analysis/${sessionId}/experiments`, { method: 'GET' });
        setRuns(data || []);
      } catch (err: any) {
        setError(err.message || 'Failed to load experiments');
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [sessionId]);

  const handleCompare = async () => {
    if (selectedIds.size < 2) return;
    try {
      const ids = Array.from(selectedIds).join(',');
      const res = await fetchApi<any>(`/analysis/${sessionId}/experiments/compare?ids=${encodeURIComponent(ids)}`, { method: 'GET' });
      setComparison(res);
    } catch (err: any) {
      setError(err.message || 'Comparison failed');
    }
  };

  const toggleId = (id: string) => {
    const next = new Set(selectedIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelectedIds(next);
  };

  const handlePromote = async (experimentId: string, stage: 'champion' | 'challenger' | 'archived') => {
    try {
      setError(null);
      await fetchApi<any>(`/analysis/${sessionId}/experiments/${experimentId}/promote`, {
        method: 'POST',
        body: JSON.stringify({ stage }),
      });
      const data = await fetchApi<any[]>(`/analysis/${sessionId}/experiments`, { method: 'GET' });
      setRuns(data || []);
    } catch (err: any) {
      setError(err.message || 'Promotion failed');
    }
  };

  const statusBadgeClass = (status: string) => {
    const s = (status || '').toLowerCase();
    if (s === 'champion') return 'bg-emerald-100 text-emerald-800 border border-emerald-200';
    if (s === 'challenger') return 'bg-indigo-100 text-indigo-800 border border-indigo-200';
    if (s === 'archived') return 'bg-slate-100 text-slate-500 border border-slate-200';
    return 'bg-sky-50 text-sky-700 border border-sky-200';
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 p-6 md:p-10">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-slate-200 shadow-xs">
          <div>
            <h1 className="text-2xl font-black text-slate-900">Experiment Tracking</h1>
            <p className="text-xs text-slate-500 mt-1">Track, inspect, and compare machine learning training runs for session {sessionId.slice(0, 8)}...</p>
          </div>
          <div className="flex items-center gap-2.5">
            <Link href={`/analysis/${sessionId}/agent-7`} className="px-4 py-2 rounded-xl text-xs font-bold border border-slate-200 bg-white hover:bg-slate-50">
              ← Back to Agent 7
            </Link>
            <button
              type="button"
              onClick={handleCompare}
              disabled={selectedIds.size < 2}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white disabled:opacity-40"
            >
              Compare Experiments ({selectedIds.size})
            </button>
          </div>
        </div>

        {error && <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-semibold">{error}</div>}

        {comparison && (
          <div className="bg-white p-5 rounded-2xl border border-indigo-200 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-extrabold text-indigo-950">Experiment Comparison</h2>
              {!comparison.comparable && (
                <span className="text-xs font-bold text-amber-700 bg-amber-50 border border-amber-200 px-2.5 py-0.5 rounded-full">
                  {comparison.warning}
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {(comparison.runs || []).map((r: any) => (
                <div key={r.experiment_id} className="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="font-bold text-slate-900">{r.model_name}</div>
                  <div className="font-mono text-[11px] text-slate-500 mt-0.5">Target: {r.target_column} · {r.problem_type}</div>
                  <div className="mt-2 font-mono text-blue-700 font-bold">CV: {JSON.stringify(r.cv_metrics)}</div>
                  <div className="mt-1 font-mono text-[11px] text-slate-600">SHA-256: {String(r.artifact_hash || '').slice(0, 16)}...</div>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
          {loading ? (
            <p className="p-6 text-xs text-slate-500">Loading experiments...</p>
          ) : runs.length === 0 ? (
            <p className="p-6 text-xs text-slate-500">No recorded experiments yet for this session.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-3">Select</th>
                    <th className="px-4 py-3">Model</th>
                    <th className="px-4 py-3">Target</th>
                    <th className="px-4 py-3">CV Score</th>
                    <th className="px-4 py-3">Duration</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Governance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {runs.map((r) => (
                    <tr key={r.experiment_id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <input type="checkbox" checked={selectedIds.has(r.experiment_id)} onChange={() => toggleId(r.experiment_id)} />
                      </td>
                      <td className="px-4 py-3 font-bold text-slate-900">{r.model_name}</td>
                      <td className="px-4 py-3 font-mono">{r.target_column}</td>
                      <td className="px-4 py-3 font-mono text-blue-700 font-bold">{r.cv_metrics?.cv_score ?? '-'}</td>
                      <td className="px-4 py-3 font-mono">{r.training_duration_sec ?? '-'}s</td>
                      <td className="px-4 py-3">
                        <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold capitalize ${statusBadgeClass(r.status)}`}>
                          {r.status === 'champion' ? '★ Champion' : r.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                        {r.status !== 'champion' && (
                          <button
                            type="button"
                            onClick={() => handlePromote(r.experiment_id, 'champion')}
                            className="px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 font-bold text-[11px] transition-colors"
                          >
                            Promote Champion
                          </button>
                        )}
                        {r.status !== 'archived' && (
                          <button
                            type="button"
                            onClick={() => handlePromote(r.experiment_id, 'archived')}
                            className="px-2.5 py-1 rounded-lg bg-slate-50 hover:bg-slate-100 text-slate-600 border border-slate-200 font-bold text-[11px] transition-colors"
                          >
                            Archive
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
