"use client";

import React, { useState } from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  Database,
  GitBranch,
  LineChart as LineChartIcon,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
} from 'recharts';

type TabId = 'workspace' | 'stats' | 'ml' | 'forecast' | 'shap' | 'experiments' | 'whatif';

const TABS: { id: TabId; label: string; shortLabel: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'workspace', label: 'Data Health', shortLabel: 'Data', icon: Database },
  { id: 'stats', label: 'Statistics', shortLabel: 'Stats', icon: BarChart3 },
  { id: 'ml', label: 'ML & Errors', shortLabel: 'ML', icon: Cpu },
  { id: 'forecast', label: 'Forecast', shortLabel: 'Forecast', icon: TrendingUp },
  { id: 'shap', label: 'SHAP XAI', shortLabel: 'XAI', icon: ShieldCheck },
  { id: 'experiments', label: 'Experiments', shortLabel: 'Models', icon: GitBranch },
  { id: 'whatif', label: 'What-If', shortLabel: 'What-If', icon: SlidersHorizontal },
];

const FORECAST_DATA = [
  { period: 'Jan', actual: 42, forecast: null, band: null },
  { period: 'Feb', actual: 47, forecast: null, band: null },
  { period: 'Mar', actual: 45, forecast: null, band: null },
  { period: 'Apr', actual: 54, forecast: null, band: null },
  { period: 'May', actual: 59, forecast: 58, band: [54, 62] },
  { period: 'Jun', actual: 64, forecast: 63, band: [58, 68] },
  { period: 'Jul', actual: null, forecast: 69, band: [63, 75] },
  { period: 'Aug', actual: null, forecast: 74, band: [67, 81] },
  { period: 'Sep', actual: null, forecast: 79, band: [70, 88] },
];

const QUALITY_DIMS = [
  { label: 'Completeness', score: 98 },
  { label: 'Uniqueness', score: 99 },
  { label: 'Validity', score: 96 },
  { label: 'Consistency', score: 94 },
  { label: 'ML Readiness', score: 95 },
];

const STAT_TESTS = [
  { pair: 'tenure_months vs churn', test: 'Welch T-Test', rawP: '0.0002', adjP: '0.0006', effect: 'd = 0.78', sig: true },
  { pair: 'plan_tier vs churn', test: 'Chi-Square', rawP: '0.0041', adjP: '0.0082', effect: 'V = 0.34', sig: true },
  { pair: 'region vs spend', test: 'One-Way ANOVA', rawP: '0.0390', adjP: '0.0610', effect: 'eta² = 0.04', sig: false },
];

const SHAP_DRIVERS = [
  { feature: 'tenure_months = 4', impact: 0.24, positive: true },
  { feature: 'support_tickets = 5', impact: 0.19, positive: true },
  { feature: 'contract = Month-to-Month', impact: 0.15, positive: true },
  { feature: 'autopay_enabled = Yes', impact: -0.14, positive: false },
  { feature: 'monthly_spend = $48', impact: -0.09, positive: false },
];

const EXPERIMENTS = [
  { name: 'HistGB + Ensemble', version: 'v3 · Raw+Eng', cv: '93.8%', gap: '+0.4%', time: '4.1s', stage: 'Champion' },
  { name: 'Random Forest', version: 'v2 · Raw', cv: '91.0%', gap: '+1.5%', time: '2.8s', stage: 'Challenger' },
  { name: 'Logistic Regression', version: 'v1 · Baseline', cv: '84.2%', gap: '+0.4%', time: '0.4s', stage: 'Archived' },
];

