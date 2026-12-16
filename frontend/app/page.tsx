"use client";

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import Hero3DShowcase from '../components/landing/Hero3DShowcase';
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
  SlidersHorizontal,
  Bot,
  ChevronDown,
  Lock,
  GitBranch,
  Activity,
  LineChart,
  CheckCircle2,
  Server,
  Zap,
  FileCheck2,
  Menu,
  X,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts';
import { DataLensLogo } from '../components/brand/DataLensLogo';

const AGENTS = [
  {
    id: 1,
    name: "Agent 1: Multi-Format & MCP Ingestion",
    tag: "Profiling & Safe Joins",
    icon: Database,
    bgColor: "bg-blue-50 text-blue-700 border-blue-200",
    badge: "Polars-Accelerated",
    description:
      "Ingests CSV, XLSX, JSON, Parquet, TXT files or imports tables directly from 11 MCP databases. Computes key overlap ratios and executes human-approved JOIN or CONCATENATE plans.",
    metrics: [
      { label: "File Formats", val: "CSV, XLSX, JSON, Parquet, TXT" },
      { label: "DB Sources", val: "11 MCP Connectors" },
      { label: "Join Strategy", val: "Overlap-Scored Joins" },
    ],
    sampleOutput: {
      action: "Schema Profiled & Keys Matched",
      details:
        "Detected customers.csv <-> orders.csv on 'customer_id' with 98.4% overlap. Approved LEFT JOIN saved with SHA-256 lineage hash.",
    },
  },
  {
    id: 2,
    name: "Agent 2: 5D Quality & Smart Cleaning",
    tag: "Diff Preview + Undo",
    icon: Wand2,
    bgColor: "bg-purple-50 text-purple-700 border-purple-200",
    badge: "5-Dimension Audit",
    description:
      "Audits Completeness, Uniqueness, Validity, Consistency, and ML Readiness. Detects semantic types (currency, dates, IDs), simulates row/score diffs before apply, and supports 1-click Undo.",
    metrics: [
      { label: "Health Dimensions", val: "5 Scored Dimensions" },
      { label: "Preview Gate", val: "Row & Score Delta Diff" },
      { label: "Versioning", val: "SHA-256 Snapshots + Undo" },
    ],
    sampleOutput: {
      action: "Cleaning Preview Verified (78 -> 96 Score)",
      details:
        "Trimmed 14 casing variants in 'segment', coerced '$price' strings to numeric, and imputed median income without dropping rows.",
    },
  },
  {
    id: 3,
    name: "Agent 3: Validation & Export Gate",
    tag: "Verified Handoff",
    icon: ShieldCheck,
    bgColor: "bg-emerald-50 text-emerald-700 border-emerald-200",
    badge: "Clean CSV Export",
    description:
      "Verifies column dtypes, missing-value resolution, and schema completeness on the final dataset before releasing it to statistical research and AutoML training.",
    metrics: [
      { label: "Schema Audit", val: "Numeric, Cat & Date Split" },
      { label: "Integrity Check", val: "Zero Empty Column Guard" },
      { label: "Artifact Output", val: "Normalized UTF-8 CSV" },
    ],
    sampleOutput: {
      action: "Validation Passed: 0 Critical Errors",
      details:
        "Confirmed 14 clean features and 0 structural schema conflicts. Normalized CSV archived for reproducibility.",
    },
  },
  {
    id: 4,
    name: "Agent 4: Statistics, Anomalies & Q&A",
    tag: "Numeric-Grounded AI",
    icon: BarChart3,
    bgColor: "bg-blue-50 text-blue-700 border-blue-200",
    badge: "P-Value + Isolation Forest",
    description:
      "Runs Pearson/Spearman correlations, T-Test/ANOVA/Chi-Square tests, Isolation Forest multivariate anomaly scans, Decision-Tree subgroup discovery, and citation-verified natural language Q&A.",
    metrics: [
      { label: "Anomaly Engine", val: "Isolation Forest + z-Reasons" },
      { label: "Pattern Mining", val: "High-Lift Subgroup Rules" },
      { label: "AI Grounding", val: "Deterministic Number Verifier" },
    ],
    sampleOutput: {
      action: "Statistical & Anomaly Scan Complete",
      details:
        "Flagged 4 multivariate anomalies (e.g. spend 4.2 sigma above mean) and confirmed numeric summary against computed test stats.",
    },
  },
  {
    id: 5,
    name: "Agent 5: Relationship Visualization",
    tag: "Interactive Explorer",
    icon: LineChart,
    bgColor: "bg-indigo-50 text-indigo-700 border-indigo-200",
    badge: "Plotly Visuals",
    description:
      "Generates interactive scatter plots, category comparisons, distributions, and relationship breakdowns automatically matched to column types.",
    metrics: [
      { label: "Chart Engine", val: "Interactive Plotly Dashboards" },
      { label: "Pairing Logic", val: "Num-Num, Cat-Num & Cat-Cat" },
      { label: "Responsiveness", val: "Bounded High-Speed Sampling" },
    ],
    sampleOutput: {
      action: "Interactive Charts Generated",
      details:
        "Rendered correlation clusters and distribution box plots highlighting primary variance drivers across segments.",
    },
  },
  {
    id: 6,
    name: "Agent 6: ML Prep & Leakage Guard",
    tag: "Zero Target Leakage",
    icon: Cpu,
    bgColor: "bg-purple-50 text-purple-700 border-purple-200",
    badge: "Safety Audited",
    description:
      "Recommends supervised vs. unsupervised tasks, flags class imbalance, and scans both numeric correlation and categorical purity to block target leakage before training.",
    metrics: [
      { label: "Leakage Check", val: "Pearson + Categorical Purity" },
      { label: "Imbalance Guard", val: "Auto Class-Weight Trigger" },
      { label: "Review Gate", val: "Human Target/Feature Sign-off" },
    ],
    sampleOutput: {
      action: "ML Pipeline Approved (0 Leaks)",
      details:
        "Supervised Classification configured on target 'churn'. Blocked leaky 'cancellation_reason' column prior to training.",
    },
  },
  {
    id: 7,
    name: "Agent 7: AutoML, Auto-Retrain & XAI",
    tag: "Self-Healing + Drift",
    icon: Boxes,
    bgColor: "bg-emerald-50 text-emerald-700 border-emerald-200",
    badge: "3-Stage Recovery",
    description:
      "Benchmarks models with 5-Fold CV, automatically triggers Optuna + RobustScaler/feature-pruning/model-switching/Voting Ensemble retrain if accuracy lags, and adds Local XAI + PSI/KS drift checks.",
    metrics: [
      { label: "Auto-Retrain", val: "Tuning + Switching + Ensemble" },
      { label: "Explainability", val: "Global + Local Counterfactual XAI" },
      { label: "Monitoring", val: "Batch CSV Scoring & PSI/KS Drift" },
    ],
    sampleOutput: {
      action: "Auto-Retrain Improved CV: 0.56 -> 0.93",
      details:
        "Detected underfitting baseline; escalated to HistGradientBoosting + Voting Ensemble and saved training baseline for live drift alerts.",
    },
  },
  {
    id: 8,
    name: "Agent 8: Grounded Executive Reports",
    tag: "PDF, PPTX, CSV & MD",
    icon: FileSpreadsheet,
    bgColor: "bg-sky-50 text-sky-700 border-sky-200",
    badge: "Numeric Verified",
    description:
      "Compiles KPIs, charts, quality audit deltas, AutoML metrics, and grounded AI insights into downloadable PDF, PowerPoint (.pptx), CSV, and Markdown executive deliverables.",
    metrics: [
      { label: "Export Formats", val: "PDF, PPTX, CSV & Markdown" },
      { label: "Slide Chat", val: "Custom AI PPTX Slide Builder" },
      { label: "Audit Trail", val: "Reproducible .py & .json Recipe" },
    ],
    sampleOutput: {
      action: "Executive Briefing Ready (Verified)",
      details:
        "Compiled report verified against raw stats (100% figures matched). Exportable with full .py transformation recipe.",
    },
  },
];

