"use client";

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import Hero3DShowcase from '../components/landing/Hero3DShowcase';
import ProductShowcase from '../components/landing/ProductShowcase';
import {
  MainFeaturesSection,
  IndustrySolutionsSection,
  TechStackBar,
} from '../components/landing/LandingSections';
import { DataLensLogo } from '../components/brand/DataLensLogo';
import {
  Sparkles,
  ArrowRight,
  Database,
  Wand2,
  ShieldCheck,
  BarChart3,
  Cpu,
  Boxes,
  FileSpreadsheet,
  ChevronDown,
  Lock,
  GitBranch,
  LineChart,
  Server,
  Zap,
  FileCheck2,
  TerminalSquare,
  Menu,
  X,
  Workflow,
  Gauge,
} from 'lucide-react';

const NAV_ITEMS = [
  { id: 'features', label: 'Features' },
  { id: 'product-showcase', label: 'Showcase' },
  { id: 'agent-pipeline', label: 'AI Agents' },
  { id: 'solutions', label: 'Solutions' },
  { id: 'faq', label: 'FAQ' },
];

const AGENTS = [
  {
    id: 1,
    name: 'Agent 1: Multi-Format & MCP Ingestion',
    tag: 'Profiling & Joins',
    icon: Database,
    bgColor: 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]',
    badge: 'Polars-Accelerated',
    description:
      'Ingests CSV, XLSX, XLS, JSON, Parquet, TXT files or imports tables from 11 MCP databases. Computes key overlap ratios and runs approved JOIN or CONCATENATE plans.',
    metrics: [
      { label: 'Formats', val: 'CSV, XLSX, JSON, Parquet, TXT' },
      { label: 'DB Sources', val: '11 MCP Connectors' },
      { label: 'Join Guard', val: 'Overlap-Scored Keys' },
    ],
    sampleOutput: {
      action: 'Schema Profiled & Keys Matched',
      details: "Detected customers.csv <-> orders.csv on 'customer_id' (98.4% overlap). Approved LEFT JOIN saved with SHA-256 lineage hash.",
    },
  },
  {
    id: 2,
    name: 'Agent 2: 5D Quality & Smart Cleaning',
    tag: 'Preview + Undo',
    icon: Wand2,
    bgColor: 'bg-[#F5F3FF] text-[#7C3AED] border-[#DDD6FE]',
    badge: '5-Dimension Audit',
    description:
      'Audits Completeness, Uniqueness, Validity, Consistency, and ML Readiness. Simulates row/score diffs before apply, runs SLA checks, and supports 1-click Undo.',
    metrics: [
      { label: 'Dimensions', val: '5 Scored Health Metrics' },
      { label: 'Preview Gate', val: 'Row & Score Delta Diff' },
      { label: 'Versioning', val: 'SHA-256 Snapshots + Undo' },
    ],
    sampleOutput: {
      action: 'Cleaning Verified (78 -> 96 Score)',
      details: "Trimmed 14 casing variants in 'segment', coerced '$price' strings, and imputed median income without dropping rows.",
    },
  },
  {
    id: 3,
    name: 'Agent 3: Validation & Export Gate',
    tag: 'Verified Handoff',
    icon: ShieldCheck,
    bgColor: 'bg-[#F0FDF4] text-[#16A34A] border-[#BBF7D0]',
    badge: 'Clean CSV Export',
    description:
      'Verifies column dtypes, missing-value resolution, and schema completeness before releasing the dataset to statistics and AutoML training.',
    metrics: [
      { label: 'Schema Audit', val: 'Numeric, Cat & Date Split' },
      { label: 'Integrity', val: 'Empty Column Guard' },
      { label: 'Output', val: 'Normalized UTF-8 CSV' },
    ],
    sampleOutput: {
      action: 'Validation Passed: 0 Critical Errors',
      details: 'Confirmed 14 clean features and 0 structural conflicts. Normalized CSV archived for reproducibility.',
    },
  },
  {
    id: 4,
    name: 'Agent 4: Statistics, Anomalies & Q&A',
    tag: 'FDR + Grounded AI',
    icon: BarChart3,
    bgColor: 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]',
    badge: 'FDR + Effect Sizes',
    description:
      'Runs Pearson/Spearman correlations, T-Test/ANOVA/Chi-Square (with Fisher exact fallback & BH FDR correction), Isolation Forest anomalies, and number-verified Q&A.',
    metrics: [
      { label: 'Anomalies', val: 'Isolation Forest + z-Reasons' },
      { label: 'Multi-Test', val: 'Benjamini–Hochberg FDR' },
      { label: 'Grounding', val: 'Numeric Output Verifier' },
    ],
    sampleOutput: {
      action: 'Statistical & Anomaly Scan Complete',
      details: 'Flagged 4 multivariate anomalies and verified every number cited in the narrative against computed test outputs.',
    },
  },
  {
    id: 5,
    name: 'Agent 5: Relationships & Forecasting',
    tag: 'Explorer + Backtest',
    icon: LineChart,
    bgColor: 'bg-[#EFF6FF] text-[#2563EB] border-[#BFDBFE]',
    badge: 'Plotly + Backtesting',
    description:
      'Generates interactive Plotly charts matched to column types and performs chronological forecasting with MAE, RMSE, and MAPE holdout backtests.',
    metrics: [
      { label: 'Charts', val: 'Interactive Plotly Explorer' },
      { label: 'Forecasting', val: 'Chronological Backtest' },
      { label: 'Performance', val: 'Bounded Sampling' },
    ],
    sampleOutput: {
      action: 'Forecast & Charts Verified',
      details: 'Evaluated holdout accuracy prior to projecting future horizons and rendered interactive relationship views.',
    },
  },
  {
    id: 6,
    name: 'Agent 6: ML Prep & Leakage Guard',
    tag: 'Raw vs Engineered',
    icon: Cpu,
    bgColor: 'bg-[#F5F3FF] text-[#7C3AED] border-[#DDD6FE]',
    badge: 'Safety Audited',
    description:
      'Recommends supervised vs. unsupervised tasks, flags class imbalance, separates raw vs. engineered features, and scans for numeric & categorical target leakage.',
    metrics: [
      { label: 'Leakage', val: 'Pearson + Purity Check' },
      { label: 'Imbalance', val: 'Auto Class-Weight Trigger' },
      { label: 'Contract', val: 'Immutable Raw Features' },
    ],
    sampleOutput: {
      action: 'ML Pipeline Approved (0 Leaks)',
      details: "Supervised Classification configured on target 'churn'. Raw input columns tracked separately for consistent inference.",
    },
  },
  {
    id: 7,
    name: 'Agent 7: AutoML, XAI & Drift Monitor',
    tag: 'Self-Healing + SHAP',
    icon: Boxes,
    bgColor: 'bg-[#F0FDF4] text-[#16A34A] border-[#BBF7D0]',
    badge: '36+ Algorithms',
    description:
      'Trains selected models with live SSE progress, OOF metrics, Error Inspector, global/local SHAP explanations, What-If Simulator, Champion promotion, and PSI/KS drift checks.',
    metrics: [
      { label: 'Auto-Retrain', val: 'Tuning + Ensemble Boost' },
      { label: 'Explainability', val: 'Global + Local SHAP' },
      { label: 'Deployment', val: 'Standalone .zip + Drift' },
    ],
    sampleOutput: {
      action: 'Improved Model Accepted (CV: 0.93)',
      details: 'Verified candidate beat baseline CV with lower overfitting gap and saved baseline distribution for batch drift alerts.',
    },
  },
  {
    id: 8,
    name: 'Agent 8: Reports & Notebook Studio',
    tag: 'PDF, PPTX & .ipynb',
    icon: FileSpreadsheet,
    bgColor: 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]',
    badge: 'Isolated Execution',
    description:
      'Compiles KPIs, charts, quality deltas, and verified narratives into PDF, PPTX, CSV, and Markdown reports alongside an isolated-subprocess Python Notebook Studio.',
    metrics: [
      { label: 'Exports', val: 'PDF, PPTX, CSV, MD, .ipynb' },
      { label: 'Runner', val: 'Isolated Subprocess + Cap' },
      { label: 'Audit Trail', val: '.py & .json Replay Recipe' },
    ],
    sampleOutput: {
      action: 'Executive Briefing Ready (Verified)',
      details: 'Compiled report verified against computed stats with formula-safe CSV exports and downloadable .ipynb notebook.',
    },
  },
];

