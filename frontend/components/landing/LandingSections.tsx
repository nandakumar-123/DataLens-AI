import React from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  BarChart3,
  Briefcase,
  Cpu,
  Database,
  Factory,
  FileSpreadsheet,
  HeartPulse,
  Landmark,
  Megaphone,
  Microscope,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Truck,
} from 'lucide-react';

const CORE_CAPABILITIES = [
  {
    icon: Database,
    title: 'Data Ingestion & 5D Quality',
    desc: 'CSV, XLSX, JSON, Parquet, TXT, and 11 MCP databases with 5D health scores, diff preview, SLA checks, and Undo.',
    href: '/analysis',
    accent: 'bg-[#EFF6FF] text-[#2563EB]',
  },
  {
    icon: BarChart3,
    title: 'Statistics & Forecasting',
    desc: 'Correlations, FDR-adjusted hypothesis tests, effect sizes, Plotly visuals, and backtested time-series forecasts.',
    href: '/analysis',
    accent: 'bg-[#F5F3FF] text-[#7C3AED]',
  },
  {
    icon: Cpu,
    title: 'AutoML & Error Inspector',
    desc: '36+ classification, regression, and clustering algorithms with live SSE progress, OOF metrics, and residual inspection.',
    href: '/benchmarks',
    accent: 'bg-[#EFF6FF] text-[#1D4ED8]',
  },
  {
    icon: Sparkles,
    title: 'Explainable AI & What-If',
    desc: 'Global rankings, local positive/negative SHAP drivers, and interactive counterfactual scenario simulation.',
    href: '/analysis',
    accent: 'bg-[#F5F3FF] text-[#7C3AED]',
  },
  {
    icon: ShieldCheck,
    title: 'Lineage, Governance & Drift',
    desc: 'SHA-256 dataset versions, experiment tracking, Champion / Challenger promotion, and PSI/KS batch drift alerts.',
    href: '/benchmarks',
    accent: 'bg-[#F0FDF4] text-[#16A34A]',
  },
  {
    icon: FileSpreadsheet,
    title: 'Reports & Notebook Studio',
    desc: 'Export PDF, PPTX, CSV, Markdown, .zip model bundles, and run Python cells inside isolated subprocesses.',
    href: '/analysis',
    accent: 'bg-[#F0FDF4] text-[#16A34A]',
  },
];

const INDUSTRIES = [
  { name: 'Finance', icon: Landmark, useCase: 'Anomaly scans & credit batch drift monitoring.' },
  { name: 'Healthcare', icon: HeartPulse, useCase: 'Cohort tests & calibrated diagnostic models.' },
  { name: 'Retail & E-Commerce', icon: ShoppingBag, useCase: 'Order joins, segments & revenue forecasts.' },
  { name: 'Manufacturing', icon: Factory, useCase: 'Sensor SLAs & defect-driver inspection.' },
  { name: 'Supply Chain', icon: Truck, useCase: 'Backtested lead-time forecasts & shift alerts.' },
  { name: 'Marketing', icon: Megaphone, useCase: 'FDR-tested campaigns & spend What-Ifs.' },
  { name: 'Business Ops', icon: Briefcase, useCase: 'Automated profiling & PPTX/PDF briefings.' },
  { name: 'Research', icon: Microscope, useCase: 'Versioned hashes, effect sizes & notebooks.' },
];

const TECH_STACK = [
  'Next.js 16',
  'React 19',
  'TypeScript',
  'Tailwind CSS v4',
  'FastAPI',
  'Python 3.13',
  'Polars',
  'Pandas',
  'Scikit-learn',
  'LangGraph',
  'SQLite',
  'Recharts',
  'Plotly',
];

export function MainFeaturesSection() {
  return (
    <section
      id="features"
      data-scroll-reveal
      className="dl-scroll-reveal py-16 sm:py-20 bg-[#F7F9FC] border-b border-[#E5EAF1] scroll-mt-16"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-10">
          <div className="max-w-2xl">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#2563EB]">
              Platform Capabilities
            </span>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em] mt-2">
              Everything from raw table to auditable model
            </h2>
          </div>
          <Link
            href="/analysis"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#2563EB] hover:text-[#1D4ED8] shrink-0"
          >
            Open Studio <ArrowRight className="w-4 h-4" />
          </Link>
        </div>

        <div className="dl-stagger grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {CORE_CAPABILITIES.map((f) => {
            const Icon = f.icon;
            return (
              <Link
                key={f.title}
                href={f.href}
                className="dl-card p-5 flex flex-col justify-between group hover:-translate-y-1"
              >
                <div>
                  <div className={`w-10 h-10 rounded-xl flex items-center justify-center mb-3.5 ${f.accent}`}>
                    <Icon className="w-5 h-5" />
                  </div>
                  <h3 className="text-base font-bold text-[#101828] group-hover:text-[#2563EB] transition-colors">
                    {f.title}
                  </h3>
                  <p className="text-sm text-[#667085] mt-1.5 leading-relaxed">{f.desc}</p>
                </div>
                <span className="mt-3.5 inline-flex items-center gap-1 text-xs font-semibold text-[#667085] group-hover:text-[#2563EB] transition-colors">
                  Explore <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition-transform" />
                </span>
              </Link>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function IndustrySolutionsSection() {
  return (
    <section
      id="solutions"
      data-scroll-reveal
      className="dl-scroll-reveal py-16 sm:py-20 bg-[#F7F9FC] border-b border-[#E5EAF1] scroll-mt-16"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto mb-10">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#2563EB]">
            Industry Solutions
          </span>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em] mt-2">
            Built for real tabular workflows
          </h2>
        </div>

        <div className="dl-stagger grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
          {INDUSTRIES.map((ind) => {
            const Icon = ind.icon;
            return (
              <div key={ind.name} className="dl-card p-4 hover:-translate-y-0.5 flex flex-col gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-lg bg-[#EFF6FF] text-[#1D4ED8] flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </div>
                  <h3 className="text-sm font-bold text-[#101828] leading-tight">{ind.name}</h3>
                </div>
                <p className="text-xs text-[#667085] leading-relaxed">{ind.useCase}</p>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function TechStackBar() {
  return (
    <div className="py-6 bg-[#F7F9FC] border-t border-[#E5EAF1]">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-wrap items-center justify-center gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[#667085] mr-2">Built with</span>
        {TECH_STACK.map((name) => (
          <span
            key={name}
            className="px-2.5 py-1 rounded-lg bg-white border border-[#E5EAF1] text-[11px] font-semibold text-[#101828]"
          >
            {name}
          </span>
        ))}
      </div>
    </div>
  );
}