const MCP_DATABASES = [
  { name: "MySQL", category: "SQL", note: "Read-only + Est. Preview" },
  { name: "PostgreSQL", category: "SQL", note: "Schema Discovery" },
  { name: "MongoDB", category: "NoSQL", note: "URI + Schema Infer" },
  { name: "Supabase", category: "Cloud PG", note: "TLS Enforced" },
  { name: "Neon PG", category: "Cloud PG", note: "Serverless SSL" },
  { name: "ClickHouse", category: "OLAP", note: "Fast Columnar Read" },
  { name: "SQL Server", category: "SQL", note: "SQL / Windows Auth" },
  { name: "MariaDB", category: "SQL", note: "Fast Pool" },
  { name: "Redis", category: "In-Memory", note: "Pipeline Key Scan" },
  { name: "DuckDB", category: "Analytical", note: "File & Memory" },
  { name: "SQLite", category: "Embedded", note: "Local File Upload" },
];

const SAMPLE_BENCHMARKS = [
  { name: "HistGB + Ensemble", score: 94.2, cv: 93.8, gap: 0.4, best: true },
  { name: "Random Forest", score: 92.5, cv: 91.0, gap: 1.5, best: false },
  { name: "Extra Trees", score: 90.8, cv: 89.6, gap: 1.2, best: false },
  { name: "Logistic Reg", score: 84.6, cv: 84.2, gap: 0.4, best: false },
];

const FAQ_ITEMS = [
  {
    q: "What happens if my first AutoML model gets low accuracy or overfits?",
    a: "Agent 7 checks generalization gap and CV accuracy against strict fit criteria. If a baseline underperforms, it automatically runs Optuna tuning, tries RobustScaler + feature pruning + class balancing, and can escalate to alternative algorithms or a Voting Ensemble—keeping only improvements that beat previous CV scores.",
  },
  {
    q: "How does the pre-upload validation checklist protect against bad or unsafe files?",
    a: "Every upload automatically runs an 8-point check before processing: verifying supported formats (CSV, XLSX, XLS, JSON, Parquet, TXT), checking for encrypted/corrupted files, enforcing size limits, inspecting readable schema, blocking executables/scripts, warning separately on audio/video media files, and scanning for sensitive PII columns.",
  },
  {
    q: "How do the 11 MCP database connectors keep credentials secure?",
    a: "Credentials are encrypted at rest with your configured application key, scoped to your session owner token, never returned in API responses or logs, constrained by SSRF host checks, and executed in read-only SQL mode over non-blocking MCP worker threads.",
  },
  {
    q: "Can I undo data cleaning steps and reproduce the pipeline later?",
    a: "Yes. Every step records a SHA-256 dataset snapshot and audit event. Open the Lineage & Audit drawer on any analysis page to revert the last cleaning step or export the exact transformation steps as a JSON or Python recipe.",
  },
];