const MCP_DATABASES = [
  { name: 'MySQL', category: 'SQL' },
  { name: 'PostgreSQL', category: 'SQL' },
  { name: 'MongoDB', category: 'NoSQL' },
  { name: 'Supabase', category: 'Cloud PG' },
  { name: 'Neon PG', category: 'Cloud PG' },
  { name: 'ClickHouse', category: 'OLAP' },
  { name: 'SQL Server', category: 'SQL' },
  { name: 'MariaDB', category: 'SQL' },
  { name: 'Redis', category: 'In-Memory' },
  { name: 'DuckDB', category: 'Analytical' },
  { name: 'SQLite', category: 'Embedded' },
];

const FAQ_ITEMS = [
  {
    q: 'What is DataLens AI?',
    a: 'An auditable 8-agent data analytics and AutoML platform covering ingestion, 5D quality cleaning, FDR-corrected statistics, backtested forecasting, explainable ML, drift monitoring, and executive reporting.',
  },
  {
    q: 'Which file formats and databases are supported?',
    a: 'Upload CSV, XLSX, XLS, JSON, Parquet, or TXT datasets (checked by an 8-point safety gate), or connect 11 MCP databases: MySQL, PostgreSQL, MongoDB, Supabase, Neon PG, ClickHouse, SQL Server, MariaDB, Redis, DuckDB, and SQLite.',
  },
  {
    q: 'How does AutoML evaluation & model improvement work?',
    a: 'Agent 7 supports 36+ algorithms with live SSE progress, Out-of-Fold metrics, confusion matrices, Error Analysis Inspector, SHAP explanations, and targeted hyperparameter/ensemble improvement that keeps only better candidates.',
  },
  {
    q: 'How does data quality assessment & Undo work?',
    a: 'Agent 2 scores 5 dimensions (Completeness, Uniqueness, Validity, Consistency, ML Readiness), previews row/score diffs before apply, checks custom SLA rules, and saves SHA-256 snapshots for 1-click Undo.',
  },
  {
    q: 'What can I export from a finished session?',
    a: 'Export cleaned CSVs, standalone .pkl/.zip model bundles, JSON/Python transformation recipes, PDF/PPTX/CSV/Markdown reports (CSV formula-safe), and downloadable Jupyter notebooks (.ipynb).',
  },
  {
    q: 'How is data protected and secured?',
    a: 'Enforces bounded uploads, canonical path-containment checks, SSRF per-hop redirect validation, read-only SQL guards, per-IP rate limiting, strict API security headers, isolated subprocess Notebook execution, and optional owner-token verification.',
  },
];

