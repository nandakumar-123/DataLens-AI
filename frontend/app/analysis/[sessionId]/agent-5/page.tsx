"use client";

import { useState, use, useEffect } from "react";
import { useRouter } from "next/navigation";
import { analysisApi } from "../../../../lib/api/analysis";
import ReactMarkdown from "react-markdown";
import {
  ResponsiveContainer, BarChart, Bar, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, Legend
} from "recharts";

export default function Agent5Page({ params }: { params: Promise<{ sessionId: string }> }) {
  const router = useRouter();
  const { sessionId } = use(params);

  const [question, setQuestion] = useState("");
  const [chatLog, setChatLog] = useState<{role: string, content: string}[]>([]);
  const [isAsking, setIsAsking] = useState(false);

  // Interactive Cohort Filter & Forecast State
  const [exploreData, setExploreData] = useState<any>(null);
  const [filterCol, setFilterCol] = useState("");
  const [filterVal, setFilterVal] = useState("");
  const [forecastDateCol, setForecastDateCol] = useState("");
  const [forecastMetricCol, setForecastMetricCol] = useState("");
  const [forecastHorizon, setForecastHorizon] = useState(12);
  const [forecastData, setForecastData] = useState<any>(null);
  const [isForecasting, setIsForecasting] = useState(false);
  const [forecastError, setForecastError] = useState("");

  useEffect(() => {
    let mounted = true;
    analysisApi.getAgent5Explore(sessionId)
      .then((res) => {
        if (!mounted) return;
        setExploreData(res);
        if (res.date_columns?.length) setForecastDateCol(res.date_columns[0]);
        if (res.numeric_columns?.length) setForecastMetricCol(res.numeric_columns[0]);
      })
      .catch(() => {});
    return () => { mounted = false; };
  }, [sessionId]);

  const applyFilter = async (col: string, val: string) => {
    setFilterCol(col);
    setFilterVal(val);
    try {
      const res = await analysisApi.getAgent5Explore(sessionId, col || undefined, val || undefined);
      setExploreData(res);
    } catch {
      // Ignore transient filter errors
    }
  };

  const handleForecast = async () => {
    setIsForecasting(true);
    setForecastError("");
    try {
      const res = await analysisApi.runAgent5Forecast(sessionId, {
        date_column: forecastDateCol || undefined,
        metric_column: forecastMetricCol || undefined,
        horizon: forecastHorizon,
      });
      setForecastData(res);
    } catch (err: any) {
      setForecastError(err.message || "Unable to generate forecast for this dataset.");
    } finally {
      setIsForecasting(false);
    }
  };

  const askQuestion = async () => {
    if (!question.trim()) return;
    const q = question.trim();
    setQuestion("");
    setChatLog([...chatLog, { role: "user", content: q }]);
    setIsAsking(true);
    
    try {
      const res = await analysisApi.askAgent4(sessionId, q);
      setChatLog(prev => [...prev, { role: "agent", content: res.answer }]);
    } catch (err: any) {
      setChatLog(prev => [...prev, { role: "agent", content: "Error: " + (err.message || "Failed to get answer") }]);
    } finally {
      setIsAsking(false);
    }
  };

  return (
    <div className="min-h-screen bg-white text-gray-900 p-6 pb-28">
      {/* Header */}
      <div className="max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-8 pb-4 border-b border-gray-200">
          <div>
            <h1 className="text-3xl font-bold text-gray-900">
              DATA EXPLORATION
            </h1>
            <p className="text-gray-500 text-sm mt-1">Agent 5 Q&A & Interactive Dataset Insights</p>
          </div>
          <div className="flex items-center space-x-2 text-xs font-mono text-gray-400">
            <span className="text-emerald-600 font-medium">Agent 1 ✓</span>
            <span>→</span>
            <span className="text-emerald-600 font-medium">Agent 2 ✓</span>
            <span>→</span>
            <span className="text-emerald-600 font-medium">Agent 3 ✓</span>
            <span>→</span>
            <span className="text-emerald-600 font-medium">Agent 4 ✓</span>
            <span>→</span>
            <span className="text-blue-600 font-bold bg-blue-50 px-2.5 py-1 rounded border border-blue-200">Agent 5 ●</span>
            <span>→</span>
            <span className="text-gray-400">Agent 6</span>
          </div>
        </div>

        {/* Interactive Cohort Filter & KPI Explorer */}
        {exploreData && (
          <div className="bg-white border border-slate-200 rounded-2xl p-6 mb-8 shadow-sm space-y-6">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-100 pb-4">
              <div>
                <h2 className="text-lg font-bold text-slate-900">Interactive Cohort Filter & KPI Explorer</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Slice your dataset by category to dynamically recalculate KPIs and segment totals.
                </p>
              </div>
              {exploreData.filters?.length > 0 && (
                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    value={filterCol}
                    onChange={(e) => {
                      const nextCol = e.target.value;
                      setFilterCol(nextCol);
                      setFilterVal("");
                      if (!nextCol) applyFilter("", "");
                    }}
                    className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700"
                  >
                    <option value="">All Segments (No Filter)</option>
                    {exploreData.filters.map((f: any) => (
                      <option key={f.column} value={f.column}>{f.column}</option>
                    ))}
                  </select>
                  {filterCol && (
                    <select
                      value={filterVal}
                      onChange={(e) => applyFilter(filterCol, e.target.value)}
                      className="px-3 py-2 rounded-xl border border-indigo-200 bg-indigo-50 text-xs font-semibold text-indigo-800"
                    >
                      <option value="">Select {filterCol}...</option>
                      {(exploreData.filters.find((f: any) => f.column === filterCol)?.values || []).map((v: string) => (
                        <option key={v} value={v}>{v}</option>
                      ))}
                    </select>
                  )}
                  {filterVal && (
                    <button
                      type="button"
                      onClick={() => applyFilter("", "")}
                      className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold"
                    >
                      Reset
                    </button>
                  )}
                </div>
              )}
            </div>

            {exploreData.kpis?.length > 0 && (
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
                {exploreData.kpis.map((kpi: any, idx: number) => (
                  <div key={idx} className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{kpi.name}</p>
                    <p className="text-lg font-black text-indigo-700 mt-1">{kpi.value}</p>
                  </div>
                ))}
              </div>
            )}

            {exploreData.chart?.data?.length > 0 && (
              <div className="h-56 w-full pt-2">
                <p className="text-xs font-bold text-slate-500 mb-2">{exploreData.chart.title}</p>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={exploreData.chart.data}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                    <XAxis dataKey={exploreData.chart.x_axis} tick={{ fontSize: 11, fill: "#64748b" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                    <Tooltip />
                    <Bar dataKey={exploreData.chart.y_axis} fill="#4f46e5" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        )}

        {/* Automated Time-Series Forecasting */}
        {exploreData?.date_columns?.length > 0 && (
          <div className="bg-white border border-slate-200 rounded-2xl p-6 mb-8 shadow-sm space-y-5">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-100 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-bold text-slate-900">Automated Time-Series Forecast</h2>
                  <span className="px-2.5 py-0.5 text-[10px] font-black uppercase rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                    Trend + 95% CI
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  Project future periods from your chronological data with confidence bounds.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <select
                  value={forecastDateCol}
                  onChange={(e) => setForecastDateCol(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700"
                >
                  {exploreData.date_columns.map((c: string) => (
                    <option key={c} value={c}>Date: {c}</option>
                  ))}
                </select>
                <select
                  value={forecastMetricCol}
                  onChange={(e) => setForecastMetricCol(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700"
                >
                  {(exploreData.numeric_columns || []).map((c: string) => (
                    <option key={c} value={c}>Metric: {c}</option>
                  ))}
                </select>
                <select
                  value={forecastHorizon}
                  onChange={(e) => setForecastHorizon(Number(e.target.value))}
                  className="px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700"
                >
                  <option value={6}>+6 Periods</option>
                  <option value={12}>+12 Periods</option>
                  <option value={24}>+24 Periods</option>
                </select>
                <button
                  type="button"
                  onClick={handleForecast}
                  disabled={isForecasting}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white text-xs font-bold shadow-xs disabled:opacity-50"
                >
                  {isForecasting ? "Forecasting..." : "Generate Forecast"}
                </button>
              </div>
            </div>

            {forecastError && (
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-medium">
                {forecastError}
              </div>
            )}

            {forecastData?.points?.length > 0 && (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={forecastData.points}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="period" tick={{ fontSize: 10, fill: "#64748b" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                    <Tooltip />
                    <Legend />
                    <Area type="monotone" dataKey="actual" name="Historical Actual" stroke="#4f46e5" fill="#e0e7ff" strokeWidth={2.5} />
                    <Area type="monotone" dataKey="forecast" name="Forecast" stroke="#10b981" fill="#d1fae5" strokeWidth={2.5} strokeDasharray="5 5" />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        )}

        {/* Chat / Q&A */}
        <div className="bg-white border border-gray-200 rounded-2xl overflow-hidden mb-16 shadow-sm">
          <div className="p-6 bg-gray-50 border-b border-gray-200">
            <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
              <span>✨</span> Ask DataLens AI
            </h2>
            <p className="text-sm text-gray-600 mt-1">
              Ask natural language questions about patterns, statistics, outliers, or distributions in your dataset.
            </p>
          </div>
          
          <div className="p-6 space-y-6 min-h-[400px] max-h-[600px] overflow-y-auto bg-white">
            {chatLog.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center space-y-4 py-12">
                <div className="text-5xl">🤖</div>
                <div className="text-gray-700 font-semibold text-lg">No questions asked yet</div>
                <div className="text-sm text-gray-500 max-w-md">
                  Try asking things like:
                </div>
                <div className="flex flex-col sm:flex-row gap-3 max-w-2xl">
                  <button 
                    onClick={() => setQuestion("Which variable has the highest variance?")}
                    className="p-3 text-xs text-left bg-blue-50/70 border border-blue-200 text-blue-800 rounded-xl hover:bg-blue-100/70 transition"
                  >
                    💬 "Which variable has the highest variance?"
                  </button>
                  <button 
                    onClick={() => setQuestion("Are there any strong correlations that might cause data leakage?")}
                    className="p-3 text-xs text-left bg-blue-50/70 border border-blue-200 text-blue-800 rounded-xl hover:bg-blue-100/70 transition"
                  >
                    💬 "Are there any strong correlations that might cause data leakage?"
                  </button>
                </div>
              </div>
            ) : (
              chatLog.map((msg, i) => (
                <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                  <div className={`max-w-[85%] rounded-2xl px-5 py-3.5 text-sm ${
                    msg.role === 'user' 
                      ? 'bg-blue-600 text-white shadow-sm' 
                      : 'bg-gray-50 border border-gray-200 text-gray-800 shadow-sm prose prose-sm max-w-none'
                  }`}>
                    {msg.role === 'user' ? (
                      <div className="whitespace-pre-wrap font-medium">{msg.content}</div>
                    ) : (
                      <ReactMarkdown>{msg.content}</ReactMarkdown>
                    )}
                  </div>
                </div>
              ))
            )}
            
            {isAsking && (
              <div className="flex justify-start">
                <div className="bg-gray-100 border border-gray-200 text-gray-600 rounded-2xl px-5 py-3 text-sm animate-pulse flex items-center gap-2">
                  <div className="w-2 h-2 rounded-full bg-blue-600 animate-ping"></div>
                  Thinking & analyzing data...
                </div>
              </div>
            )}
          </div>

          <div className="p-4 border-t border-gray-200 bg-gray-50/50">
            <div className="flex gap-3">
              <input 
                type="text" 
                value={question}
                onChange={e => setQuestion(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && askQuestion()}
                placeholder="Ask a question about the dataset..."
                className="flex-1 bg-white border border-gray-300 rounded-xl px-5 py-3 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition shadow-sm"
                disabled={isAsking}
              />
              <button 
                onClick={askQuestion}
                disabled={isAsking || !question.trim()}
                className="bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-6 py-3 rounded-xl text-sm font-semibold transition shadow hover:shadow-md flex items-center justify-center"
              >
                Send Message
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Navigation Footer */}
      <div className="fixed bottom-0 left-0 right-0 bg-white border-t border-gray-200 p-4 z-50 shadow-md">
        <div className="max-w-7xl mx-auto flex justify-between items-center">
          <button 
            onClick={() => router.push(`/analysis/${sessionId}/agent-4`)}
            className="px-5 py-2.5 text-sm font-semibold text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg transition-colors"
          >
            ← Back to Agent 4 (Statistics)
          </button>
          
          <div className="flex flex-col items-center">
            <span className="text-xs text-gray-500 font-semibold tracking-wide mb-1">✓ AGENT 5 EXPLORATION</span>
            <div className="flex space-x-4 text-[11px] font-medium text-gray-500">
              <span className="text-blue-600 font-bold">Q&A Active</span>
            </div>
          </div>

          <button 
            onClick={() => router.push(`/analysis/${sessionId}/agent-6`)}
            className="px-6 py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-bold transition shadow-md hover:shadow-lg transform hover:-translate-y-0.5"
          >
            Yes, Continue to ML →
          </button>
        </div>
      </div>
    </div>
  );
}