export default function Home() {
  const [selectedAgent, setSelectedAgent] = useState(AGENTS[0]);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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
      { threshold: 0.1, rootMargin: '0px 0px -40px 0px' }
    );

    els.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  // Interactive Sandbox State
  const [nullThreshold, setNullThreshold] = useState(15);
  const [outlierSensitivity, setOutlierSensitivity] = useState(2.5);
  const [simulatedQuestion, setSimulatedQuestion] = useState("Which feature drives predictions most?");
  const [simulatedAnswer, setSimulatedAnswer] = useState<string | null>(null);
  const [isSimulatingChat, setIsSimulatingChat] = useState(false);

  const penalty =
    (nullThreshold > 20 ? (nullThreshold - 20) * 0.8 : 0) +
    (outlierSensitivity < 2.0 ? (2.0 - outlierSensitivity) * 12 : 0);
  const simulatedScore = Math.max(70, Math.min(100, Math.round(98 - penalty)));

  const handleSimulatedAsk = (q: string) => {
    setSimulatedQuestion(q);
    setIsSimulatingChat(true);
    setSimulatedAnswer(null);
    setTimeout(() => {
      if (q.includes("drive") || q.includes("feature")) {
        setSimulatedAnswer(
          "Verified Stats: Local Counterfactual XAI ranks 'Account_Tenure' (+38.4% impact) and 'Monthly_Spend' (+29.1%) as top prediction drivers with 0 detected leakage."
        );
      } else {
        setSimulatedAnswer(
          "Verified Anomaly Scan: Isolation Forest flagged 4 multivariate rows (e.g. Transaction_Amount +3.8 sigma above median) with deterministic z-score reasons."
        );
      }
      setIsSimulatingChat(false);
    }, 450);
  };

  return (
    <div className="min-h-screen bg-white text-gray-900 font-sans selection:bg-blue-500/20 selection:text-blue-900">
      {/* 1. TOP ANNOUNCEMENT BAR */}
      <div className="bg-gradient-to-r from-blue-600 via-indigo-600 to-emerald-600 text-white text-xs font-semibold py-2 px-4 text-center tracking-wide flex flex-wrap items-center justify-center gap-2">
        <span className="bg-white/20 text-white px-2.5 py-0.5 rounded-full text-[11px] uppercase tracking-wider backdrop-blur-sm">
          MCP + AutoML Studio
        </span>
        <span>Auditable 8-Agent Analytics, 11 Database Connectors &amp; Auto-Retrain ML</span>
        <Link href="/analysis" className="underline font-bold hover:text-blue-100 ml-1 inline-flex items-center gap-1">
          Open Analysis Studio <ArrowRight className="w-3 h-3" />
        </Link>
      </div>

      {/* 2. STICKY NAVIGATION BAR WITH CUSTOM BRAND LOGO */}
      <header className="sticky top-0 z-40 bg-white/85 backdrop-blur-xl border-b border-gray-200/80 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <Link href="/" aria-label="DataLens AI Home">
            <DataLensLogo size="md" showTagline={true} />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-semibold text-gray-600">
            <a href="#mcp-connectors" className="hover:text-blue-600 transition-colors">11 MCP Databases</a>
            <a href="#security-audit" className="hover:text-blue-600 transition-colors">Quality &amp; Security</a>
            <a href="#sandbox" className="hover:text-blue-600 transition-colors">Live Sandbox</a>
            <a href="#agent-pipeline" className="hover:text-blue-600 transition-colors">8-Agent Pipeline</a>
            <a href="#faq" className="hover:text-blue-600 transition-colors">FAQ</a>
          </nav>

          <div className="hidden md:flex items-center gap-3">
            <Link
              href="/analysis"
              className="px-5 py-2.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold rounded-xl shadow-md shadow-blue-500/20 hover:shadow-lg transition-all inline-flex items-center gap-1.5 group"
            >
              <span>Launch Studio</span>
              <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition-transform" />
            </Link>
          </div>

          <button
            type="button"
            className="md:hidden p-2 rounded-xl text-gray-600 hover:bg-gray-100"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label="Toggle Navigation"
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="md:hidden border-t border-gray-100 bg-white px-4 py-4 space-y-3 text-sm font-semibold text-gray-700">
            <a href="#mcp-connectors" onClick={() => setMobileMenuOpen(false)} className="block py-1.5">11 MCP Databases</a>
            <a href="#security-audit" onClick={() => setMobileMenuOpen(false)} className="block py-1.5">Quality &amp; Security</a>
            <a href="#sandbox" onClick={() => setMobileMenuOpen(false)} className="block py-1.5">Live Sandbox</a>
            <a href="#agent-pipeline" onClick={() => setMobileMenuOpen(false)} className="block py-1.5">8-Agent Pipeline</a>
            <Link
              href="/analysis"
              className="w-full py-2.5 bg-blue-600 text-white rounded-xl font-bold flex items-center justify-center gap-2"
            >
              <span>Launch Studio</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        )}
      </header>

      {/* 3. HERO SECTION */}
      <section className="relative pt-14 pb-20 overflow-hidden bg-gradient-to-b from-slate-50 via-white to-blue-50/30 border-b border-gray-200">
        <div className="absolute top-0 left-1/2 -translate-x-1/2 w-full max-w-6xl h-96 bg-gradient-to-tr from-blue-200/25 via-indigo-100/35 to-emerald-200/25 blur-3xl -z-10 rounded-full pointer-events-none" />

        <div className="relative z-10 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 text-center animate-fade-up">
          <style>{`
            @keyframes dlFadeSlideUp {
              0% {
                opacity: 0;
                transform: translateY(28px) scale(0.98);
              }
              100% {
                opacity: 1;
                transform: translateY(0) scale(1);
              }
            }
            .dl-reveal {
              animation: dlFadeSlideUp 0.8s cubic-bezier(0.22, 1, 0.36, 1) both;
            }
            .dl-delay-1 { animation-delay: 0.15s; }
            .dl-delay-2 { animation-delay: 0.30s; }
            .dl-delay-3 { animation-delay: 0.45s; }
            .dl-delay-4 { animation-delay: 0.60s; }
            .dl-delay-5 { animation-delay: 0.75s; }
            .dl-scroll-reveal {
              opacity: 0;
              transform: translateY(32px);
              transition: opacity 0.75s cubic-bezier(0.22, 1, 0.36, 1), transform 0.75s cubic-bezier(0.22, 1, 0.36, 1);
            }
            .dl-scroll-reveal.is-visible {
              opacity: 1;
              transform: translateY(0);
            }
            @media (prefers-reduced-motion: reduce) {
              .dl-reveal, .dl-scroll-reveal {
                opacity: 1;
                transform: none;
                animation: none;
                transition: none;
              }
            }
          `}</style>
          <div className="dl-reveal inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-blue-50 border border-blue-200 text-blue-800 text-xs font-bold uppercase tracking-wider mb-7 shadow-xs">
            <Sparkles className="w-3.5 h-3.5 text-blue-600 animate-spin" style={{ animationDuration: '5s' }} />
            <span>Tool-Grounded Multi-Agent Data Intelligence</span>
          </div>

          <h1 className="dl-reveal dl-delay-1 text-4xl sm:text-6xl font-black text-[#1E1B4B] tracking-tight leading-[1.08] max-w-5xl mx-auto mb-6">
            Turn Raw Tables, Web &amp; Databases Into
            <span
              className="block bg-clip-text text-transparent mt-1.5"
              style={{ backgroundImage: 'linear-gradient(135deg, #00D4FF 0%, #0066FF 50%, #8B5CF6 100%)' }}
            >
              Auditable Insights &amp; Verified Models
            </span>
          </h1>

          <p className="dl-reveal dl-delay-2 text-base sm:text-xl text-slate-600 max-w-3xl mx-auto mb-9 leading-relaxed">
            Upload files, connect <strong className="text-[#1E1B4B] font-semibold">11 SQL &amp; NoSQL databases via MCP</strong>, or collect real tabular web datasets. <strong className="text-[#1E1B4B] font-semibold">8 coordinated agents</strong> handle validation, 5D cleaning, forecasting, Auto-Retrain ML, interactive <code className="font-mono text-sm text-[#0066FF]">.ipynb</code> notebooks, and executive reports.
          </p>

          {/* Supported Format & Connector Pills */}
          <div className="dl-reveal dl-delay-3 flex flex-wrap items-center justify-center gap-2 mb-9 text-xs font-semibold text-slate-700">
            {['CSV / XLSX / Parquet', '11 MCP Databases', 'AI SQL Copilot', 'Web Data Collector', 'Forecasting', 'Notebook (.ipynb)', 'Model Bundle (.zip)'].map((tag) => (
              <span key={tag} className="px-3.5 py-1.5 rounded-full bg-white border border-blue-100 shadow-2xs hover:border-[#0066FF]/40 hover:-translate-y-0.5 transition-all">
                {tag}
              </span>
            ))}
          </div>

          {/* Primary CTAs */}
          <div className="dl-reveal dl-delay-4 flex flex-col sm:flex-row items-center justify-center gap-4 mb-14">
            <Link
              href="/analysis"
              className="relative overflow-hidden w-full sm:w-auto px-9 py-4 text-white text-base font-bold rounded-2xl shadow-lg shadow-blue-500/25 hover:shadow-xl transition-all transform hover:-translate-y-0.5 flex items-center justify-center gap-2 group"
              style={{ backgroundImage: 'linear-gradient(135deg, #0066FF 0%, #8B5CF6 100%)' }}
            >
              <span className="absolute inset-y-0 w-16 bg-white/20 skew-x-[-20deg] animate-shimmer-line pointer-events-none" />
              <span>Start Free Analysis</span>
              <ArrowRight className="w-5 h-5 group-hover:translate-x-1 transition-transform" />
            </Link>

            <a
              href="#agent-pipeline"
              className="w-full sm:w-auto px-8 py-4 bg-white hover:bg-gray-50 text-gray-700 hover:text-gray-900 text-base font-bold rounded-2xl border border-gray-300 shadow-sm transition-all flex items-center justify-center gap-2"
            >
              <Boxes className="w-5 h-5 text-indigo-600" />
              <span>Explore 8-Agent Workflow</span>
            </a>
          </div>

          {/* Interactive Optical Studio Showcase (Zero-text 3D Prism Art + Crisp Real Animated HTML UI Cards) */}
          <div className="dl-reveal dl-delay-5 max-w-5xl mx-auto bg-white border border-gray-200 rounded-3xl p-4 sm:p-6 shadow-2xl shadow-slate-200/70 text-left relative overflow-hidden group">
            <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-gray-100 px-2">
              <div className="flex items-center gap-3">
                <div className="flex space-x-1.5">
                  <div className="w-3 h-3 rounded-full bg-red-400" />
                  <div className="w-3 h-3 rounded-full bg-amber-400" />
                  <div className="w-3 h-3 rounded-full bg-emerald-400" />
                </div>
                <span className="text-xs font-mono font-bold text-gray-500">datalens.ai/analysis — Studio Workspace</span>
              </div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-3 py-1 rounded-full">
                <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                Deterministic Tools Ready
              </span>
            </div>

            <div className="mt-3">
              <Hero3DShowcase />
            </div>

            <div className="mt-4 bg-gradient-to-r from-blue-50/90 to-indigo-50/90 border border-blue-200/80 p-4 rounded-2xl flex flex-wrap items-center justify-between gap-4 text-xs font-semibold text-blue-900">
              <div className="flex items-center gap-2">
                <Zap className="w-4 h-4 text-blue-600 shrink-0" />
                <span>Every transformation requires human review &amp; saves verifiable history.</span>
              </div>
              <Link
                href="/analysis"
                className="px-5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl font-bold shadow-sm transition"
              >
                Upload or Connect DB &rarr;
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* 4. KEY PLATFORM METRICS & CAPABILITIES BENTO */}
      <section data-scroll-reveal className="dl-scroll-reveal py-14 bg-gradient-to-b from-white via-slate-50/50 to-white border-b border-gray-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-5 text-center mb-10">
            <div className="p-5 rounded-2xl bg-white border border-blue-100 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all">
              <div className="text-4xl font-black bg-clip-text text-transparent bg-gradient-to-r from-[#0066FF] to-[#00D4FF] tracking-tight">8</div>
              <div className="text-xs sm:text-sm font-bold text-[#1E1B4B] mt-1.5">Specialized Analytical Agents</div>
              <div className="text-[11px] text-slate-500 mt-0.5">Ingestion to Executive Reports</div>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-indigo-100 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all">
              <div className="text-4xl font-black bg-clip-text text-transparent bg-gradient-to-r from-[#3730A3] to-[#8B5CF6] tracking-tight">11</div>
              <div className="text-xs sm:text-sm font-bold text-[#1E1B4B] mt-1.5">MCP Database Connectors</div>
              <div className="text-[11px] text-slate-500 mt-0.5">MySQL, Postgres, Mongo, Redis &amp; more</div>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-emerald-100 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all">
              <div className="text-4xl font-black bg-clip-text text-transparent bg-gradient-to-r from-[#10B981] to-[#00D4FF] tracking-tight">5D</div>
              <div className="text-xs sm:text-sm font-bold text-[#1E1B4B] mt-1.5">Quality Intelligence &amp; Diff</div>
              <div className="text-[11px] text-slate-500 mt-0.5">Human-approved cleaning gates</div>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-violet-100 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all">
              <div className="text-4xl font-black bg-clip-text text-transparent bg-gradient-to-r from-[#8B5CF6] to-[#0066FF] tracking-tight">3-Stage</div>
              <div className="text-xs sm:text-sm font-bold text-[#1E1B4B] mt-1.5">Auto-Retrain &amp; Drift Guard</div>
              <div className="text-[11px] text-slate-500 mt-0.5">Self-healing ML &amp; SHA-256 lineage</div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <div className="p-5 rounded-2xl bg-white border border-slate-200/90 hover:border-[#0066FF]/40 shadow-xs hover:shadow-md transition-all">
              <div className="w-10 h-10 rounded-xl bg-blue-50 text-[#0066FF] flex items-center justify-center mb-3">
                <Database className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-extrabold text-[#1E1B4B]">Web Data Collector</h3>
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">
                Search multiple live web sources, preview columns, deduplicate rows, and import clean tabular datasets directly into Agent 1.
              </p>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-slate-200/90 hover:border-[#8B5CF6]/40 shadow-xs hover:shadow-md transition-all">
              <div className="w-10 h-10 rounded-xl bg-violet-50 text-[#8B5CF6] flex items-center justify-center mb-3">
                <Cpu className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-extrabold text-[#1E1B4B]">AI Notebook Studio</h3>
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">
                Run Python cells inline, export <code className="font-mono text-[11px] text-[#0066FF]">.ipynb</code> notebooks, and chat with Gemini or Mistral right inside the studio.
              </p>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-slate-200/90 hover:border-[#10B981]/40 shadow-xs hover:shadow-md transition-all">
              <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center mb-3">
                <Activity className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-extrabold text-[#1E1B4B]">Auto-Retrain &amp; XAI</h3>
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">
                Self-healing AutoML loop with cross-validation, overfitting checks, local feature explainability, and downloadable <code className="font-mono text-[11px] text-emerald-700">.zip</code> model bundles.
              </p>
            </div>
            <div className="p-5 rounded-2xl bg-white border border-slate-200/90 hover:border-[#00D4FF]/50 shadow-xs hover:shadow-md transition-all">
              <div className="w-10 h-10 rounded-xl bg-cyan-50 text-cyan-700 flex items-center justify-center mb-3">
                <BarChart3 className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-extrabold text-[#1E1B4B]">AI SQL &amp; Reports</h3>
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">
                Generate read-only SQL queries from plain English, forecast trends, and export executive PDF, PPTX, and CSV reports.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 5. 11 MCP DATABASE CONNECTORS SHOWCASE */}
      <section data-scroll-reveal id="mcp-connectors" className="dl-scroll-reveal py-20 bg-slate-50/70 border-b border-gray-200 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            <div className="lg:col-span-5 space-y-6">
              <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-700 text-xs font-bold uppercase tracking-wider">
                <Server className="w-3.5 h-3.5" />
                Unified Model Context Protocol
              </span>
              <h2 className="text-3xl sm:text-4xl font-black text-gray-900 tracking-tight">
                Connect Your Own Databases Securely via MCP
              </h2>
              <p className="text-gray-600 text-base leading-relaxed">
                Browse schemas, preview bounded rows, run validated read-only SQL/JSON queries, and import multiple tables straight into the 8-agent workflow via Polars—without leaving DataLens AI.
              </p>

              {/* Clean Zero-Text 3D MCP Hub Visual */}
              <div className="relative h-56 w-full rounded-3xl overflow-hidden border border-gray-200 bg-white shadow-sm group">
                <Image
                  src="/images/mcp_pipeline_v2.jpg"
                  alt="DataLens AI unified MCP database hub"
                  fill
                  className="object-cover object-center group-hover:scale-105 transition-transform duration-700"
                />
                <svg className="absolute inset-0 w-full h-full pointer-events-none opacity-60" viewBox="0 0 400 220" preserveAspectRatio="none">
                  <path d="M 35 190 Q 200 110 365 35" stroke="#2563EB" strokeWidth="2" fill="none" className="animate-flow-dash" />
                  <path d="M 35 35 Q 200 110 365 185" stroke="#10B981" strokeWidth="2" fill="none" className="animate-flow-dash" />
                </svg>
              </div>
            </div>

            <div className="lg:col-span-7 space-y-6">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                {MCP_DATABASES.map((db) => (
                  <div
                    key={db.name}
                    className="p-4 rounded-2xl bg-white border border-gray-200 hover:border-blue-300 hover:shadow-md transition-all group"
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="font-bold text-sm text-gray-900 group-hover:text-blue-700 transition-colors">{db.name}</span>
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-slate-100 text-gray-600">{db.category}</span>
                    </div>
                    <p className="text-[11px] text-gray-500 font-medium">{db.note}</p>
                  </div>
                ))}
              </div>

              <div className="p-4 rounded-2xl bg-white border border-gray-200 flex flex-wrap items-center justify-between gap-4 text-xs">
                <div className="flex flex-wrap items-center gap-4 text-gray-700 font-semibold">
                  <span className="inline-flex items-center gap-1.5"><Lock className="w-4 h-4 text-emerald-600" /> Encrypted Configs</span>
                  <span className="inline-flex items-center gap-1.5"><ShieldCheck className="w-4 h-4 text-blue-600" /> Read-Only Guard</span>
                  <span className="inline-flex items-center gap-1.5"><Zap className="w-4 h-4 text-indigo-600" /> Parallel Polars Import</span>
                </div>
                <Link href="/analysis" className="font-bold text-blue-600 hover:text-blue-700 inline-flex items-center gap-1">
                  Connect Database &rarr;
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 6. ENTERPRISE TRUST: VALIDATION, LINEAGE, XAI & DRIFT MONITORING */}
      <section data-scroll-reveal id="security-audit" className="dl-scroll-reveal py-20 bg-white border-b border-gray-200 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-14">
            <span className="text-xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-3 py-1 rounded-full uppercase tracking-wider">
              Built for Accuracy &amp; Auditability
            </span>
            <h2 className="text-3xl sm:text-4xl font-black text-gray-900 tracking-tight mt-3">
              Zero Blind Trust. Every Result Is Checkable.
            </h2>
            <p className="text-gray-600 text-base mt-2">
              Designed around deterministic execution, explicit human approval gates, and verifiable provenance from upload to trained model.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
            <div className="p-6 rounded-3xl border border-gray-200 bg-slate-50/50 hover:bg-white hover:shadow-lg transition-all">
              <div className="w-11 h-11 rounded-2xl bg-blue-100 text-blue-700 flex items-center justify-center mb-4">
                <FileCheck2 className="w-5 h-5" />
              </div>
              <h3 className="text-base font-bold text-gray-900 mb-2">8-Point Pre-Upload Gate</h3>
              <p className="text-xs text-gray-600 leading-relaxed">
                Blocks disguised executables, encrypted/corrupt spreadsheets, and media files before ingestion while highlighting sensitive PII columns.
              </p>
            </div>

            <div className="p-6 rounded-3xl border border-gray-200 bg-slate-50/50 hover:bg-white hover:shadow-lg transition-all">
              <div className="w-11 h-11 rounded-2xl bg-indigo-100 text-indigo-700 flex items-center justify-center mb-4">
                <GitBranch className="w-5 h-5" />
              </div>
              <h3 className="text-base font-bold text-gray-900 mb-2">Version Lineage &amp; Recipe</h3>
              <p className="text-xs text-gray-600 leading-relaxed">
                Tracks SHA-256 dataset versions and human approvals across agents with 1-click Undo Cleaning and downloadable JSON/Python replay scripts.
              </p>
            </div>

            <div className="p-6 rounded-3xl border border-gray-200 bg-slate-50/50 hover:bg-white hover:shadow-lg transition-all">
              <div className="w-11 h-11 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mb-4">
                <Activity className="w-5 h-5" />
              </div>
              <h3 className="text-base font-bold text-gray-900 mb-2">Local XAI &amp; Drift Monitor</h3>
              <p className="text-xs text-gray-600 leading-relaxed">
                Explains individual predictions with counterfactual feature impacts and monitors new CSV batches for PSI &amp; KS distribution drift.
              </p>
            </div>

            <div className="p-6 rounded-3xl border border-gray-200 bg-slate-50/50 hover:bg-white hover:shadow-lg transition-all">
              <div className="w-11 h-11 rounded-2xl bg-purple-100 text-purple-700 flex items-center justify-center mb-4">
                <ShieldCheck className="w-5 h-5" />
              </div>
              <h3 className="text-base font-bold text-gray-900 mb-2">Numeric Grounding Check</h3>
              <p className="text-xs text-gray-600 leading-relaxed">
                Verifies numbers cited in Agent 4 and Agent 8 AI narratives against computed datasets so unsupported numbers are immediately flagged.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 7. INTERACTIVE LIVE SANDBOX SIMULATOR */}
      <section data-scroll-reveal id="sandbox" className="dl-scroll-reveal py-20 bg-gradient-to-b from-white to-gray-50/80 border-b border-gray-200 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-14">
            <span className="text-xs font-bold text-indigo-700 bg-indigo-50 border border-indigo-200 px-3 py-1 rounded-full uppercase tracking-wider">
              Interactive Preview
            </span>
            <h2 className="text-3xl sm:text-4xl font-black text-gray-900 tracking-tight mt-3">
              Preview Quality Scoring, AutoML &amp; Q&amp;A
            </h2>
            <p className="text-gray-600 text-base mt-2">
              Interact with sample benchmark outputs, test quality sensitivity sliders, and inspect grounded AI insight examples.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
            <div className="lg:col-span-7 bg-white p-6 sm:p-8 rounded-3xl border border-gray-200 shadow-sm flex flex-col justify-between">
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <div>
                    <h3 className="text-lg font-bold text-gray-900 flex items-center gap-2">
                      <BarChart3 className="w-5 h-5 text-blue-600" />
                      AutoML Model Leaderboard (5-Fold CV)
                    </h3>
                    <p className="text-xs text-gray-500 mt-0.5">Sample comparison with Generalization Gap &amp; Auto-Retrain selection</p>
                  </div>
                  <span className="text-xs font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 px-2.5 py-1 rounded-full">
                    Champion: HistGB + Ensemble
                  </span>
                </div>

                <div className="h-64 w-full mt-4">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={SAMPLE_BENCHMARKS} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                      <XAxis dataKey="name" stroke="#64748b" fontSize={12} tickLine={false} />
                      <YAxis domain={[75, 100]} stroke="#64748b" fontSize={12} tickLine={false} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#ffffff', borderRadius: '12px', border: '1px solid #e2e8f0' }}
                        formatter={(value) => [`${String(value ?? '')}% CV Accuracy`, 'Score']}
                      />
                      <Bar dataKey="score" radius={[8, 8, 0, 0]}>
                        {SAMPLE_BENCHMARKS.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.best ? '#10b981' : '#3b82f6'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-4 border-t border-gray-100 text-xs mt-4">
                {SAMPLE_BENCHMARKS.map((m, i) => (
                  <div key={i} className="bg-gray-50 p-2.5 rounded-xl border border-gray-200 text-center">
                    <span className="font-bold text-gray-800 block truncate">{m.name}</span>
                    <span className="text-blue-600 font-bold font-mono">{m.score}%</span>
                    <span className="text-[10px] text-gray-400 block">Gap: +{m.gap}%</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="lg:col-span-5 space-y-6">
              <div className="bg-white p-6 rounded-3xl border border-gray-200 shadow-sm">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-base font-bold text-gray-900 flex items-center gap-2">
                    <SlidersHorizontal className="w-4 h-4 text-indigo-600" />
                    Interactive Quality Threshold Simulator
                  </h3>
                  <div className="text-xl font-black text-emerald-600 font-mono">
                    {simulatedScore}/100
                  </div>
                </div>

                <div className="space-y-4 text-xs font-semibold text-gray-700">
                  <div>
                    <div className="flex justify-between mb-1 text-gray-600">
                      <span>Missing Value Tolerance:</span>
                      <span className="font-mono text-gray-900">{nullThreshold}%</span>
                    </div>
                    <input
                      type="range"
                      min="5"
                      max="40"
                      value={nullThreshold}
                      onChange={(e) => setNullThreshold(Number(e.target.value))}
                      className="w-full accent-blue-600 cursor-pointer"
                    />
                  </div>

                  <div>
                    <div className="flex justify-between mb-1 text-gray-600">
                      <span>Outlier Sensitivity Threshold:</span>
                      <span className="font-mono text-gray-900">{outlierSensitivity.toFixed(1)}σ</span>
                    </div>
                    <input
                      type="range"
                      min="1.5"
                      max="3.5"
                      step="0.1"
                      value={outlierSensitivity}
                      onChange={(e) => setOutlierSensitivity(Number(e.target.value))}
                      className="w-full accent-indigo-600 cursor-pointer"
                    />
                  </div>
                </div>

                <div className="mt-4 p-3 bg-emerald-50 text-emerald-800 rounded-xl text-xs font-medium border border-emerald-200 flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>Estimated Readiness: <strong>{simulatedScore >= 90 ? 'Optimal Grade A' : 'Good Grade B'}</strong></span>
                </div>
              </div>

              <div className="bg-white p-6 rounded-3xl border border-gray-200 shadow-sm">
                <h3 className="text-base font-bold text-gray-900 flex items-center gap-2 mb-3">
                  <Bot className="w-4 h-4 text-purple-600" />
                  Sample Grounded AI Insights
                </h3>

                <div className="flex flex-wrap gap-2 mb-3">
                  <button
                    type="button"
                    onClick={() => handleSimulatedAsk("Which feature drives predictions most?")}
                    className={`text-[11px] font-semibold p-2 rounded-lg transition border ${
                      simulatedQuestion.includes('feature') ? 'bg-blue-50 text-blue-700 border-blue-200' : 'bg-gray-100 hover:bg-blue-50 border-gray-200'
                    }`}
                  >
                    Local XAI Drivers?
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSimulatedAsk("Show multivariate anomalies found")}
                    className={`text-[11px] font-semibold p-2 rounded-lg transition border ${
                      simulatedQuestion.includes('anomalies') ? 'bg-blue-50 text-blue-700 border-blue-200' : 'bg-gray-100 hover:bg-blue-50 border-gray-200'
                    }`}
                  >
                    Multivariate Anomalies?
                  </button>
                </div>

                <div className="p-3.5 bg-gray-50 rounded-2xl border border-gray-200 text-xs text-gray-800 leading-relaxed min-h-[68px] flex items-center">
                  {isSimulatingChat ? (
                    <div className="flex items-center gap-2 text-gray-500 animate-pulse font-medium">
                      <div className="w-2 h-2 rounded-full bg-purple-600 animate-ping" />
                      Checking verified statistics...
                    </div>
                  ) : (
                    <div>{simulatedAnswer || "Click a question above to inspect grounded AI output."}</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 8. INTERACTIVE 8-AGENT PIPELINE EXPLORER */}
      <section data-scroll-reveal id="agent-pipeline" className="dl-scroll-reveal py-20 bg-gray-50/70 border-b border-gray-200 scroll-mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-12">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-700 text-xs font-bold uppercase tracking-wider mb-3">
              End-to-End Orchestration
            </div>
            <h2 className="text-3xl sm:text-4xl font-black text-gray-900 tracking-tight">
              The 8 Collaborative AI Agents
            </h2>
            <p className="text-gray-600 text-base sm:text-lg mt-3">
              Select any stage below to inspect its deterministic analytical tools, safety gates, and outputs.
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-8">
            {AGENTS.map((agent) => {
              const isSelected = selectedAgent.id === agent.id;
              const IconComponent = agent.icon;
              return (
                <button
                  key={agent.id}
                  type="button"
                  onClick={() => setSelectedAgent(agent)}
                  className={`p-4 rounded-2xl border text-left transition-all duration-200 flex flex-col justify-between ${
                    isSelected
                      ? 'bg-white border-blue-600 shadow-md ring-2 ring-blue-500/20 transform -translate-y-1'
                      : 'bg-white/85 border-gray-200 hover:bg-white hover:border-gray-300 hover:shadow-xs'
                  }`}
                >
                  <div className="flex items-center justify-between mb-3">
                    <div className={`w-9 h-9 rounded-xl flex items-center justify-center transition-colors ${isSelected ? 'bg-blue-600 text-white' : 'bg-gray-100 text-gray-700'}`}>
                      <IconComponent className="w-5 h-5" />
                    </div>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${isSelected ? 'bg-blue-100 text-blue-800' : 'bg-gray-100 text-gray-600'}`}>
                      Agent {agent.id}
                    </span>
                  </div>
                  <div>
                    <h3 className={`text-sm font-bold truncate ${isSelected ? 'text-blue-900' : 'text-gray-900'}`}>
                      {agent.name.split(':')[1]}
                    </h3>
                    <p className="text-[11px] text-gray-500 mt-0.5 truncate">{agent.tag}</p>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="bg-white border border-gray-200 rounded-3xl p-6 sm:p-10 shadow-lg relative overflow-hidden">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
              <div className="lg:col-span-7 space-y-6">
                <div className="flex flex-wrap items-center gap-3">
                  <span className={`px-3 py-1 rounded-full text-xs font-bold border ${selectedAgent.bgColor}`}>
                    {selectedAgent.badge}
                  </span>
                  <span className="text-xs font-mono font-semibold text-gray-400">Step {selectedAgent.id} of 8</span>
                </div>

                <h3 className="text-2xl sm:text-3xl font-extrabold text-gray-900">
                  {selectedAgent.name}
                </h3>

                <p className="text-gray-600 text-base leading-relaxed">
                  {selectedAgent.description}
                </p>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2">
                  {selectedAgent.metrics.map((m, i) => (
                    <div key={i} className="bg-gray-50 p-3.5 rounded-xl border border-gray-200">
                      <span className="text-[11px] uppercase font-semibold text-gray-500 block mb-0.5">{m.label}</span>
                      <span className="text-sm font-bold text-gray-900 block">{m.val}</span>
                    </div>
                  ))}
                </div>

                <div className="pt-2">
                  <Link
                    href="/analysis"
                    className="px-6 py-3 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-sm font-bold shadow-md transition inline-flex items-center gap-2"
                  >
                    <span>Start in Analysis Studio</span>
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                </div>
              </div>

              <div className="lg:col-span-5 bg-slate-900 text-slate-100 rounded-2xl p-6 border border-slate-800 shadow-inner font-mono text-xs">
                <div className="flex items-center justify-between pb-3 mb-4 border-b border-slate-800">
                  <div className="flex items-center gap-2">
                    <div className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse" />
                    <span className="text-slate-400 font-bold uppercase tracking-wider">Deterministic Trace</span>
                  </div>
                  <span className="text-[10px] text-slate-500">Agent {selectedAgent.id}/8</span>
                </div>

                <div className="space-y-3">
                  <div className="text-emerald-400 font-bold">
                    ✓ STATUS: {selectedAgent.sampleOutput.action}
                  </div>
                  <div className="bg-slate-950 p-4 rounded-xl border border-slate-800 text-slate-300 leading-relaxed font-sans text-xs">
                    {selectedAgent.sampleOutput.details}
                  </div>
                  <div className="text-[11px] text-slate-500 pt-2 flex items-center justify-between">
                    <span>Audit Gate: ENABLED</span>
                    <span className="text-emerald-400 font-bold">Reproducible</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 9. WORKFLOW STARTER CARDS */}
      <section data-scroll-reveal className="dl-scroll-reveal py-20 bg-white border-b border-gray-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-14">
            <span className="text-xs font-bold text-blue-700 bg-blue-50 border border-blue-200 px-3 py-1 rounded-full uppercase tracking-wider">
              Ready-to-Run Studio
            </span>
            <h2 className="text-3xl sm:text-4xl font-black text-gray-900 tracking-tight mt-3">
              Analyze Files, Databases, or Demo Datasets
            </h2>
            <p className="text-gray-600 text-base mt-2">
              Jump directly into DataLens Studio with your own tabular files, live DB tables, or built-in sample datasets.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 max-w-5xl mx-auto">
            <div className="bg-white p-6 rounded-2xl border border-gray-200 shadow-sm hover:shadow-md transition">
              <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center mb-4">
                <BarChart3 className="w-5 h-5" />
              </div>
              <h3 className="text-lg font-bold text-gray-900 mb-2">E-Commerce &amp; Retail Sales</h3>
              <p className="text-xs text-gray-600 mb-6 leading-relaxed">
                Evaluate multi-table order &amp; customer joins, correlation heatmaps, time-series spikes, and revenue forecasts.
              </p>
              <Link
                href="/analysis"
                className="w-full py-2.5 bg-gray-100 hover:bg-blue-600 hover:text-white text-gray-900 text-xs font-bold rounded-xl transition flex items-center justify-center gap-1"
              >
                Open E-Commerce Workflow &rarr;
              </Link>
            </div>

            <div className="bg-white p-6 rounded-2xl border border-gray-200 shadow-sm hover:shadow-md transition">
              <div className="w-10 h-10 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center mb-4">
                <Activity className="w-5 h-5" />
              </div>
              <h3 className="text-lg font-bold text-gray-900 mb-2">Healthcare &amp; Diagnostics</h3>
              <p className="text-xs text-gray-600 mb-6 leading-relaxed">
                Run ANOVA/T-tests, Isolation Forest outlier discovery, numeric domain checks, and clinical classification models.
              </p>
              <Link
                href="/analysis"
                className="w-full py-2.5 bg-gray-100 hover:bg-blue-600 hover:text-white text-gray-900 text-xs font-bold rounded-xl transition flex items-center justify-center gap-1"
              >
                Open Healthcare Workflow &rarr;
              </Link>
            </div>

            <div className="bg-white p-6 rounded-2xl border border-gray-200 shadow-sm hover:shadow-md transition">
              <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center mb-4">
                <ShieldCheck className="w-5 h-5" />
              </div>
              <h3 className="text-lg font-bold text-gray-900 mb-2">Customer Churn &amp; Finance</h3>
              <p className="text-xs text-gray-600 mb-6 leading-relaxed">
                Audit target leakage, trigger class-balanced Auto-Retrain when accuracy lags, and monitor PSI/KS drift on new data.
              </p>
              <Link
                href="/analysis"
                className="w-full py-2.5 bg-gray-100 hover:bg-blue-600 hover:text-white text-gray-900 text-xs font-bold rounded-xl transition flex items-center justify-center gap-1"
              >
                Open Finance Workflow &rarr;
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* 10. FAQ ACCORDION */}
      <section data-scroll-reveal id="faq" className="dl-scroll-reveal py-20 bg-gray-50/70 border-b border-gray-200 scroll-mt-16">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-12">
            <h2 className="text-3xl font-black text-gray-900 tracking-tight">Frequently Asked Questions</h2>
            <p className="text-gray-600 text-sm mt-2">Core questions about validation, MCP security, AutoML retraining, and auditability.</p>
          </div>

          <div className="space-y-4">
            {FAQ_ITEMS.map((item, index) => {
              const isOpen = openFaq === index;
              return (
                <div key={index} className="bg-white rounded-2xl border border-gray-200 shadow-xs overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setOpenFaq(isOpen ? null : index)}
                    className="w-full p-5 text-left font-bold text-gray-900 flex justify-between items-center text-sm sm:text-base hover:bg-gray-50/80 transition"
                  >
                    <span>{item.q}</span>
                    <ChevronDown className={`w-5 h-5 text-gray-400 transition-transform duration-200 ${isOpen ? 'rotate-180 text-blue-600' : ''}`} />
                  </button>
                  {isOpen && (
                    <div className="px-5 pb-5 text-sm text-gray-600 leading-relaxed border-t border-gray-100 pt-3 bg-gray-50/30">
                      {item.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* 11. FINAL CALL TO ACTION */}
      <section
        className="py-20 text-white text-center relative overflow-hidden"
        style={{ backgroundImage: 'linear-gradient(135deg, #1E1B4B 0%, #0066FF 52%, #8B5CF6 100%)' }}
      >
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
          <h2 className="text-3xl sm:text-5xl font-black tracking-tight mb-6">
            From Raw Data to Verified Intelligence
          </h2>
          <p className="text-lg text-blue-100 max-w-2xl mx-auto mb-10 leading-relaxed">
            Upload a file or connect your database in DataLens Studio—with full lineage, human approval gates, and reproducible exports.
          </p>
          <Link
            href="/analysis"
            className="inline-flex items-center gap-2 px-10 py-4 bg-white text-blue-700 hover:bg-gray-100 text-base font-extrabold rounded-2xl shadow-xl transition-all transform hover:scale-105"
          >
            <span>Open DataLens Studio</span>
            <ArrowRight className="w-5 h-5" />
          </Link>
        </div>
      </section>

      {/* 12. BRANDED FOOTER */}
      <footer className="bg-white border-t border-gray-200 py-12 text-sm text-gray-500">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-6">
          <DataLensLogo size="sm" showTagline={true} animated={false} />
          <div className="flex flex-wrap items-center justify-center gap-5 text-xs font-medium text-gray-600">
            <Link href="/analysis" className="hover:text-blue-600">Analysis Studio</Link>
            <span>•</span>
            <a href="#mcp-connectors" className="hover:text-blue-600">11 MCP Connectors</a>
            <span>•</span>
            <a href="#agent-pipeline" className="hover:text-blue-600">8-Agent Architecture</a>
            <span>•</span>
            <span className="text-emerald-600 font-semibold inline-flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
              All Systems Operational
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
}