export default function Home() {
  const [selectedAgent, setSelectedAgent] = useState(AGENTS[0]);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [activeNav, setActiveNav] = useState<string>('');

  useEffect(() => {
    const onScroll = () => {
      const doc = document.documentElement;
      const max = Math.max(1, doc.scrollHeight - window.innerHeight);
      setScrollProgress(Math.min(1, Math.max(0, window.scrollY / max)));
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const els = Array.from(document.querySelectorAll<HTMLElement>('[data-scroll-reveal]'));
    if (!els.length) return;
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: '0px 0px -30px 0px' }
    );
    els.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const sections = NAV_ITEMS.map((item) => document.getElementById(item.id)).filter(
      (el): el is HTMLElement => el !== null
    );
    if (!sections.length) return;
    const spy = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible[0]?.target?.id) setActiveNav(visible[0].target.id);
      },
      { rootMargin: '-25% 0px -55% 0px', threshold: [0.1, 0.35, 0.6] }
    );
    sections.forEach((s) => spy.observe(s));
    return () => spy.disconnect();
  }, []);

  return (
    <div className="min-h-screen bg-[#FFFFFF] text-[#101828] font-sans overflow-x-clip selection:bg-[#EFF6FF] selection:text-[#1D4ED8]">
      {/* 1. STICKY NAVBAR + SCROLL PROGRESS BAR */}
      <header className="sticky top-0 z-40 bg-white/85 backdrop-blur-xl border-b border-[#E5EAF1]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link href="/" aria-label="DataLens AI Home" className="shrink-0">
            <DataLensLogo size="md" showTagline={true} />
          </Link>

          <nav aria-label="Primary" className="hidden lg:flex items-center gap-1 text-sm font-medium text-[#667085]">
            {NAV_ITEMS.map((item) => (
              <a
                key={item.id}
                href={`#${item.id}`}
                className={`px-3 py-1.5 rounded-lg transition-colors ${
                  activeNav === item.id
                    ? 'text-[#2563EB] bg-[#EFF6FF] font-semibold'
                    : 'hover:text-[#101828] hover:bg-[#F7F9FC]'
                }`}
              >
                {item.label}
              </a>
            ))}
          </nav>

          <div className="hidden lg:flex items-center gap-2.5 shrink-0">
            <Link
              href="/benchmarks"
              className="px-3.5 py-2 text-sm font-semibold text-[#101828] hover:text-[#2563EB] rounded-xl hover:bg-[#F7F9FC] transition-colors"
            >
              Benchmarks
            </Link>
            <Link
              href="/analysis"
              className="px-4 py-2 bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-sm font-semibold rounded-xl shadow-sm transition-all inline-flex items-center gap-1.5 group"
            >
              <span>Start Analysing</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
            </Link>
          </div>

          <button
            type="button"
            className="lg:hidden p-2 rounded-xl text-[#667085] hover:text-[#101828] hover:bg-[#F7F9FC]"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label="Toggle Navigation"
            aria-expanded={mobileMenuOpen}
            aria-controls="mobile-nav-drawer"
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>

        {/* Smooth scroll-linked colorful progress line */}
        <div className="h-[3px] w-full bg-transparent overflow-hidden" aria-hidden="true">
          <div
            className="h-full origin-left bg-gradient-to-r from-[#2563EB] via-[#7C3AED] via-[#EC4899] to-[#06B6D4] transition-transform duration-75"
            style={{ transform: `scaleX(${scrollProgress})` }}
          />
        </div>

        {mobileMenuOpen && (
          <div id="mobile-nav-drawer" className="lg:hidden border-t border-[#E5EAF1] bg-white px-4 py-3 space-y-1 text-sm font-medium text-[#101828] animate-tab-in">
            {NAV_ITEMS.map((item) => (
              <a
                key={item.id}
                href={`#${item.id}`}
                onClick={() => setMobileMenuOpen(false)}
                className="block py-2 px-3 rounded-lg hover:bg-[#F7F9FC]"
              >
                {item.label}
              </a>
            ))}
            <Link href="/benchmarks" onClick={() => setMobileMenuOpen(false)} className="block py-2 px-3 rounded-lg hover:bg-[#F7F9FC]">
              Benchmarks
            </Link>
            <Link
              href="/analysis"
              onClick={() => setMobileMenuOpen(false)}
              className="mt-2 w-full py-2.5 bg-[#2563EB] hover:bg-[#1D4ED8] text-white rounded-xl font-semibold flex items-center justify-center gap-2"
            >
              <span>Start Analysing</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        )}
      </header>

      <main>
        {/* 2. HERO SECTION (PRESERVING Hero3DShowcase 100% INTACT) */}
        <section className="relative pt-10 sm:pt-14 pb-12 sm:pb-16 overflow-x-clip bg-gradient-to-b from-[#FFFFFF] via-[#F8FAFF] to-[#F3F6FF] border-b border-[#E5EAF1]">
          {/* Subtle animated dot grid */}
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 dl-hero-grid opacity-70 -z-0" />

          {/* Colorful drifting aurora orbs */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-12 left-[12%] w-[420px] h-[420px] rounded-full blur-3xl opacity-75 animate-aurora-1 -z-0"
            style={{ background: 'radial-gradient(circle, rgba(37,99,235,0.22) 0%, rgba(6,182,212,0.14) 45%, transparent 72%)' }}
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-8 right-[10%] w-[440px] h-[440px] rounded-full blur-3xl opacity-75 animate-aurora-2 -z-0"
            style={{ background: 'radial-gradient(circle, rgba(124,58,237,0.22) 0%, rgba(236,72,153,0.16) 45%, transparent 72%)' }}
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute bottom-0 left-1/2 -translate-x-1/2 w-[520px] h-[280px] rounded-full blur-3xl opacity-65 animate-aurora-3 -z-0"
            style={{ background: 'radial-gradient(circle, rgba(16,185,129,0.16) 0%, rgba(59,130,246,0.12) 50%, transparent 75%)' }}
          />

          <div className="relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 text-center animate-fade-up">
            <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-white/90 backdrop-blur-sm border border-[#DDD6FE] shadow-sm text-[#6D28D9] text-[11px] sm:text-xs font-semibold uppercase tracking-[0.08em] mb-5 animate-float-slow">
              <Sparkles className="w-3.5 h-3.5 text-[#EC4899]" />
              <span className="bg-clip-text text-transparent bg-gradient-to-r from-[#2563EB] via-[#7C3AED] to-[#EC4899]">
                AI-Powered Data Intelligence Platform
              </span>
            </div>

            <h1 className="text-[clamp(2.2rem,5.2vw,4.15rem)] font-extrabold text-[#101828] tracking-[-0.035em] leading-[1.06] max-w-4xl mx-auto mb-5">
              Turn Your Data Into{' '}
              <span
                className="bg-clip-text text-transparent animate-gradient-text"
                style={{ backgroundImage: 'linear-gradient(120deg, #2563EB, #7C3AED, #EC4899, #06B6D4, #2563EB)' }}
              >
                Intelligent Decisions.
              </span>
            </h1>

            <p className="text-sm sm:text-base lg:text-lg text-[#475467] max-w-2xl mx-auto mb-7 leading-relaxed">
              Transform raw datasets into actionable insights with intelligent analytics, machine learning, forecasting, and explainable AI — all in one unified platform.
            </p>

            <div className="flex flex-col sm:flex-row items-center justify-center gap-3 mb-10">
              <Link
                href="/analysis"
                className="relative overflow-hidden w-full sm:w-auto px-7 py-3 text-white text-sm sm:text-base font-semibold rounded-xl transition-all hover:-translate-y-0.5 flex items-center justify-center gap-2 group animate-pulse-glow animate-gradient-text"
                style={{ backgroundImage: 'linear-gradient(120deg, #2563EB, #7C3AED, #EC4899, #2563EB)' }}
              >
                <span className="absolute inset-y-0 w-16 bg-white/25 skew-x-[-20deg] animate-shimmer-line pointer-events-none" />
                <span>Start Analysing</span>
                <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
              </Link>

              <a
                href="#product-showcase"
                className="w-full sm:w-auto px-7 py-3 bg-white hover:bg-[#F7F9FC] text-[#101828] text-sm sm:text-base font-semibold rounded-xl border border-[#E5EAF1] shadow-2xs transition-all flex items-center justify-center gap-2"
              >
                <Boxes className="w-4 h-4 text-[#7C3AED]" />
                <span>Explore Platform</span>
              </a>
            </div>

            {/* Preserved Animated 10s Launch Studio Preview */}
            <div className="max-w-5xl mx-auto bg-white border border-[#E5EAF1] rounded-2xl p-2.5 sm:p-4 shadow-[0_24px_60px_-24px_rgba(16,24,40,0.16)] text-left relative overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#E5EAF1] px-2">
                <div className="flex items-center gap-2.5">
                  <div className="flex space-x-1.5" aria-hidden="true">
                    <div className="w-2.5 h-2.5 rounded-full bg-[#DC2626]/70" />
                    <div className="w-2.5 h-2.5 rounded-full bg-[#D97706]/70" />
                    <div className="w-2.5 h-2.5 rounded-full bg-[#16A34A]/70" />
                  </div>
                  <span className="text-[11px] sm:text-xs font-mono font-semibold text-[#667085]">
                    datalens.ai/analysis — Studio Workspace
                  </span>
                </div>
                <span className="inline-flex items-center gap-1.5 text-[11px] sm:text-xs font-semibold text-[#16A34A] bg-[#F0FDF4] border border-[#BBF7D0] px-2.5 py-0.5 rounded-full">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#16A34A] animate-pulse" />
                  Deterministic Tools Ready
                </span>
              </div>

              <div className="mt-2.5">
                <Hero3DShowcase />
              </div>

              <div className="mt-3 bg-[#F7F9FC] border border-[#E5EAF1] px-3.5 py-2.5 rounded-xl flex flex-wrap items-center justify-between gap-2 text-xs font-medium">
                <div className="flex items-center gap-2 text-[#667085]">
                  <Zap className="w-3.5 h-3.5 text-[#2563EB] shrink-0" />
                  <span>Every transformation requires human review &amp; saves verifiable SHA-256 history.</span>
                </div>
                <Link
                  href="/analysis"
                  className="px-3.5 py-1.5 bg-[#2563EB] hover:bg-[#1D4ED8] text-white rounded-lg font-semibold transition-colors"
                >
                  Upload or Connect DB &rarr;
                </Link>
              </div>
            </div>

            {/* Compact 4-Stat Bar */}
            <div className="max-w-5xl mx-auto grid grid-cols-2 md:grid-cols-4 gap-4 mt-10 pt-8 border-t border-[#E5EAF1] text-center">
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-[#101828] font-mono">8</div>
                <div className="text-xs font-semibold text-[#667085] mt-0.5">Collaborative AI Agents</div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-[#2563EB] font-mono">11</div>
                <div className="text-xs font-semibold text-[#667085] mt-0.5">MCP Database Connectors</div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-[#7C3AED] font-mono">36+</div>
                <div className="text-xs font-semibold text-[#667085] mt-0.5">ML Algorithms</div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-[#16A34A] font-mono">5D</div>
                <div className="text-xs font-semibold text-[#667085] mt-0.5">Quality Intelligence</div>
              </div>
            </div>
          </div>
        </section>

        {/* 3. CORE CAPABILITIES (6 COMPACT STAGGERED CARDS) */}
        <MainFeaturesSection />

        {/* 4. INTERACTIVE TABBED STUDIO PREVIEW (7 COMPACT VIEWS) */}
        <ProductShowcase />

        {/* 5. 11 MCP DATABASE CONNECTORS */}
        <section
          data-scroll-reveal
          id="mcp-connectors"
          className="dl-scroll-reveal py-16 sm:py-20 bg-[#F7F9FC] border-b border-[#E5EAF1] scroll-mt-16"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
              <div data-scroll-reveal data-reveal-dir="left" className="dl-scroll-reveal lg:col-span-5 space-y-4">
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#EFF6FF] border border-[#BFDBFE] text-[#1D4ED8] text-xs font-semibold uppercase tracking-wider">
                  <Server className="w-3.5 h-3.5" />
                  11 MCP Connectors
                </span>
                <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em]">
                  Connect databases securely via MCP
                </h2>
                <p className="text-sm sm:text-[15px] text-[#667085] leading-relaxed">
                  Browse schemas, run validated read-only SQL/JSON queries, and import tables via Polars with encrypted configs and SSRF protection.
                </p>

                <div className="relative h-44 sm:h-48 w-full rounded-2xl overflow-hidden border border-[#E5EAF1] bg-white shadow-xs group">
                  <Image
                    src="/images/mcp_pipeline_v2.jpg"
                    alt="DataLens AI unified MCP database hub"
                    fill
                    sizes="(max-width: 1024px) 100vw, 42vw"
                    className="object-cover object-center group-hover:scale-105 transition-transform duration-700"
                  />
                  <svg className="absolute inset-0 w-full h-full pointer-events-none opacity-55" viewBox="0 0 400 200" preserveAspectRatio="none" aria-hidden="true">
                    <path d="M 30 175 Q 200 100 370 30" stroke="#2563EB" strokeWidth="2" fill="none" className="animate-flow-dash" />
                    <path d="M 30 30 Q 200 100 370 170" stroke="#7C3AED" strokeWidth="2" fill="none" className="animate-flow-dash" />
                  </svg>
                </div>
              </div>

              <div data-scroll-reveal data-reveal-dir="right" className="dl-scroll-reveal lg:col-span-7 space-y-4">
                <div className="dl-stagger grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
                  {MCP_DATABASES.map((db) => (
                    <div key={db.name} className="dl-card px-3.5 py-3 hover:-translate-y-0.5">
                      <div className="font-bold text-xs sm:text-sm text-[#101828]">{db.name}</div>
                      <div className="text-[10px] font-semibold text-[#667085] mt-0.5">{db.category}</div>
                    </div>
                  ))}
                </div>
                <div className="dl-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex flex-wrap items-center gap-3.5 text-[#101828] font-medium">
                    <span className="inline-flex items-center gap-1.5"><Lock className="w-3.5 h-3.5 text-[#16A34A]" /> Encrypted</span>
                    <span className="inline-flex items-center gap-1.5"><ShieldCheck className="w-3.5 h-3.5 text-[#2563EB]" /> Read-Only SQL</span>
                    <span className="inline-flex items-center gap-1.5"><Zap className="w-3.5 h-3.5 text-[#7C3AED]" /> Polars Import</span>
                  </div>
                  <Link href="/analysis" className="font-semibold text-[#2563EB] hover:text-[#1D4ED8] inline-flex items-center gap-1">
                    Connect DB <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 6. 8-AGENT ANALYTICAL ARCHITECTURE */}
        <section
          data-scroll-reveal
          id="agent-pipeline"
          className="dl-scroll-reveal py-16 sm:py-20 bg-[#FFFFFF] border-b border-[#E5EAF1] scroll-mt-16"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-10">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F5F3FF] border border-[#DDD6FE] text-[#7C3AED] text-xs font-semibold uppercase tracking-wider mb-2.5">
                <Workflow className="w-3.5 h-3.5" />
                End-to-End Workflow
              </span>
              <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em]">
                8 Collaborative AI Agents
              </h2>
              <p className="text-[#667085] text-sm sm:text-base mt-2">
                Click any node to inspect its deterministic tools, approval gate, and output.
              </p>
            </div>

            <div className="relative mb-6">
              <div className="hidden lg:block absolute top-1/2 left-6 right-6 h-px bg-gradient-to-r from-[#BFDBFE] via-[#DDD6FE] to-[#BBF7D0] -translate-y-1/2" aria-hidden="true" />
              <div className="dl-stagger grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 relative z-10">
                {AGENTS.map((agent) => {
                  const isSelected = selectedAgent.id === agent.id;
                  const IconComponent = agent.icon;
                  return (
                    <button
                      key={agent.id}
                      type="button"
                      onClick={() => setSelectedAgent(agent)}
                      aria-pressed={isSelected}
                      className={`p-3 rounded-xl border text-left transition-all duration-200 flex flex-col justify-between bg-white ${
                        isSelected
                          ? 'border-[#2563EB] shadow-md ring-2 ring-[#2563EB]/15 -translate-y-0.5'
                          : 'border-[#E5EAF1] hover:border-[#CBD5E1] hover:shadow-xs'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <div className={`w-7 h-7 rounded-lg flex items-center justify-center ${isSelected ? 'bg-[#2563EB] text-white' : 'bg-[#F7F9FC] text-[#101828]'}`}>
                          <IconComponent className="w-3.5 h-3.5" />
                        </div>
                        <span className="text-[10px] font-mono font-bold text-[#667085]">0{agent.id}</span>
                      </div>
                      <div>
                        <div className={`text-[11px] font-bold leading-tight ${isSelected ? 'text-[#1D4ED8]' : 'text-[#101828]'}`}>
                          {agent.name.split(':')[1]?.trim()}
                        </div>
                        <div className="text-[10px] text-[#667085] mt-0.5 truncate">{agent.tag}</div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div key={selectedAgent.id} className="dl-card p-5 sm:p-7 bg-[#F7F9FC] animate-tab-in">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
                <div className="lg:col-span-7 space-y-4">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${selectedAgent.bgColor}`}>
                      {selectedAgent.badge}
                    </span>
                    <span className="text-xs font-mono text-[#667085]">Stage {selectedAgent.id} of 8</span>
                  </div>
                  <h3 className="text-xl sm:text-2xl font-bold text-[#101828]">{selectedAgent.name}</h3>
                  <p className="text-[#667085] text-sm leading-relaxed">{selectedAgent.description}</p>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    {selectedAgent.metrics.map((m) => (
                      <div key={m.label} className="bg-white p-3 rounded-xl border border-[#E5EAF1]">
                        <span className="text-[10px] uppercase font-semibold text-[#667085] block">{m.label}</span>
                        <span className="text-xs font-bold text-[#101828] block mt-0.5">{m.val}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="lg:col-span-5 bg-[#101828] text-slate-100 rounded-2xl p-5 border border-slate-800 font-mono text-xs">
                  <div className="flex items-center justify-between pb-2.5 mb-3 border-b border-slate-800">
                    <span className="inline-flex items-center gap-2 text-slate-400 font-bold uppercase tracking-wider text-[11px]">
                      <span className="w-2 h-2 rounded-full bg-[#16A34A] animate-pulse" />
                      Deterministic Trace
                    </span>
                    <span className="text-[10px] text-slate-500">Agent {selectedAgent.id}/8</span>
                  </div>
                  <div className="text-emerald-400 font-semibold mb-2.5">✓ {selectedAgent.sampleOutput.action}</div>
                  <div className="bg-slate-950 p-3.5 rounded-xl border border-slate-800 text-slate-300 leading-relaxed font-sans text-xs">
                    {selectedAgent.sampleOutput.details}
                  </div>
                  <div className="text-[11px] text-slate-400 pt-2.5 flex items-center justify-between">
                    <span>Approval Gate: ENABLED</span>
                    <span className="text-emerald-400 font-semibold">Auditable</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 7. INDUSTRY SOLUTIONS (COMPACT 4x2 GRID) */}
        <IndustrySolutionsSection />

        {/* 8. TRUST, SECURITY & GOVERNANCE */}
        <section
          data-scroll-reveal
          id="security-audit"
          className="dl-scroll-reveal py-16 sm:py-20 bg-[#FFFFFF] border-b border-[#E5EAF1] scroll-mt-16"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-10">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F0FDF4] border border-[#BBF7D0] text-[#16A34A] text-xs font-semibold uppercase tracking-wider">
                <ShieldCheck className="w-3.5 h-3.5" />
                Trust &amp; Security
              </span>
              <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em] mt-2.5">
                Every result is verified &amp; guarded
              </h2>
            </div>

            <div className="dl-stagger grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {[
                { icon: FileCheck2, bg: 'bg-[#EFF6FF] text-[#2563EB]', title: '8-Point Pre-Upload Gate', text: 'Bounded streaming uploads, executable blocking, corruption checks, and PII column flagging.' },
                { icon: GitBranch, bg: 'bg-[#F5F3FF] text-[#7C3AED]', title: 'SHA-256 Lineage & Versions', text: 'Immutable hashes link source tables, cleaning diffs, experiments, and model artifacts.' },
                { icon: ShieldCheck, bg: 'bg-[#F0FDF4] text-[#16A34A]', title: 'AI Number Verification', text: 'Verifies figures cited inside Agent 4 & 8 narratives against deterministic statistics.' },
                { icon: TerminalSquare, bg: 'bg-[#EFF6FF] text-[#1D4ED8]', title: 'Isolated Notebook Runner', text: 'Subprocess execution with stripped env secrets, import allowlists, timeouts, and output caps.' },
                { icon: Lock, bg: 'bg-[#F0FDF4] text-[#16A34A]', title: 'SSRF, SQL & CSV Guards', text: 'Per-hop redirect validation, read-only SQL checks, formula-safe CSVs, and path containment.' },
                { icon: Gauge, bg: 'bg-[#F5F3FF] text-[#7C3AED]', title: 'Rate Limiting & Headers', text: 'Sliding-window rate limits, CSP/COOP headers, and constant-time session token checks.' },
              ].map((item) => {
                const Icon = item.icon;
                return (
                  <div key={item.title} className="dl-card p-5 bg-[#F7F9FC] hover:-translate-y-0.5">
                    <div className={`w-9 h-9 rounded-xl flex items-center justify-center mb-3 ${item.bg}`}>
                      <Icon className="w-4.5 h-4.5" />
                    </div>
                    <h3 className="text-sm sm:text-base font-bold text-[#101828]">{item.title}</h3>
                    <p className="text-xs sm:text-sm text-[#667085] mt-1 leading-relaxed">{item.text}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* 9. COMPACT FAQ (SMOOTH CSS ACCORDION) */}
        <section
          data-scroll-reveal
          id="faq"
          className="dl-scroll-reveal py-16 sm:py-20 bg-[#F7F9FC] border-b border-[#E5EAF1] scroll-mt-16"
        >
          <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center mb-9">
              <span className="text-xs font-semibold uppercase tracking-wider text-[#2563EB]">FAQ</span>
              <h2 className="text-2xl sm:text-4xl font-extrabold text-[#101828] tracking-[-0.025em] mt-2">
                Frequently Asked Questions
              </h2>
            </div>

            <div className="space-y-2.5">
              {FAQ_ITEMS.map((item, index) => {
                const isOpen = openFaq === index;
                return (
                  <div key={item.q} className="dl-card overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setOpenFaq(isOpen ? null : index)}
                      aria-expanded={isOpen}
                      className="w-full px-5 py-3.5 text-left font-semibold text-[#101828] flex justify-between items-center gap-4 text-sm hover:bg-[#F7F9FC]/60 transition-colors"
                    >
                      <span>{item.q}</span>
                      <ChevronDown className={`w-4 h-4 text-[#667085] shrink-0 transition-transform duration-200 ${isOpen ? 'rotate-180 text-[#2563EB]' : ''}`} />
                    </button>
                    <div className="dl-accordion-body" data-open={isOpen}>
                      <div className="dl-accordion-inner">
                        <div className="px-5 pb-4 text-xs sm:text-sm text-[#667085] leading-relaxed border-t border-[#E5EAF1] pt-3">
                          {item.a}
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* 10. FINAL CALL TO ACTION */}
        <section
          className="py-16 sm:py-20 text-white text-center relative overflow-hidden"
          style={{ backgroundImage: 'linear-gradient(125deg, #101828 0%, #1D4ED8 54%, #7C3AED 100%)' }}
        >
          <div className="max-w-2xl mx-auto px-4 sm:px-6 lg:px-8">
            <h2 className="text-2xl sm:text-4xl font-extrabold tracking-[-0.025em] mb-4">
              Your Data Has Answers. Let&apos;s Discover Them.
            </h2>
            <p className="text-sm sm:text-base text-blue-100 mb-7 leading-relaxed">
              Bring your datasets into one intelligent workspace and turn complex data into auditable decisions.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
              <Link
                href="/analysis"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3 bg-white text-[#1D4ED8] hover:bg-[#EFF6FF] text-sm font-bold rounded-xl shadow-lg transition-all hover:-translate-y-0.5"
              >
                <span>Start Analysing</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/benchmarks"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3 bg-white/10 hover:bg-white/20 text-white border border-white/25 text-sm font-semibold rounded-xl transition-colors"
              >
                <span>Explore Benchmarks</span>
              </Link>
            </div>
          </div>
        </section>
      </main>

      <TechStackBar />

      {/* 11. MULTI-COLUMN FOOTER */}
      <footer className="bg-[#FFFFFF] border-t border-[#E5EAF1] py-14 text-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-10 pb-10 border-b border-[#E5EAF1]">
            <div className="space-y-3">
              <DataLensLogo size="sm" showTagline={true} animated={false} />
              <p className="text-xs text-[#667085] leading-relaxed max-w-xs">
                Auditable multi-agent data analytics, AutoML, explainability, and governance in one unified workspace.
              </p>
            </div>

            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#101828] mb-3">Product</h3>
              <ul className="space-y-2 text-xs text-[#667085]">
                <li><a href="#features" className="hover:text-[#2563EB] transition-colors">Features</a></li>
                <li><a href="#product-showcase" className="hover:text-[#2563EB] transition-colors">Product Showcase</a></li>
                <li><a href="#agent-pipeline" className="hover:text-[#2563EB] transition-colors">8-Agent Architecture</a></li>
                <li><Link href="/benchmarks" className="hover:text-[#2563EB] transition-colors">ML Benchmarks</Link></li>
              </ul>
            </div>

            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#101828] mb-3">Workspace</h3>
              <ul className="space-y-2 text-xs text-[#667085]">
                <li><Link href="/analysis" className="hover:text-[#2563EB] transition-colors">Analysis Studio</Link></li>
                <li><a href="#mcp-connectors" className="hover:text-[#2563EB] transition-colors">11 MCP Connectors</a></li>
                <li><a href="#solutions" className="hover:text-[#2563EB] transition-colors">Industry Solutions</a></li>
                <li><a href="#security-audit" className="hover:text-[#2563EB] transition-colors">Security &amp; Governance</a></li>
              </ul>
            </div>

            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#101828] mb-3">Resources</h3>
              <ul className="space-y-2 text-xs text-[#667085]">
                <li><a href="#faq" className="hover:text-[#2563EB] transition-colors">FAQ</a></li>
                <li><a href="#agent-pipeline" className="hover:text-[#2563EB] transition-colors">How Agents Work</a></li>
                <li>
                  <span className="inline-flex items-center gap-1.5 text-[#16A34A] font-semibold">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#16A34A] animate-pulse" />
                    All Systems Operational
                  </span>
                </li>
              </ul>
            </div>
          </div>

          <div className="pt-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#667085]">
            <span>DataLens AI — Auditable Tabular Analysis &amp; AutoML Platform</span>
            <span>All preview charts on this homepage use illustrative sample data.</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
