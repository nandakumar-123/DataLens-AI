"use client";

import React, { useState, useEffect } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { AppLayout, PageContainer } from '../../../../components/layout/AppLayout';
import { AgentWorkflow } from '../../../../components/workflow/AgentWorkflow';
import { AgentDetailPanel } from '../../../../components/workflow/AgentDetailPanel';
import { Button } from '../../../../components/ui/Button';
import { Card, CardContent } from '../../../../components/ui/Card';
import { mockAgents, mockEvents } from '../../../../lib/mock/workflow';
import { analysisApi, Agent2AnalyzeResponse, CleanDecisions, PreviewCleanResponse } from '../../../../lib/api/analysis';

export default function Agent2ExecutionPage() {
  const params = useParams();
  const router = useRouter();
  const sessionId = params.sessionId as string;

  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<Agent2AnalyzeResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState('');
  const [isCleaning, setIsCleaning] = useState(false);
  const [previewResult, setPreviewResult] = useState<PreviewCleanResponse | null>(null);
  const [isPreviewing, setIsPreviewing] = useState(false);

  const [decisions, setDecisions] = useState<CleanDecisions>({
    duplicates: 'keep',
    missing: {},
    outliers: {},
    normalize_text: {},
    coerce_types: {},
  });

  const [agents, setAgents] = useState(
    mockAgents.map((a, idx) => ({
      ...a,
      status: (idx === 0 ? 'completed' : idx === 1 ? 'active' : 'pending') as any,
    }))
  );

  useEffect(() => {
    let mounted = true;
    const loadAnalysis = async () => {
      if (!sessionId) return;
      try {
        const res = await analysisApi.runAgent2Analyze(sessionId);
        if (mounted) {
          if (res.attempts >= 3 || res.score >= 95) {
            router.push(`/analysis/${sessionId}/agent-2/result`);
            return;
          }
          
          setData(res);
          
          // Pre-fill decisions with AI recommendations
          const recs = res.recommendations?.recommendations || {};
          const newDecisions: CleanDecisions = { duplicates: 'keep', missing: {}, outliers: {}, normalize_text: {}, coerce_types: {} };
          
          if (recs.duplicates?.method) {
            newDecisions.duplicates = String(recs.duplicates.method).toLowerCase();
          }
          if (recs.missing) {
            Object.keys(recs.missing).forEach(col => {
              newDecisions.missing[col] = String(recs.missing[col].method).toLowerCase();
            });
          }
          if (recs.outliers) {
            Object.keys(recs.outliers).forEach(col => {
              newDecisions.outliers[col] = String(recs.outliers[col].method).toLowerCase();
            });
          }
          setDecisions(newDecisions);
          setLoading(false);
        }
      } catch (err: any) {
        if (mounted) {
          setErrorMessage(err.message || 'Failed to analyze data quality.');
          setLoading(false);
        }
      }
    };
    loadAnalysis();
    return () => { mounted = false; };
  }, [sessionId]);

  const handleDecisionChange = (type: 'duplicates' | 'missing' | 'outliers', col: string | null, value: string) => {
    if (type === 'duplicates') {
      setDecisions({ ...decisions, duplicates: value });
    } else if (col) {
      setDecisions({
        ...decisions,
        [type]: { ...decisions[type], [col]: value }
      });
    }
  };

  const handlePreview = async () => {
    setIsPreviewing(true);
    setErrorMessage('');
    try {
      const res = await analysisApi.previewAgent2Clean(sessionId, decisions);
      setPreviewResult(res);
    } catch (err: any) {
      setErrorMessage(err.message || 'Preview failed.');
    } finally {
      setIsPreviewing(false);
    }
  };

  const handleClean = async () => {
    setIsCleaning(true);
    setErrorMessage('');
    setPreviewResult(null);
    try {
      const res = await analysisApi.runAgent2Clean(sessionId, decisions);
      if (res.status === 'agent_2_completed') {
        router.push(`/analysis/${sessionId}/agent-2/result`);
      } else {
        // Still needs approval (score < 95)
        // Refresh analysis
        const newAnalysis = await analysisApi.runAgent2Analyze(sessionId);
        setData(newAnalysis);
        window.scrollTo(0, 0);
      }
    } catch (err: any) {
      setErrorMessage(err.message || 'Cleaning failed.');
    } finally {
      setIsCleaning(false);
    }
  };

  if (loading) {
    return (
      <AppLayout>
        <PageContainer>
          <div className="flex flex-col justify-center items-center py-20 space-y-4">
            <svg className="animate-spin h-10 w-10 text-indigo-600" fill="none" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
            </svg>
            <h2 className="text-xl font-bold text-gray-900">Agent 2 is analyzing data quality</h2>
            <ul className="text-sm text-gray-500 space-y-1 text-center">
              <li>Checking missing values</li>
              <li>Detecting duplicates</li>
              <li>Running outlier detection (IQR, Z-score)</li>
            </ul>
          </div>
        </PageContainer>
      </AppLayout>
    );
  }

  const report = data?.report.issues;

  return (
    <AppLayout>
      <div className="bg-white border-b border-gray-200 pt-6 pb-2">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <AgentWorkflow agents={agents} />
        </div>
      </div>

      <PageContainer>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          <div className="lg:col-span-2 space-y-6">
            
            <div className="flex justify-between items-end mb-6">
              <div>
                <h1 className="text-3xl font-bold text-gray-900">Data Quality & Cleaning</h1>
                <div className="mt-2 inline-flex items-center space-x-2 text-green-700 bg-green-50 px-3 py-1 rounded-full border border-green-200">
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                  </svg>
                  <span className="text-sm font-bold uppercase tracking-wider">Analyzing Final Combined Dataset</span>
                </div>
              </div>
              <div className="text-right">
                <span className="text-sm text-gray-500 block">Quality Score</span>
                <span className={`text-3xl font-bold ${data!.score >= 90 ? 'text-green-600' : data!.score >= 70 ? 'text-yellow-600' : 'text-red-600'}`}>
                  {data!.score} <span className="text-sm text-gray-500 font-normal">/ 100</span>
                </span>
                <span className="text-xs text-gray-400 block mt-1">Attempt {data!.attempts + 1} of 3</span>
              </div>
            </div>

            {errorMessage && (
              <div className="p-4 bg-red-50 border border-red-200 text-red-600 text-sm rounded-lg shadow-sm">
                {errorMessage}
              </div>
            )}

            {/* AI Summary */}
            <Card className="bg-indigo-50 border-indigo-100">
              <CardContent className="p-6">
                <h3 className="text-sm font-bold text-indigo-800 uppercase tracking-wider mb-2">AI Recommendation</h3>
                <p className="text-indigo-900">{data?.recommendations?.ai_summary}</p>
              </CardContent>
            </Card>

            {/* 5-Dimension Quality Breakdown */}
            {data?.report?.dimensions && (
              <Card>
                <CardContent className="p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold text-gray-600 uppercase tracking-wider">Data Quality Intelligence Breakdown</h3>
                    {data?.report?.intelligence?.near_duplicate_rows > 0 && (
                      <span className="text-xs font-semibold text-amber-700 bg-amber-50 px-2.5 py-0.5 rounded-full border border-amber-200">
                        +{data.report.intelligence.near_duplicate_rows} near-duplicate rows detected
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                    {Object.entries(data.report.dimensions).map(([dim, val]: [string, any]) => (
                      <div key={dim} className="p-3 rounded-xl bg-gray-50 border border-gray-200/80">
                        <div className="text-[11px] font-bold uppercase text-gray-500">{dim.replace('_', ' ')}</div>
                        <div className={`text-xl font-black mt-0.5 ${Number(val) >= 90 ? 'text-emerald-600' : Number(val) >= 70 ? 'text-amber-600' : 'text-red-600'}`}>
                          {val}%
                        </div>
                        <div className="w-full h-1.5 bg-gray-200 rounded-full mt-1.5 overflow-hidden">
                          <div className={`h-full rounded-full ${Number(val) >= 90 ? 'bg-emerald-500' : Number(val) >= 70 ? 'bg-amber-500' : 'bg-red-500'}`} style={{ width: `${Math.min(100, Math.max(4, Number(val)))}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                  {data?.report?.intelligence?.semantic_types && (
                    <div className="pt-2 flex flex-wrap gap-1.5">
                      {Object.entries(data.report.intelligence.semantic_types).slice(0, 12).map(([col, stype]: [string, any]) => (
                        <span key={col} className="text-[11px] px-2 py-0.5 rounded-md bg-white border border-gray-200 text-gray-700">
                          <span className="font-mono font-semibold">{col}</span>: <span className="text-indigo-600 font-medium">{String(stype)}</span>
                        </span>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Consistency & Semantic Coercion Toggles */}
            {(Object.keys(data?.report?.intelligence?.consistency_issues || {}).length > 0 ||
              Object.keys(data?.report?.intelligence?.validity_issues || {}).some(k => data?.report?.intelligence?.validity_issues?.[k]?.recommended_coercion)) && (
              <Card>
                <CardContent className="p-5 space-y-3">
                  <h3 className="text-sm font-bold text-gray-800">Semantic & Consistency Cleanups (Optional)</h3>
                  {Object.entries(data?.report?.intelligence?.consistency_issues || {}).map(([col, info]: [string, any]) => (
                    <div key={`norm-${col}`} className="flex items-center justify-between text-xs p-3 rounded-lg bg-gray-50 border border-gray-200">
                      <div>
                        <span className="font-mono font-bold text-gray-900">{col}</span>
                        <span className="text-gray-500 ml-2">
                          ({info.raw_variants} variants collapse to {info.normalized_variants} when normalized)
                        </span>
                      </div>
                      <label className="inline-flex items-center gap-2 font-semibold text-indigo-700 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={decisions.normalize_text?.[col] === 'trim_case'}
                          onChange={(e) => setDecisions({
                            ...decisions,
                            normalize_text: { ...(decisions.normalize_text || {}), [col]: e.target.checked ? 'trim_case' : 'keep' },
                          })}
                          className="rounded border-gray-300 text-indigo-600"
                        />
                        <span>Normalize Trim & Case</span>
                      </label>
                    </div>
                  ))}
                  {Object.entries(data?.report?.intelligence?.validity_issues || {})
                    .filter(([, info]: [string, any]) => Boolean(info?.recommended_coercion))
                    .map(([col, info]: [string, any]) => (
                      <div key={`coerce-${col}`} className="flex items-center justify-between text-xs p-3 rounded-lg bg-gray-50 border border-gray-200">
                        <div>
                          <span className="font-mono font-bold text-gray-900">{col}</span>
                          <span className="text-gray-500 ml-2">{info.reason}</span>
                        </div>
                        <label className="inline-flex items-center gap-2 font-semibold text-indigo-700 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={decisions.coerce_types?.[col] === info.recommended_coercion}
                            onChange={(e) => setDecisions({
                              ...decisions,
                              coerce_types: { ...(decisions.coerce_types || {}), [col]: e.target.checked ? info.recommended_coercion : 'keep' },
                            })}
                            className="rounded border-gray-300 text-indigo-600"
                          />
                          <span>Convert to {info.recommended_coercion}</span>
                        </label>
                      </div>
                    ))}
                </CardContent>
              </Card>
            )}

            <div className="space-y-4">
              <h3 className="text-xl font-bold text-gray-900 border-b pb-2">Human Approval Required</h3>
              
              {/* Duplicates */}
              {report?.duplicates > 0 && (
                <Card>
                  <CardContent className="p-6 flex justify-between items-center">
                    <div>
                      <h4 className="font-bold text-gray-900">Duplicate Rows</h4>
                      <p className="text-sm text-gray-500">{report.duplicates} rows detected</p>
                    </div>
                    <div className="flex space-x-2 bg-gray-100 p-1 rounded-lg">
                      <button 
                        className={`px-4 py-2 text-sm rounded-md font-medium transition-colors ${decisions.duplicates === 'keep' ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-900'}`}
                        onClick={() => handleDecisionChange('duplicates', null, 'keep')}
                      >
                        Keep
                      </button>
                      <button 
                        className={`px-4 py-2 text-sm rounded-md font-medium transition-colors ${decisions.duplicates === 'remove' ? 'bg-white shadow text-red-600' : 'text-gray-500 hover:text-red-600'}`}
                        onClick={() => handleDecisionChange('duplicates', null, 'remove')}
                      >
                        Remove
                      </button>
                    </div>
                  </CardContent>
                </Card>
              )}

              {/* Missing Values */}
              {Object.keys(report?.missing || {}).map(col => {
                const aiRec = data?.recommendations?.recommendations?.missing?.[col]?.method?.toLowerCase();
                return (
                <Card key={`missing-${col}`}>
                  <CardContent className="p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div>
                      <h4 className="font-bold text-gray-900">Missing Values in <span className="font-mono bg-gray-100 px-1 rounded">{col}</span></h4>
                      <p className="text-sm text-gray-500">{report.missing[col]} empty cells</p>
                      {data?.recommendations?.recommendations?.missing?.[col]?.reason && (
                        <p className="text-xs text-indigo-600 mt-1 flex items-center">
                          <svg className="w-3 h-3 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
                          AI Reason: {data.recommendations.recommendations.missing[col].reason}
                        </p>
                      )}
                    </div>
                    <select
                      className="border-gray-300 rounded-md shadow-sm focus:border-indigo-500 focus:ring-indigo-500 p-2 border bg-white"
                      value={decisions.missing[col] || 'keep'}
                      onChange={e => handleDecisionChange('missing', col, e.target.value)}
                    >
                      <option value="keep">Do Nothing {aiRec === 'keep' ? '(AI Rec)' : ''}</option>
                      <option value="mean">Impute Mean {aiRec === 'mean' ? '(AI Rec)' : ''}</option>
                      <option value="median">Impute Median {aiRec === 'median' ? '(AI Rec)' : ''}</option>
                      <option value="mode">Impute Mode {aiRec === 'mode' ? '(AI Rec)' : ''}</option>
                      <option value="drop">Drop Rows {aiRec === 'drop' ? '(AI Rec)' : ''}</option>
                    </select>
                  </CardContent>
                </Card>
              )})}

              {/* Outliers */}
              {Object.keys(report?.outliers || {}).map(col => {
                const info = report.outliers[col];
                const aiRec = data?.recommendations?.recommendations?.outliers?.[col]?.method?.toLowerCase();
                return (
                  <Card key={`outlier-${col}`}>
                    <CardContent className="p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
                      <div>
                        <h4 className="font-bold text-gray-900">Outliers in <span className="font-mono bg-gray-100 px-1 rounded">{col}</span></h4>
                        <p className="text-sm text-gray-500">{info.count} detected using {info.method}</p>
                        {data?.recommendations?.recommendations?.outliers?.[col]?.reason && (
                          <p className="text-xs text-indigo-600 mt-1 flex items-center">
                            <svg className="w-3 h-3 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
                            AI Reason: {data.recommendations.recommendations.outliers[col].reason}
                          </p>
                        )}
                      </div>
                      <div className="flex space-x-2 bg-gray-100 p-1 rounded-lg">
                        <button 
                          className={`px-3 py-1.5 text-sm rounded-md font-medium transition-colors ${decisions.outliers[col] === 'keep' || !decisions.outliers[col] ? 'bg-white shadow text-gray-900 border border-gray-200' : 'text-gray-500 hover:text-gray-900'}`}
                          onClick={() => handleDecisionChange('outliers', col, 'keep')}
                        >
                          Keep {aiRec === 'keep' && <span className="text-xs text-indigo-500 ml-1">★</span>}
                        </button>
                        <button 
                          className={`px-3 py-1.5 text-sm rounded-md font-medium transition-colors ${decisions.outliers[col] === 'cap' ? 'bg-white shadow text-indigo-600 border border-indigo-200' : 'text-gray-500 hover:text-indigo-600'}`}
                          onClick={() => handleDecisionChange('outliers', col, 'cap')}
                        >
                          Cap {aiRec === 'cap' && <span className="text-xs text-indigo-500 ml-1">★</span>}
                        </button>
                        <button 
                          className={`px-3 py-1.5 text-sm rounded-md font-medium transition-colors ${decisions.outliers[col] === 'remove' ? 'bg-white shadow text-red-600 border border-red-200' : 'text-gray-500 hover:text-red-600'}`}
                          onClick={() => handleDecisionChange('outliers', col, 'remove')}
                        >
                          Remove {aiRec === 'remove' && <span className="text-xs text-red-500 ml-1">★</span>}
                        </button>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
              
              {!report?.duplicates && Object.keys(report?.missing || {}).length === 0 && Object.keys(report?.outliers || {}).length === 0 && (
                <div className="p-8 text-center text-gray-500">
                  No critical cleaning issues found!
                </div>
              )}
            </div>

            {previewResult && (
              <Card className="border-indigo-200 bg-indigo-50/40">
                <CardContent className="p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h4 className="text-sm font-bold text-indigo-950">Simulated Cleaning Impact Preview</h4>
                    <div className="flex items-center gap-4 text-xs font-semibold">
                      <span>Score: {previewResult.score_before} &rarr; <strong className="text-emerald-700">{previewResult.score_after}</strong> ({previewResult.score_delta >= 0 ? `+${previewResult.score_delta}` : previewResult.score_delta})</span>
                      <span>Rows: {previewResult.rows_before} &rarr; <strong>{previewResult.rows_after}</strong> ({previewResult.rows_removed} removed)</span>
                    </div>
                  </div>
                  {previewResult.sample_changes.length > 0 && (
                    <div className="overflow-x-auto bg-white rounded-lg border border-indigo-100">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-indigo-50/60 text-gray-600 uppercase">
                          <tr>
                            <th className="px-3 py-2">Row #</th>
                            <th className="px-3 py-2">Column</th>
                            <th className="px-3 py-2">Before</th>
                            <th className="px-3 py-2">After</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-100">
                          {previewResult.sample_changes.map((c, idx) => (
                            <tr key={idx}>
                              <td className="px-3 py-1.5 font-mono text-gray-500">{c.row_index}</td>
                              <td className="px-3 py-1.5 font-mono font-semibold text-gray-800">{c.column}</td>
                              <td className="px-3 py-1.5 text-red-600">{c.before ?? 'null'}</td>
                              <td className="px-3 py-1.5 text-emerald-700 font-semibold">{c.after ?? 'null'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            <div className="flex flex-wrap justify-between items-center gap-3 pt-8 border-t border-gray-200">
              <Button variant="ghost" onClick={handlePreview} disabled={isPreviewing || isCleaning}>
                {isPreviewing ? 'Simulating Preview...' : 'Preview Impact Before Apply'}
              </Button>
              <Button variant="primary" onClick={handleClean} disabled={isCleaning}>
                {isCleaning ? 'Applying Cleaning...' : 'Apply Approved Changes &rarr;'}
              </Button>
            </div>
            
          </div>

          <div className="lg:col-span-1">
            <AgentDetailPanel agent={agents[1]} events={[]} sessionId={sessionId} />
          </div>
        </div>
      </PageContainer>
    </AppLayout>
  );
}
