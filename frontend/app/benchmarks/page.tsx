'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { fetchApi } from '../../lib/api/client';

export default function BenchmarksPage() {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedDataset, setSelectedDataset] = useState('iris');
  const [cvFolds, setCvFolds] = useState(5);
  const [randomSeed, setRandomSeed] = useState(42);
  const [testSize, setTestSize] = useState(0.2);
  const [running, setRunning] = useState(false);
  const [history, setHistory] = useState<any[]>([]);
  const [activeRun, setActiveRun] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    try {
      const [ds, hist] = await Promise.all([
        fetchApi<any[]>('/analysis/benchmarks/datasets', { method: 'GET' }),
        fetchApi<any[]>('/analysis/benchmarks/history', { method: 'GET' }),
      ]);
      setDatasets(ds || []);
      setHistory(hist || []);
      if (hist && hist.length > 0 && !activeRun) setActiveRun(hist[0]);
    } catch (err: any) {
      setError(err.message || 'Failed to load benchmarks');
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleRun = async () => {
    setRunning(true);
    setError(null);
    try {
      const rec = await fetchApi<any>('/analysis/benchmarks/run', {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: selectedDataset,
          cv_folds: cvFolds,
          random_seed: randomSeed,
          test_size: testSize,
        }),
        timeoutMs: 0,
      });
      setActiveRun(rec);
      setHistory((prev) => [rec, ...prev]);
    } catch (err: any) {
      setError(err.message || 'Benchmark failed');
    } finally {
      setRunning(false);
    }
  };

  const handleExport = () => {
    const blob = new Blob([JSON.stringify(activeRun || history, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `datalens_benchmark_${activeRun?.benchmark_id || 'history'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 p-6 md:p-10">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-slate-200 shadow-xs">
          <div>
            <h1 className="text-2xl font-black text-slate-900">ML Benchmarking</h1>
            <p className="text-xs text-slate-500 mt-1">
              Evaluate and compare machine learning algorithms using reproducible golden datasets and consistent CV methodology.
            </p>
          </div>
          <div className="flex items-center gap-2.5">
            <Link href="/analysis" className="px-4 py-2 rounded-xl text-xs font-bold border border-slate-200 bg-white hover:bg-slate-50">
              ← Workspace
            </Link>
            <button
              type="button"
              onClick={handleExport}
              disabled={!activeRun && history.length === 0}
              className="px-4 py-2 rounded-xl text-xs font-bold border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40"
            >
              Export Results
            </button>
            <button
              type="button"
              onClick={handleRun}
              disabled={running}
              className="px-5 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-xs disabled:opacity-50"
            >
              {running ? 'Running Benchmark...' : 'Run Benchmark'}
            </button>
          </div>
        </div>

        {error && (
          <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-semibold">{error}</div>
        )}

        {/* Summary Cards */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white p-4 rounded-2xl border border-slate-200">
            <div className="text-[11px] font-bold text-slate-500 uppercase">Total Runs</div>
            <div className="text-2xl font-black text-slate-900 mt-1">{history.length}</div>
          </div>
          <div className="bg-white p-4 rounded-2xl border border-slate-200">
            <div className="text-[11px] font-bold text-slate-500 uppercase">Golden Datasets</div>
            <div className="text-2xl font-black text-blue-600 mt-1">{datasets.length}</div>
          </div>
          <div className="bg-white p-4 rounded-2xl border border-slate-200">
            <div className="text-[11px] font-bold text-slate-500 uppercase">Active Dataset</div>
            <div className="text-lg font-extrabold text-indigo-700 mt-1 uppercase">{activeRun?.dataset || selectedDataset}</div>
          </div>
          <div className="bg-white p-4 rounded-2xl border border-slate-200">
            <div className="text-[11px] font-bold text-slate-500 uppercase">Seed / Folds</div>
            <div className="text-lg font-mono font-bold text-emerald-700 mt-1">
              {activeRun ? `${activeRun.random_seed} / ${activeRun.cv_folds}-fold` : `${randomSeed} / ${cvFolds}-fold`}
            </div>
          </div>
        </div>

        {/* Configuration */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200 grid grid-cols-1 sm:grid-cols-4 gap-4 text-xs">
          <div>
            <label className="font-bold text-slate-700 block mb-1">Golden Dataset</label>
            <select
              value={selectedDataset}
              onChange={(e) => setSelectedDataset(e.target.value)}
              className="w-full px-3 py-2 border border-slate-200 rounded-lg bg-white"
            >
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>{d.name} ({d.rows} rows)</option>
              ))}
            </select>
          </div>
          <div>
            <label className="font-bold text-slate-700 block mb-1">CV Folds</label>
            <input type="number" min={2} max={10} value={cvFolds} onChange={(e) => setCvFolds(Number(e.target.value))} className="w-full px-3 py-2 border border-slate-200 rounded-lg" />
          </div>
          <div>
            <label className="font-bold text-slate-700 block mb-1">Random Seed</label>
            <input type="number" value={randomSeed} onChange={(e) => setRandomSeed(Number(e.target.value))} className="w-full px-3 py-2 border border-slate-200 rounded-lg" />
          </div>
          <div>
            <label className="font-bold text-slate-700 block mb-1">Holdout Split</label>
            <input type="number" step={0.05} min={0.1} max={0.4} value={testSize} onChange={(e) => setTestSize(Number(e.target.value))} className="w-full px-3 py-2 border border-slate-200 rounded-lg" />
          </div>
        </div>

        {/* Active Benchmark Results */}
        {activeRun && (
          <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
            <div className="p-4 border-b border-slate-100 bg-slate-50 flex flex-wrap justify-between items-center gap-2 text-xs">
              <span className="font-extrabold text-slate-900">Benchmark Results — {activeRun.dataset}</span>
              <span className="font-mono text-slate-500">SHA-256: {String(activeRun.dataset_hash || '').slice(0, 16)}...</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-3">Algorithm</th>
                    <th className="px-4 py-3">CV Mean ± Std</th>
                    <th className="px-4 py-3">Test Score</th>
                    <th className="px-4 py-3">Overfit Gap</th>
                    <th className="px-4 py-3">Train (s)</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(activeRun.results || []).map((r: any) => (
                    <tr key={r.algorithm} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-bold text-slate-900">{r.algorithm}</td>
                      <td className="px-4 py-3 font-mono">{r.cv_mean ?? '-'} ± {r.cv_std ?? '-'}</td>
                      <td className="px-4 py-3 font-mono font-bold text-blue-700">{r.test_score ?? '-'}</td>
                      <td className="px-4 py-3 font-mono">{r.overfitting_gap ?? '-'}</td>
                      <td className="px-4 py-3 font-mono">{r.train_duration_sec ?? '-'}s</td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded-full font-bold ${r.status === 'completed' ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'}`}>
                          {r.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