export default function ProductShowcase() {
  const [activeTab, setActiveTab] = useState<TabId>('ml');
  const [tenure, setTenure] = useState(14);
  const [tickets, setTickets] = useState(2);
  const [spend, setSpend] = useState(95);

  const baselineProb = 38.0;
  const scenarioProb = Math.max(
    4.0,
    Math.min(96.0, Number((baselineProb + (18 - tenure) * 1.45 + (tickets - 2) * 7.2 + (spend - 95) * 0.09).toFixed(1)))
  );
  const delta = Number((scenarioProb - baselineProb).toFixed(1));

  return (
    <section
      id="product-showcase"
      data-scroll-reveal
      data-reveal-dir="scale"
      className="dl-scroll-reveal py-16 sm:py-20 bg-[#FFFFFF] border-b border-[#E5EAF1] scroll-mt-16"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4 mb-8">
          <div className="max-w-2xl">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#EFF6FF] border border-[#BFDBFE] text-[#1D4ED8] text-xs font-semibold uppercase tracking-wider">
              <Sparkles className="w-3.5 h-3.5" />
              Interactive Studio Preview
            </span>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em] mt-3">
              Explore all 7 views in one compact workspace
            </h2>
          </div>
          <p className="text-xs sm:text-sm text-[#667085] max-w-sm">
            Built with real DataLens components and <span className="font-semibold text-[#101828]">illustrative sample data</span>.
          </p>
        </div>

        {/* Scrollable Tab Bar */}
        <div
          role="tablist"
          aria-label="Product showcase views"
          className="flex items-center gap-2 overflow-x-auto no-scrollbar pb-2 mb-5 -mx-4 px-4 sm:mx-0 sm:px-0"
        >
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => setActiveTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs sm:text-sm font-semibold whitespace-nowrap border transition-all min-h-[40px] shrink-0 ${
                  active
                    ? 'bg-[#2563EB] text-white border-[#2563EB] shadow-sm shadow-[#2563EB]/25'
                    : 'bg-[#F7F9FC] text-[#667085] border-[#E5EAF1] hover:text-[#101828] hover:border-[#CBD5E1]'
                }`}
              >
                <Icon className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                <span className="hidden sm:inline">{t.label}</span>
                <span className="sm:hidden">{t.shortLabel}</span>
              </button>
            );
          })}
        </div>

        {/* Active Tab Card */}
        <div key={activeTab} role="tabpanel" className="dl-card p-5 sm:p-7 bg-[#F7F9FC] animate-tab-in">
          {activeTab === 'workspace' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#2563EB]">01 · Data Intelligence Workspace</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">5D data health &amp; cleaning diffs</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Audit Completeness, Uniqueness, Validity, Consistency, and ML Readiness. Preview score deltas before approving cleaning steps, with 1-click Undo snapshots.
                </p>
                <Link href="/analysis" className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#2563EB] hover:text-[#1D4ED8]">
                  Open Workspace <ArrowRight className="w-4 h-4" />
                </Link>
              </div>
              <div className="lg:col-span-7 bg-white rounded-xl border border-[#E5EAF1] p-4 sm:p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <span className="text-xs font-mono text-[#667085]">sample_customers.csv · 12,480 rows × 18 cols</span>
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#F0FDF4] border border-[#BBF7D0] text-[#16A34A] text-xs font-semibold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> 96 / 100
                  </span>
                </div>
                <div className="space-y-3">
                  {QUALITY_DIMS.map((d) => (
                    <div key={d.label} className="grid grid-cols-12 items-center gap-3 text-xs">
                      <span className="col-span-4 sm:col-span-3 font-medium text-[#101828]">{d.label}</span>
                      <div className="col-span-6 sm:col-span-7 h-2 rounded-full bg-[#F1F5F9] overflow-hidden">
                        <div className="h-full rounded-full bg-gradient-to-r from-[#2563EB] to-[#7C3AED]" style={{ width: `${d.score}%` }} />
                      </div>
                      <span className="col-span-2 text-right font-mono font-semibold text-[#101828]">{d.score}%</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {activeTab === 'stats' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#7C3AED]">02 · Statistical Intelligence</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">FDR correction &amp; effect sizes</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Correlation heatmaps, Welch T-Tests, ANOVA, Chi-Square with Fisher exact fallback, Benjamini–Hochberg FDR adjustment, plus Cohen&apos;s d, eta², and Cramér&apos;s V.
                </p>
              </div>
              <div className="lg:col-span-7 bg-white rounded-xl border border-[#E5EAF1] overflow-x-auto">
                <table className="w-full text-left text-xs min-w-[460px]">
                  <thead className="bg-[#F7F9FC] text-[#667085] border-b border-[#E5EAF1]">
                    <tr>
                      <th className="py-2.5 px-3 font-semibold">Feature Pair</th>
                      <th className="py-2.5 px-3 font-semibold">Test</th>
                      <th className="py-2.5 px-3 font-semibold font-mono">p_raw</th>
                      <th className="py-2.5 px-3 font-semibold font-mono">p_adj</th>
                      <th className="py-2.5 px-3 font-semibold">Effect</th>
                      <th className="py-2.5 px-3 font-semibold">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5EAF1] text-[#101828]">
                    {STAT_TESTS.map((t) => (
                      <tr key={t.pair}>
                        <td className="py-2.5 px-3 font-mono text-[11px]">{t.pair}</td>
                        <td className="py-2.5 px-3 text-[#667085]">{t.test}</td>
                        <td className="py-2.5 px-3 font-mono">{t.rawP}</td>
                        <td className="py-2.5 px-3 font-mono font-semibold">{t.adjP}</td>
                        <td className="py-2.5 px-3 font-mono text-[#2563EB]">{t.effect}</td>
                        <td className="py-2.5 px-3">
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${t.sig ? 'bg-[#F0FDF4] text-[#16A34A] border-[#BBF7D0]' : 'bg-[#FEF3C7] text-[#D97706] border-[#FDE68A]'}`}>
                            {t.sig ? 'Significant' : 'FDR Filtered'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeTab === 'ml' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#2563EB]">03 · Machine Learning Studio</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">OOF metrics, matrix &amp; Error Inspector</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  36+ classification, regression, and clustering algorithms with live SSE progress, Brier calibration, optimal threshold tuning, and worst-error row inspection.
                </p>
                <Link href="/benchmarks" className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#2563EB] hover:text-[#1D4ED8]">
                  Open ML Benchmarks <ArrowRight className="w-4 h-4" />
                </Link>
              </div>
              <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="bg-white rounded-xl border border-[#E5EAF1] p-4">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-xs font-bold text-[#101828]">Confusion Matrix</span>
                    <span className="text-[10px] font-mono text-[#667085]">OOF · Sample</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-center text-xs">
                    <div className="rounded-lg p-3 bg-[#EFF6FF] border border-[#BFDBFE]">
                      <div className="text-[10px] text-[#667085]">True Neg</div>
                      <div className="text-lg font-bold font-mono text-[#1D4ED8]">842</div>
                    </div>
                    <div className="rounded-lg p-3 bg-[#FEF2F2] border border-[#FECACA]">
                      <div className="text-[10px] text-[#667085]">False Pos</div>
                      <div className="text-lg font-bold font-mono text-[#DC2626]">28</div>
                    </div>
                    <div className="rounded-lg p-3 bg-[#FEF3C7] border border-[#FDE68A]">
                      <div className="text-[10px] text-[#667085]">False Neg</div>
                      <div className="text-lg font-bold font-mono text-[#D97706]">41</div>
                    </div>
                    <div className="rounded-lg p-3 bg-[#F0FDF4] border border-[#BBF7D0]">
                      <div className="text-[10px] text-[#667085]">True Pos</div>
                      <div className="text-lg font-bold font-mono text-[#16A34A]">319</div>
                    </div>
                  </div>
                </div>
                <div className="bg-white rounded-xl border border-[#E5EAF1] p-4 flex flex-col justify-between">
                  <div>
                    <div className="flex items-center justify-between mb-3">
                      <span className="text-xs font-bold text-[#101828]">Error Analysis Inspector</span>
                      <span className="text-[10px] font-semibold text-[#DC2626] bg-[#FEF2F2] px-2 py-0.5 rounded-full">Top Misses</span>
                    </div>
                    <div className="space-y-2 text-[11px]">
                      <div className="p-2 rounded-lg bg-[#F7F9FC] border border-[#E5EAF1] flex items-center justify-between">
                        <span className="font-mono text-[#101828]">Row #1042</span>
                        <span className="text-[#667085]">Act: 1 · Pred: 0 (0.81)</span>
                      </div>
                      <div className="p-2 rounded-lg bg-[#F7F9FC] border border-[#E5EAF1] flex items-center justify-between">
                        <span className="font-mono text-[#101828]">Row #2387</span>
                        <span className="text-[#667085]">Act: 0 · Pred: 1 (0.76)</span>
                      </div>
                    </div>
                  </div>
                  <div className="mt-3 pt-3 border-t border-[#E5EAF1] flex items-center justify-between text-[11px] font-mono">
                    <span className="text-[#667085]">Brier Score</span>
                    <span className="font-bold text-[#16A34A]">0.064 (Calibrated)</span>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'forecast' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#2563EB]">04 · Predictive Intelligence</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">Forecasts with chronological backtesting</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Agent 5 measures holdout MAE, RMSE, and MAPE before projecting future horizons with confidence bands—avoiding look-ahead leakage.
                </p>
                <div className="flex items-center gap-2 text-xs font-mono">
                  <span className="px-2.5 py-1 rounded-lg bg-white border border-[#E5EAF1] text-[#101828]">RMSE 2.1</span>
                  <span className="px-2.5 py-1 rounded-lg bg-white border border-[#E5EAF1] text-[#16A34A]">R² 0.94</span>
                </div>
              </div>
              <div className="lg:col-span-7 bg-white rounded-xl border border-[#E5EAF1] p-3 h-56 sm:h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={FORECAST_DATA} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E5EAF1" />
                    <XAxis dataKey="period" stroke="#667085" fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis stroke="#667085" fontSize={11} tickLine={false} axisLine={false} domain={[35, 95]} />
                    <Tooltip contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E5EAF1', borderRadius: '10px', fontSize: '12px' }} />
                    <ReferenceLine x="Jun" stroke="#94A3B8" strokeDasharray="4 4" />
                    <Area dataKey="band" fill="#EFF6FF" stroke="none" name="Interval" />
                    <Line type="monotone" dataKey="actual" stroke="#101828" strokeWidth={2.2} dot={{ r: 3 }} name="Actual" />
                    <Line type="monotone" dataKey="forecast" stroke="#2563EB" strokeWidth={2.2} strokeDasharray="5 4" dot={{ r: 3 }} name="Forecast" />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {activeTab === 'shap' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#7C3AED]">05 · Explainable AI (SHAP)</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">Global &amp; local feature drivers</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Inspect exact positive and negative feature contributions explaining each individual model prediction alongside global importance rankings.
                </p>
              </div>
              <div className="lg:col-span-7 bg-white rounded-xl border border-[#E5EAF1] p-4 sm:p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <span className="text-xs font-bold text-[#101828]">Local SHAP Contributions (Sample Row)</span>
                  <span className="text-[11px] font-mono text-[#667085]">Base 0.31 → Pred 0.66</span>
                </div>
                <div className="space-y-3">
                  {SHAP_DRIVERS.map((row) => (
                    <div key={row.feature} className="grid grid-cols-12 items-center gap-3 text-xs">
                      <span className="col-span-5 sm:col-span-4 font-mono text-[11px] text-[#101828] truncate">{row.feature}</span>
                      <div className="col-span-5 sm:col-span-6 h-2.5 rounded-full bg-[#F1F5F9] overflow-hidden">
                        <div className={`h-full rounded-full ${row.positive ? 'bg-[#16A34A]' : 'bg-[#DC2626]'}`} style={{ width: `${Math.abs(row.impact) * 320}%` }} />
                      </div>
                      <span className={`col-span-2 text-right font-mono font-semibold ${row.positive ? 'text-[#16A34A]' : 'text-[#DC2626]'}`}>
                        {row.positive ? '+' : ''}{row.impact.toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {activeTab === 'experiments' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#2563EB]">06 · Model Management</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">Champion / Challenger governance</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Every training and improvement run is auto-recorded with SHA-256 dataset hashes, metrics, and artifact lineage for side-by-side comparison and promotion.
                </p>
              </div>
              <div className="lg:col-span-7 space-y-2.5">
                {EXPERIMENTS.map((exp) => (
                  <div key={exp.name} className="bg-white rounded-xl border border-[#E5EAF1] px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div>
                      <div className="font-bold text-[#101828]">{exp.name}</div>
                      <div className="text-[11px] font-mono text-[#667085]">{exp.version} · {exp.time}</div>
                    </div>
                    <div className="flex items-center gap-4">
                      <div className="text-right font-mono">
                        <div className="font-bold text-[#101828]">{exp.cv}</div>
                        <div className="text-[10px] text-[#667085]">Gap {exp.gap}</div>
                      </div>
                      <span className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
                        exp.stage === 'Champion'
                          ? 'bg-[#F0FDF4] text-[#16A34A] border-[#BBF7D0]'
                          : exp.stage === 'Challenger'
                          ? 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]'
                          : 'bg-[#F7F9FC] text-[#667085] border-[#E5EAF1]'
                      }`}>
                        {exp.stage}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeTab === 'whatif' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
              <div className="lg:col-span-5 space-y-3">
                <span className="text-xs font-semibold text-[#7C3AED]">07 · What-If Simulator</span>
                <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">Compare baseline vs. scenario live</h3>
                <p className="text-sm text-[#667085] leading-relaxed">
                  Adjust feature sliders to preview how risk shifts relative to baseline. Inside Agent 7, scenarios run against your actual trained pipeline.
                </p>
                <p className="text-[11px] text-[#667085] flex items-center gap-1.5">
                  <LineChartIcon className="w-3.5 h-3.5 text-[#2563EB]" />
                  Interactive demo preview only.
                </p>
              </div>
              <div className="lg:col-span-7 space-y-3">
                <div className="bg-white rounded-xl border border-[#E5EAF1] p-4 flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <div className="text-[11px] uppercase font-semibold text-[#667085]">Baseline</div>
                    <div className="text-2xl font-extrabold font-mono text-[#101828]">{baselineProb.toFixed(1)}%</div>
                  </div>
                  <span className={`px-2.5 py-1 rounded-full text-xs font-bold font-mono ${delta <= 0 ? 'bg-[#F0FDF4] text-[#16A34A]' : 'bg-[#FEF2F2] text-[#DC2626]'}`}>
                    {delta > 0 ? '+' : ''}{delta.toFixed(1)} pts
                  </span>
                  <div className="text-right">
                    <div className="text-[11px] uppercase font-semibold text-[#2563EB]">Scenario Risk</div>
                    <div className="text-2xl font-extrabold font-mono text-[#2563EB]">{scenarioProb.toFixed(1)}%</div>
                  </div>
                </div>
                <div className="bg-white rounded-xl border border-[#E5EAF1] p-4 space-y-3 text-xs font-semibold text-[#101828]">
                  <div>
                    <div className="flex justify-between mb-1">
                      <span className="text-[#667085]">Account Tenure</span>
                      <span className="font-mono">{tenure} months</span>
                    </div>
                    <input type="range" min={1} max={48} value={tenure} onChange={(e) => setTenure(Number(e.target.value))} aria-label="Account Tenure in months" className="w-full accent-[#2563EB]" />
                  </div>
                  <div>
                    <div className="flex justify-between mb-1">
                      <span className="text-[#667085]">Support Tickets (90d)</span>
                      <span className="font-mono">{tickets}</span>
                    </div>
                    <input type="range" min={0} max={10} value={tickets} onChange={(e) => setTickets(Number(e.target.value))} aria-label="Support Tickets in 90 days" className="w-full accent-[#7C3AED]" />
                  </div>
                  <div>
                    <div className="flex justify-between mb-1">
                      <span className="text-[#667085]">Monthly Spend</span>
                      <span className="font-mono">${spend}</span>
                    </div>
                    <input type="range" min={20} max={300} step={5} value={spend} onChange={(e) => setSpend(Number(e.target.value))} aria-label="Monthly Spend in USD" className="w-full accent-[#2563EB]" />
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
