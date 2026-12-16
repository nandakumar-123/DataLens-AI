'use client';

import React, { useEffect, useRef } from 'react';

export default function Hero3DShowcase() {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const rootEl = rootRef.current;
    if (!rootEl) return;

    const rig = rootEl.querySelector<HTMLElement>('#dlCameraRig');
    const canvas = rootEl.querySelector<HTMLCanvasElement>('#dlFxCanvas');
    const inputSources = rootEl.querySelector<HTMLElement>('#dlInputSources');
    const spreadsheetPanel = rootEl.querySelector<HTMLElement>('#dlSpreadsheetPanel');
    const aiHubPanel = rootEl.querySelector<HTMLElement>('#dlAiHubPanel');
    const chartsPanel = rootEl.querySelector<HTMLElement>('#dlChartsPanel');
    const verifyPanel = rootEl.querySelector<HTMLElement>('#dlVerifyPanel');
    const ringProgress = rootEl.querySelector<SVGCircleElement>('#dlRingProgress');
    const metricVal = rootEl.querySelector<HTMLElement>('#dlMetricVal');
    const phaseLabel = rootEl.querySelector<HTMLElement>('#dlPhaseLabel');
    const timeLabel = rootEl.querySelector<HTMLElement>('#dlTimeLabel');
    const replayBtn = rootEl.querySelector<HTMLButtonElement>('#dlReplayBtn');
    const pauseBtn = rootEl.querySelector<HTMLButtonElement>('#dlPauseBtn');

    if (
      !rig || !canvas || !inputSources || !spreadsheetPanel ||
      !aiHubPanel || !chartsPanel || !verifyPanel || !ringProgress ||
      !metricVal || !phaseLabel || !timeLabel || !replayBtn || !pauseBtn
    ) {
      return;
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const cells = Array.from(rootEl.querySelectorAll<HTMLElement>('#dlSheetGrid .dl-cell:not(.head)'));
    const evidenceCells = Array.from(rootEl.querySelectorAll<HTMLElement>('#dlSheetGrid .dl-cell[data-evidence]'));
    const bars = Array.from(rootEl.querySelectorAll<HTMLElement>('#dlBars3d .dl-bar-col'));
    const fills = Array.from(rootEl.querySelectorAll<HTMLElement>('.dl-t-fill'));
    const steps = Array.from(rootEl.querySelectorAll<HTMLButtonElement>('.dl-t-step'));

    const TOTAL_MS = 10000;
    let elapsed = 0;
    let playing = true;
    let rafId: number | null = null;
    let lastTs = performance.now();
    const mouse = { nx: 0, ny: 0 };
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let lastPhase = -1;
    let lastSecTenths = -1;
    let w = 0;
    let h = 0;

    interface AnchorPt { x: number; y: number }
    let cachedAnchors: {
      sheet: AnchorPt | null;
      hub: AnchorPt | null;
      charts: AnchorPt | null;
      verify: AnchorPt | null;
      cells: AnchorPt[];
    } | null = null;

    interface Particle {
      x: number; y: number; vx: number; vy: number; r: number; c: string; a: number;
    }
    let particles: Particle[] = [];

    const computeAnchors = () => {
      const rootRect = rootEl.getBoundingClientRect();
      const relCenter = (el: Element | null): AnchorPt | null => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return {
          x: r.left - rootRect.left + r.width / 2,
          y: r.top - rootRect.top + r.height / 2,
        };
      };
      cachedAnchors = {
        sheet: relCenter(spreadsheetPanel),
        hub: relCenter(aiHubPanel),
        charts: relCenter(chartsPanel),
        verify: relCenter(verifyPanel),
        cells: evidenceCells.map(relCenter).filter((p): p is AnchorPt => p !== null),
      };
    };

    const handleResize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = rootEl.clientWidth;
      h = rootEl.clientHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const isMobile = w < 768;
      const count = isMobile ? 16 : 36;
      const pColors = ['#3478F6', '#3730A3', '#8B5CF6', '#60A5FA'];
      const minX = isMobile ? w * 0.05 : w * 0.36;
      const maxX = w * 0.96;

      particles = Array.from({ length: count }, () => ({
        x: minX + Math.random() * Math.max(10, maxX - minX),
        y: h * (0.12 + Math.random() * 0.76),
        vx: (Math.random() - 0.5) * 1.1,
        vy: (Math.random() - 0.5) * 1.1,
        r: 1.6 + Math.random() * 2.2,
        c: pColors[Math.floor(Math.random() * pColors.length)],
        a: 0.35 + Math.random() * 0.45,
      }));

      computeAnchors();
    };

    const applyStageState = (ms: number) => {
      const sec = ms / 1000;
      const phase = sec < 2 ? 0 : sec < 4 ? 1 : sec < 6 ? 2 : sec < 8 ? 3 : 4;

      if (phase !== lastPhase) {
        lastPhase = phase;
        const labels = [
          '01 · DATA INPUT',
          '02 · CHARTS & EXPANSION',
          '03 · AI NETWORK',
          '04 · EVIDENCE & AUDIT',
          '05 · UNIFIED COMPOSITION',
        ];
        phaseLabel.textContent = labels[phase];

        inputSources.classList.toggle('visible', phase >= 0);
        spreadsheetPanel.classList.toggle('visible', phase >= 0);
        spreadsheetPanel.classList.toggle('expanded', phase >= 1);

        chartsPanel.classList.toggle('visible', phase >= 1);
        aiHubPanel.classList.toggle('visible', phase >= 2);
        aiHubPanel.classList.toggle('active-net', phase >= 2);
        verifyPanel.classList.toggle('visible', phase >= 3);
        verifyPanel.classList.toggle('verified', phase >= 3);

        cells.forEach((c, idx) => {
          c.classList.toggle('lit', phase >= 1 && idx % 4 === 1);
        });
        evidenceCells.forEach((c) => {
          c.classList.toggle('evidence-src', phase >= 3);
        });

        bars.forEach((b) => {
          if (phase < 1) b.style.height = '8px';
          else if (phase < 3) b.style.height = `${b.dataset.h1 || 30}px`;
          else b.style.height = `${b.dataset.h2 || 40}px`;
        });
        ringProgress.style.strokeDashoffset = phase >= 1 ? (phase >= 3 ? '14' : '26') : '81.68';
        metricVal.textContent = phase >= 3 ? '+24.9%' : '+18.7%';

        setTimeout(computeAnchors, 180);
      }

      rig.classList.toggle('loop-fade', sec >= 9.55);

      const tenths = Math.floor(sec * 10);
      if (tenths !== lastSecTenths) {
        lastSecTenths = tenths;
        timeLabel.textContent = `${sec.toFixed(1)}s`;
      }

      for (let i = 0; i < 5; i++) {
        const start = i * 2000;
        const end = (i + 1) * 2000;
        let ratio = 0;
        if (ms >= end) ratio = 1;
        else if (ms > start) ratio = (ms - start) / 2000;
        if (fills[i]) fills[i].style.transform = `scaleX(${ratio})`;
      }

      if (!reducedMotion) {
        const orbitY = Math.sin(sec * 0.63) * 3.8 + mouse.nx * 7;
        const orbitX = Math.cos(sec * 0.5) * 2.2 - mouse.ny * 5;
        const zoom = sec >= 8.0 ? 0.94 : sec < 1.8 ? 1.02 : 1.0;
        rig.style.transform = `scale(${zoom}) rotateY(${orbitY}deg) rotateX(${orbitX}deg)`;
      }
    };

    const drawCanvas = (ms: number) => {
      const sec = ms / 1000;
      ctx.clearRect(0, 0, w, h);

      const isMobile = w < 768;
      const minX = isMobile ? w * 0.04 : w * 0.36;
      const maxX = w * 0.97;
      const speedBoost = sec >= 4.0 && sec <= 6.2 ? 1.65 : 1.0;

      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        if (playing && !reducedMotion) {
          p.x += p.vx * speedBoost;
          p.y += p.vy * speedBoost;
          if (p.x < minX || p.x > maxX) p.vx *= -1;
          if (p.y < h * 0.08 || p.y > h * 0.92) p.vy *= -1;
        }
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.c;
        ctx.globalAlpha = p.a;
        ctx.fill();
      }

      ctx.lineWidth = 0.8;
      for (let i = 0; i < particles.length; i++) {
        for (let j = i + 1; j < particles.length; j++) {
          const dx = particles[i].x - particles[j].x;
          const dy = particles[i].y - particles[j].y;
          const d2 = dx * dx + dy * dy;
          if (d2 < 6400) {
            ctx.beginPath();
            ctx.moveTo(particles[i].x, particles[i].y);
            ctx.lineTo(particles[j].x, particles[j].y);
            ctx.strokeStyle = '#3478F6';
            ctx.globalAlpha = (1 - d2 / 6400) * 0.16;
            ctx.stroke();
          }
        }
      }

      const a = cachedAnchors;
      if (a && a.sheet && a.charts && sec >= 2.0) {
        ctx.save();
        ctx.lineWidth = 1.6;
        ctx.strokeStyle = '#3478F6';
        ctx.globalAlpha = 0.45;
        ctx.beginPath();
        ctx.moveTo(a.sheet.x + 80, a.sheet.y);
        ctx.bezierCurveTo(
          a.sheet.x + 140,
          a.sheet.y - 20,
          a.charts.x - 80,
          a.charts.y - 20,
          a.charts.x - 40,
          a.charts.y
        );
        ctx.stroke();
        ctx.restore();
      }

      if (a && a.verify && a.cells.length && sec >= 6.0) {
        ctx.save();
        ctx.lineWidth = 1.6;
        ctx.setLineDash([5, 4]);
        ctx.lineDashOffset = -sec * 24;
        ctx.strokeStyle = '#3478F6';
        ctx.globalAlpha = 0.72;
        a.cells.forEach((c) => {
          ctx.beginPath();
          ctx.moveTo(c.x, c.y);
          ctx.bezierCurveTo(
            c.x + 10,
            a.verify!.y - 45,
            a.verify!.x - 60,
            a.verify!.y - 10,
            a.verify!.x - 20,
            a.verify!.y
          );
          ctx.stroke();
        });
        ctx.restore();
      }

      ctx.globalAlpha = 1;
    };

    const loop = (now: number) => {
      const dt = Math.min(now - lastTs, 100);
      lastTs = now;
      if (playing) {
        elapsed = (elapsed + dt) % TOTAL_MS;
        applyStageState(elapsed);
      }
      drawCanvas(elapsed);
      rafId = requestAnimationFrame(loop);
    };

    const handleVisibility = () => {
      if (document.hidden) {
        if (rafId) {
          cancelAnimationFrame(rafId);
          rafId = null;
        }
      } else if (playing && !reducedMotion) {
        lastTs = performance.now();
        rafId = requestAnimationFrame(loop);
      }
    };

    const handleMouseMove = (e: MouseEvent) => {
      if (reducedMotion || w < 768) return;
      const rect = rootEl.getBoundingClientRect();
      mouse.nx = (e.clientX - rect.left) / rect.width - 0.5;
      mouse.ny = (e.clientY - rect.top) / rect.height - 0.5;
    };

    const onReplay = () => {
      elapsed = 0;
      lastPhase = -1;
      applyStageState(0);
      if (!reducedMotion) {
        playing = true;
        lastTs = performance.now();
        if (!rafId) rafId = requestAnimationFrame(loop);
      }
      pauseBtn.textContent = 'Pause';
      pauseBtn.setAttribute('aria-pressed', 'false');
    };

    const onPause = () => {
      if (playing) {
        playing = false;
        pauseBtn.textContent = 'Play';
        pauseBtn.setAttribute('aria-pressed', 'true');
      } else if (!reducedMotion) {
        playing = true;
        lastTs = performance.now();
        if (!rafId) rafId = requestAnimationFrame(loop);
        pauseBtn.textContent = 'Pause';
        pauseBtn.setAttribute('aria-pressed', 'false');
      }
    };

    const onStepClick = (e: Event) => {
      const btn = e.currentTarget as HTMLButtonElement;
      const ms = Number(btn.dataset.seek || 0);
      elapsed = Math.max(0, Math.min(TOTAL_MS - 1, ms));
      lastPhase = -1;
      applyStageState(elapsed);
      drawCanvas(elapsed);
    };

    handleResize();
    window.addEventListener('resize', handleResize, { passive: true });
    document.addEventListener('visibilitychange', handleVisibility);
    rootEl.addEventListener('mousemove', handleMouseMove, { passive: true });
    replayBtn.addEventListener('click', onReplay);
    pauseBtn.addEventListener('click', onPause);
    steps.forEach((s) => s.addEventListener('click', onStepClick));

    if (reducedMotion) {
      playing = false;
      elapsed = 8500;
      applyStageState(elapsed);
      drawCanvas(elapsed);
    } else {
      applyStageState(0);
      rafId = requestAnimationFrame(loop);
    }

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener('resize', handleResize);
      document.removeEventListener('visibilitychange', handleVisibility);
      rootEl.removeEventListener('mousemove', handleMouseMove);
      replayBtn.removeEventListener('click', onReplay);
      pauseBtn.removeEventListener('click', onPause);
      steps.forEach((s) => s.removeEventListener('click', onStepClick));
    };
  }, []);

  return (
    <div
      ref={rootRef}
      className="dl-hero-embed"
      aria-label="DataLens AI interactive 3D product showcase"
    >
      <style>{`
        .dl-hero-embed {
          --bg-white: #FFFFFF;
          --ice-blue: #EAF3FF;
          --electric-blue: #3478F6;
          --deep-indigo: #3730A3;
          --violet: #8B5CF6;
          --silver: #DCE6F2;
          --ink: #0B1221;
          --ink-muted: #475569;
          position: relative;
          width: 100%;
          min-height: 540px;
          border-radius: 18px;
          background: radial-gradient(circle at 72% 46%, var(--ice-blue) 0%, rgba(234, 243, 255, 0.5) 38%, var(--bg-white) 74%);
          display: grid;
          grid-template-columns: minmax(290px, 38%) 1fr;
          align-items: center;
          overflow: hidden;
          border: 1px solid #E2E8F0;
        }
        #dlFxCanvas {
          position: absolute;
          inset: 0;
          width: 100%;
          height: 100%;
          pointer-events: none;
          z-index: 1;
        }
        .dl-hero-copy {
          position: relative;
          z-index: 10;
          padding: 28px 20px 28px 32px;
          display: flex;
          flex-direction: column;
          gap: 16px;
        }
        .dl-phase-pill {
          align-self: flex-start;
          display: inline-flex;
          align-items: center;
          gap: 8px;
          padding: 5px 12px;
          border-radius: 999px;
          background: rgba(234, 243, 255, 0.92);
          border: 1px solid var(--silver);
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 11px;
          font-weight: 700;
          letter-spacing: 0.08em;
          text-transform: uppercase;
          color: var(--deep-indigo);
        }
        .dl-phase-dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: var(--electric-blue);
          box-shadow: 0 0 10px rgba(52, 120, 246, 0.75);
        }
        .dl-hero-title {
          font-size: clamp(22px, 2.4vw, 32px);
          font-weight: 800;
          line-height: 1.12;
          letter-spacing: -0.03em;
          color: var(--ink);
        }
        .dl-accent-text {
          background: linear-gradient(110deg, var(--electric-blue) 0%, var(--deep-indigo) 55%, var(--violet) 100%);
          -webkit-background-clip: text;
          background-clip: text;
          color: transparent;
        }
        .dl-subtitle {
          font-size: 14px;
          line-height: 1.55;
          color: var(--ink-muted);
          max-width: 360px;
        }
        .dl-cta-row {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 10px;
        }
        .dl-btn-primary {
          padding: 10px 18px;
          border-radius: 10px;
          border: none;
          background: linear-gradient(135deg, var(--electric-blue) 0%, var(--deep-indigo) 100%);
          color: #FFFFFF;
          font-size: 13px;
          font-weight: 700;
          cursor: pointer;
          box-shadow: 0 8px 20px rgba(52, 120, 246, 0.25);
          transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        .dl-btn-primary:hover {
          transform: translateY(-1px);
          box-shadow: 0 12px 24px rgba(55, 48, 163, 0.28);
        }
        .dl-btn-ghost {
          padding: 10px 16px;
          border-radius: 10px;
          border: 1px solid var(--silver);
          background: rgba(255, 255, 255, 0.9);
          color: var(--ink);
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          transition: border-color 0.2s ease, background 0.2s ease;
        }
        .dl-btn-ghost:hover {
          border-color: var(--electric-blue);
          background: var(--ice-blue);
        }
        .dl-timeline-bar {
          display: flex;
          align-items: center;
          gap: 7px;
          margin-top: 4px;
          width: 100%;
          max-width: 360px;
        }
        .dl-t-step {
          flex: 1;
          height: 8px;
          padding: 2px 0;
          border: none;
          background: transparent;
          cursor: pointer;
          display: flex;
          align-items: center;
        }
        .dl-t-track {
          width: 100%;
          height: 3.5px;
          border-radius: 999px;
          background: var(--silver);
          overflow: hidden;
        }
        .dl-t-fill {
          height: 100%;
          width: 100%;
          transform-origin: left center;
          transform: scaleX(0);
          background: linear-gradient(90deg, var(--electric-blue), var(--violet));
          will-change: transform;
        }
        .dl-t-label {
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 11px;
          color: var(--ink-muted);
          min-width: 36px;
          text-align: right;
          font-variant-numeric: tabular-nums;
        }
        .dl-stage-3d-wrap {
          position: relative;
          z-index: 5;
          width: 100%;
          height: 520px;
          perspective: 1300px;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .dl-camera-rig {
          position: relative;
          width: 610px;
          height: 500px;
          transform-style: preserve-3d;
          transition: opacity 0.45s ease;
          will-change: transform, opacity;
        }
        .dl-camera-rig.loop-fade {
          opacity: 0.18;
        }
        .dl-glass-panel {
          position: absolute;
          background: linear-gradient(145deg, rgba(255, 255, 255, 0.9) 0%, rgba(234, 243, 255, 0.7) 100%);
          border: 1px solid var(--silver);
          box-shadow: 0 18px 42px rgba(55, 48, 163, 0.09), 0 4px 12px rgba(52, 120, 246, 0.06), inset 0 1px 1px rgba(255, 255, 255, 0.95);
          backdrop-filter: blur(12px);
          border-radius: 14px;
          transform-style: preserve-3d;
          transition: opacity 0.6s cubic-bezier(0.22, 1, 0.36, 1), transform 0.7s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.4s ease;
        }
        .dl-input-sources {
          position: absolute;
          left: 8px;
          top: 90px;
          display: flex;
          flex-direction: column;
          gap: 10px;
          opacity: 0;
          transform: translateZ(20px) translateX(-16px);
          transition: opacity 0.55s ease, transform 0.6s cubic-bezier(0.22, 1, 0.36, 1);
        }
        .dl-input-sources.visible {
          opacity: 1;
          transform: translateZ(20px) translateX(0);
        }
        .dl-db-cylinder {
          width: 62px;
          height: 68px;
          border-radius: 12px;
          background: linear-gradient(180deg, rgba(234, 243, 255, 0.96) 0%, rgba(255, 255, 255, 0.85) 100%);
          border: 1px solid var(--silver);
          box-shadow: 0 10px 22px rgba(52, 120, 246, 0.14);
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 3px;
        }
        .dl-file-chip {
          padding: 5px 9px;
          border-radius: 8px;
          background: rgba(255, 255, 255, 0.94);
          border: 1px solid var(--silver);
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 9.5px;
          font-weight: 700;
          color: var(--deep-indigo);
          display: flex;
          align-items: center;
          gap: 5px;
        }
        .dl-file-dot {
          width: 6px;
          height: 6px;
          border-radius: 2px;
          background: var(--electric-blue);
        }
        .dl-spreadsheet-panel {
          left: 86px;
          top: 98px;
          width: 286px;
          padding: 12px;
          opacity: 0;
          transform: rotateY(-14deg) rotateX(8deg) translateZ(10px) scale(0.88);
        }
        .dl-spreadsheet-panel.visible {
          opacity: 1;
          transform: rotateY(-10deg) rotateX(6deg) translateZ(30px) scale(1);
        }
        .dl-spreadsheet-panel.expanded {
          transform: rotateY(-13deg) rotateX(7deg) translateZ(18px) translateX(-8px) scale(0.96);
        }
        .dl-sheet-head {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 7px;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 9.5px;
          font-weight: 700;
          color: var(--deep-indigo);
        }
        .dl-sheet-grid {
          display: grid;
          grid-template-columns: repeat(5, 1fr);
          gap: 3.5px;
        }
        .dl-cell {
          height: 20px;
          border-radius: 4px;
          background: rgba(255, 255, 255, 0.88);
          border: 1px solid var(--silver);
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 8.5px;
          color: var(--ink-muted);
          display: flex;
          align-items: center;
          justify-content: center;
          transition: all 0.35s ease;
        }
        .dl-cell.head {
          background: rgba(234, 243, 255, 0.92);
          color: var(--deep-indigo);
          font-weight: 700;
        }
        .dl-cell.lit {
          background: rgba(52, 120, 246, 0.16);
          border-color: var(--electric-blue);
          color: var(--deep-indigo);
          transform: translateZ(6px);
          box-shadow: 0 0 10px rgba(52, 120, 246, 0.25);
        }
        .dl-cell.evidence-src {
          background: rgba(139, 92, 246, 0.16);
          border-color: var(--violet);
          color: var(--deep-indigo);
          font-weight: 700;
          transform: translateZ(10px);
          box-shadow: 0 0 14px rgba(139, 92, 246, 0.32);
        }
        .dl-ai-hub-panel {
          left: 196px;
          top: 12px;
          width: 262px;
          height: 146px;
          padding: 10px;
          opacity: 0;
          transform: translateY(-14px) translateZ(40px) scale(0.88);
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
        }
        .dl-ai-hub-panel.visible {
          opacity: 1;
          transform: rotateX(5deg) translateZ(72px) scale(1);
        }
        .dl-hub-network {
          position: relative;
          width: 236px;
          height: 112px;
        }
        .dl-hub-core {
          position: absolute;
          left: 50%;
          top: 50%;
          width: 44px;
          height: 44px;
          transform: translate(-50%, -50%);
          border-radius: 50%;
          background: radial-gradient(circle, rgba(52, 120, 246, 0.25) 0%, rgba(139, 92, 246, 0.15) 65%, transparent 75%);
          border: 1.5px solid var(--electric-blue);
          display: flex;
          align-items: center;
          justify-content: center;
          box-shadow: 0 0 22px rgba(52, 120, 246, 0.3);
        }
        .dl-hub-orbit {
          position: absolute;
          inset: -7px;
          border-radius: 50%;
          border: 1px dashed rgba(139, 92, 246, 0.55);
          animation: dlSpinSlow 12s linear infinite;
        }
        .dl-agent-pill {
          position: absolute;
          padding: 2.5px 6.5px;
          border-radius: 999px;
          background: rgba(255, 255, 255, 0.95);
          border: 1px solid var(--silver);
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 8px;
          font-weight: 700;
          color: var(--deep-indigo);
          white-space: nowrap;
        }
        .dl-charts-panel {
          right: 8px;
          top: 158px;
          width: 248px;
          padding: 14px;
          opacity: 0;
          transform: rotateY(12deg) translateZ(30px) scale(0.88);
        }
        .dl-charts-panel.visible {
          opacity: 1;
          transform: rotateY(-8deg) rotateX(4deg) translateZ(65px) scale(1);
        }
        .dl-bars-3d {
          display: flex;
          align-items: flex-end;
          gap: 8px;
          height: 68px;
          padding: 6px 4px 4px;
          border-bottom: 1px solid var(--silver);
        }
        .dl-bar-col {
          flex: 1;
          border-radius: 5px 5px 2px 2px;
          background: linear-gradient(180deg, var(--electric-blue) 0%, var(--deep-indigo) 100%);
          box-shadow: 4px 6px 12px rgba(52, 120, 246, 0.22);
          height: 8px;
          transition: height 0.75s cubic-bezier(0.22, 1, 0.36, 1);
        }
        .dl-bar-col.violet {
          background: linear-gradient(180deg, var(--violet) 0%, var(--deep-indigo) 100%);
        }
        .dl-chart-metrics {
          display: flex;
          align-items: center;
          justify-content: space-between;
          margin-top: 10px;
        }
        .dl-ring-progress {
          transition: stroke-dashoffset 0.9s cubic-bezier(0.22, 1, 0.36, 1);
        }
        .dl-verify-panel {
          left: 142px;
          bottom: 18px;
          width: 312px;
          padding: 14px 16px;
          opacity: 0;
          transform: translateY(20px) translateZ(50px) scale(0.9);
        }
        .dl-verify-panel.visible {
          opacity: 1;
          transform: rotateX(4deg) translateZ(92px) scale(1);
        }
        .dl-verify-panel.verified {
          border-color: var(--electric-blue);
          box-shadow: 0 22px 48px rgba(52, 120, 246, 0.16), 0 0 22px rgba(139, 92, 246, 0.14);
        }
        .dl-verify-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
        }
        .dl-check-badge {
          width: 34px;
          height: 34px;
          border-radius: 50%;
          background: linear-gradient(135deg, var(--electric-blue) 0%, var(--violet) 100%);
          color: #FFFFFF;
          display: flex;
          align-items: center;
          justify-content: center;
          transform: scale(0.7);
          opacity: 0.3;
          transition: transform 0.55s cubic-bezier(0.34, 1.56, 0.64, 1), opacity 0.4s ease;
        }
        .dl-verify-panel.verified .dl-check-badge {
          transform: scale(1);
          opacity: 1;
        }
        .dl-audit-strip {
          margin-top: 8px;
          padding-top: 8px;
          border-top: 1px solid var(--silver);
          display: flex;
          justify-content: space-between;
          align-items: center;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 9px;
          color: var(--deep-indigo);
        }
        @keyframes dlSpinSlow {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @media (max-width: 1023px) {
          .dl-hero-embed {
            grid-template-columns: 1fr;
            min-height: auto;
            padding-bottom: 16px;
          }
          .dl-hero-copy {
            padding: 20px 24px;
          }
          .dl-stage-3d-wrap {
            height: 440px;
          }
        }
        @media (max-width: 767px) {
          .dl-stage-3d-wrap {
            height: 340px;
            perspective: 900px;
          }
          .dl-camera-rig {
            width: 100%;
            max-width: 350px;
            height: 330px;
          }
          .dl-input-sources, .dl-ai-hub-panel {
            display: none;
          }
          .dl-spreadsheet-panel {
            left: 8px;
            top: 12px;
            width: 200px;
            padding: 8px;
          }
          .dl-charts-panel {
            right: 8px;
            top: 96px;
            width: 180px;
            padding: 10px;
          }
          .dl-verify-panel {
            left: 8px;
            right: 8px;
            width: auto;
            bottom: 8px;
            padding: 10px 12px;
          }
        }
      `}</style>

      <canvas id="dlFxCanvas" aria-hidden="true" />

      <div className="dl-hero-copy">
        <div className="dl-phase-pill">
          <span className="dl-phase-dot" aria-hidden="true" />
          <span id="dlPhaseLabel">01 · DATA INPUT</span>
        </div>

        <h2 className="dl-hero-title">
          Turn raw data into <span className="dl-accent-text">verified intelligence</span>
        </h2>

        <p className="dl-subtitle">
          Ingest spreadsheets and databases, coordinate analytical workflows, and trace every insight back to auditable source evidence.
        </p>

        <div className="dl-cta-row">
          <button className="dl-btn-primary" type="button" id="dlReplayBtn">
            Replay 10s Launch
          </button>
          <button className="dl-btn-ghost" type="button" id="dlPauseBtn" aria-pressed="false">
            Pause
          </button>
        </div>

        <div className="dl-timeline-bar" role="group" aria-label="Animation timeline controls">
          <button className="dl-t-step" type="button" data-seek="0" aria-label="Stage 1: Data input">
            <div className="dl-t-track"><div className="dl-t-fill" /></div>
          </button>
          <button className="dl-t-step" type="button" data-seek="2000" aria-label="Stage 2: Charts emerge">
            <div className="dl-t-track"><div className="dl-t-fill" /></div>
          </button>
          <button className="dl-t-step" type="button" data-seek="4000" aria-label="Stage 3: AI intelligence network">
            <div className="dl-t-track"><div className="dl-t-fill" /></div>
          </button>
          <button className="dl-t-step" type="button" data-seek="6000" aria-label="Stage 4: Evidence and verification">
            <div className="dl-t-track"><div className="dl-t-fill" /></div>
          </button>
          <button className="dl-t-step" type="button" data-seek="8000" aria-label="Stage 5: Unified composition">
            <div className="dl-t-track"><div className="dl-t-fill" /></div>
          </button>
          <span className="dl-t-label" id="dlTimeLabel">0.0s</span>
        </div>
      </div>

      <div className="dl-stage-3d-wrap">
        <div className="dl-camera-rig" id="dlCameraRig">
          <div className="dl-input-sources" id="dlInputSources">
            <div className="dl-db-cylinder" title="Database Connection">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <ellipse cx="12" cy="5" rx="8" ry="3" stroke="#3478F6" strokeWidth="1.8" fill="#EAF3FF" />
                <path d="M4 5V19C4 20.66 7.58 22 12 22C16.42 22 20 20.66 20 19V5" stroke="#3730A3" strokeWidth="1.8" />
                <path d="M4 12C4 13.66 7.58 15 12 15C16.42 15 20 13.66 20 12" stroke="#3478F6" strokeWidth="1.5" />
              </svg>
              <span style={{ fontFamily: 'monospace', fontSize: 9, fontWeight: 700, color: '#3730A3' }}>SQL DB</span>
            </div>
            <div className="dl-file-chip"><span className="dl-file-dot" />CSV</div>
            <div className="dl-file-chip"><span className="dl-file-dot" style={{ background: '#8B5CF6' }} />XLSX</div>
          </div>

          <div className="dl-glass-panel dl-spreadsheet-panel" id="dlSpreadsheetPanel">
            <div className="dl-sheet-head">
              <span>EXAMPLE_METRICS.XLSX</span>
              <span style={{ color: '#3478F6' }}>SAMPLE</span>
            </div>
            <div className="dl-sheet-grid" id="dlSheetGrid">
              <div className="dl-cell head">ROW</div>
              <div className="dl-cell head">REV</div>
              <div className="dl-cell head">GROWTH</div>
              <div className="dl-cell head">Z-IDX</div>
              <div className="dl-cell head">STATE</div>

              <div className="dl-cell">R-01</div>
              <div className="dl-cell">48.2k</div>
              <div className="dl-cell">+12.4%</div>
              <div className="dl-cell">0.41</div>
              <div className="dl-cell">OK</div>

              <div className="dl-cell">R-02</div>
              <div className="dl-cell">61.9k</div>
              <div className="dl-cell">+18.7%</div>
              <div className="dl-cell" data-evidence="1">3.42</div>
              <div className="dl-cell">FLAG</div>

              <div className="dl-cell">R-03</div>
              <div className="dl-cell">39.4k</div>
              <div className="dl-cell">-2.1%</div>
              <div className="dl-cell">0.18</div>
              <div className="dl-cell">OK</div>

              <div className="dl-cell">R-04</div>
              <div className="dl-cell">84.0k</div>
              <div className="dl-cell">+24.9%</div>
              <div className="dl-cell" data-evidence="2">2.89</div>
              <div className="dl-cell">FLAG</div>

              <div className="dl-cell">R-05</div>
              <div className="dl-cell">52.1k</div>
              <div className="dl-cell">+9.2%</div>
              <div className="dl-cell">0.54</div>
              <div className="dl-cell">OK</div>
            </div>
          </div>

          <div className="dl-glass-panel dl-ai-hub-panel" id="dlAiHubPanel">
            <div className="dl-hub-network">
              <svg width="236" height="112" viewBox="0 0 248 118" fill="none" style={{ position: 'absolute', inset: 0 }} aria-hidden="true">
                <line x1="124" y1="59" x2="36" y2="20" stroke="#3478F6" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="3 3" />
                <line x1="124" y1="59" x2="210" y2="20" stroke="#8B5CF6" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="3 3" />
                <line x1="124" y1="59" x2="30" y2="96" stroke="#3478F6" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="3 3" />
                <line x1="124" y1="59" x2="214" y2="96" stroke="#8B5CF6" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="3 3" />
                <line x1="124" y1="59" x2="124" y2="12" stroke="#3730A3" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="3 3" />
              </svg>
              <div className="dl-hub-core">
                <div className="dl-hub-orbit" />
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M12 2L14.8 9.2L22 12L14.8 14.8L12 22L9.2 14.8L2 12L9.2 9.2L12 2Z" fill="#3478F6" />
                </svg>
              </div>
              <span className="dl-agent-pill" style={{ left: 4, top: 6 }}>Profiling</span>
              <span className="dl-agent-pill" style={{ left: 86, top: 0 }}>Stats</span>
              <span className="dl-agent-pill" style={{ right: 4, top: 6 }}>ML Model</span>
              <span className="dl-agent-pill" style={{ left: 2, bottom: 4 }}>Query</span>
              <span className="dl-agent-pill" style={{ right: 2, bottom: 4 }}>Verify</span>
            </div>
          </div>

          <div className="dl-glass-panel dl-charts-panel" id="dlChartsPanel">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: 'var(--ink)' }}>Example Trend &amp; Outliers</span>
              <span id="dlMetricVal" style={{ fontFamily: 'monospace', fontSize: 10, color: 'var(--electric-blue)', fontWeight: 700 }}>+18.7%</span>
            </div>
            <div className="dl-bars-3d" id="dlBars3d">
              <div className="dl-bar-col" data-h1="28" data-h2="36" />
              <div className="dl-bar-col" data-h1="42" data-h2="50" />
              <div className="dl-bar-col violet" data-h1="60" data-h2="66" />
              <div className="dl-bar-col" data-h1="46" data-h2="56" />
              <div className="dl-bar-col" data-h1="54" data-h2="62" />
            </div>
            <div className="dl-chart-metrics">
              <svg width="136" height="32" viewBox="0 0 144 34" fill="none" aria-hidden="true">
                <path d="M4 28 L30 22 L58 25 L88 9 L116 14 L140 6" stroke="#3478F6" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="88" cy="9" r="3.5" fill="#8B5CF6" />
              </svg>
              <svg width="32" height="32" viewBox="0 0 36 36" aria-hidden="true">
                <circle cx="18" cy="18" r="13" fill="none" stroke="#EAF3FF" strokeWidth="4" />
                <circle className="dl-ring-progress" id="dlRingProgress" cx="18" cy="18" r="13" fill="none" stroke="#3478F6" strokeWidth="4" strokeDasharray="81.68" strokeDashoffset="81.68" strokeLinecap="round" transform="rotate(-90 18 18)" />
              </svg>
            </div>
          </div>

          <div className="dl-glass-panel dl-verify-panel" id="dlVerifyPanel">
            <div className="dl-verify-row">
              <div>
                <div style={{ fontFamily: 'monospace', fontSize: 9, fontWeight: 700, color: 'var(--electric-blue)', letterSpacing: '0.06em' }}>EVIDENCE TRACEABLE</div>
                <div style={{ fontSize: 13.5, fontWeight: 700, color: 'var(--ink)', marginTop: 2 }}>Linked to Source Cells R-02, R-04</div>
              </div>
              <div className="dl-check-badge" aria-hidden="true">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              </div>
            </div>
            <div className="dl-audit-strip">
              <span>AUDIT: EXAMPLE #EX-12</span>
              <span>CELL → CHART → CHECK</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
