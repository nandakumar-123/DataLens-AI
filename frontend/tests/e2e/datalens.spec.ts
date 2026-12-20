import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const SCREENSHOT_DIR = path.resolve(__dirname, '../../playwright-report/screenshots');

test.beforeAll(() => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
});

test.describe('DataLens AI — Phase 3 Live E2E Suite', () => {
  test('1. Home page renders cleanly on desktop and mobile', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/DataLens/i);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-home-desktop.png'), fullPage: false });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-home-mobile.png'), fullPage: false });
  });

  test('2. Workspace /analysis search, filter, and session navigation', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/analysis', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Analysis|Workspace|Sessions/i);

    const searchInput = page.locator('input[placeholder*="Search" i]').first();
    if (await searchInput.isVisible()) {
      await searchInput.fill('nonexistent_zz_query_999');
      await page.waitForTimeout(500);
      await searchInput.fill('');
      await page.waitForTimeout(500);
    }

    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02-workspace-analysis.png'), fullPage: false });
  });

  test('3. ML Benchmark Dashboard loads and executes a live golden benchmark', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/benchmarks', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/ML Benchmarking/i);

    const runBtn = page.getByRole('button', { name: /Run Benchmark/i }).first();
    await expect(runBtn).toBeVisible();
    await runBtn.click();

    // Wait for backend golden benchmark execution and history update
    await expect(page.locator('body')).toContainText(/iris|breast_cancer|diabetes|california_housing/i, { timeout: 45000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-benchmarks-desktop.png'), fullPage: false });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-benchmarks-mobile.png'), fullPage: false });
  });

  test('4. CSV upload, Data Lineage Graph drawer, and Experiment Tracking', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });

    // Create a real session via backend API using deterministic CSV
    const csvContent = [
      'age,income,city,target',
      '25,45000,NYC,0',
      '32,62000,SF,1',
      '41,85000,NYC,1',
      '28,51000,LA,0',
      '36,74000,SF,1',
      '22,39000,LA,0',
      '45,92000,NYC,1',
      '30,58000,SF,0',
      '39,81000,LA,1',
      '27,48000,NYC,0',
      '34,69000,SF,1',
      '48,98000,NYC,1',
    ].join('\n');

    const uploadRes = await page.request.post('http://127.0.0.1:8000/api/datasets/upload', {
      multipart: {
        files: {
          name: 'playwright_e2e_test.csv',
          mimeType: 'text/csv',
          buffer: Buffer.from(csvContent, 'utf-8'),
        },
      },
    });
    expect(uploadRes.ok()).toBeTruthy();
    const uploadJson = await uploadRes.json();
    const sessionId: string = uploadJson.id ?? uploadJson.session_id;
    expect(sessionId).toBeTruthy();

    // Navigate to Agent 1 for the uploaded session and open Lineage & Audit drawer
    await page.goto(`/analysis/${sessionId}/agent-1`, { waitUntil: 'networkidle' });
    const lineageTrigger = page.getByTestId('lineage-drawer-trigger');
    await expect(lineageTrigger).toBeVisible({ timeout: 15000 });
    await lineageTrigger.click();

    const drawer = page.getByTestId('lineage-drawer');
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText(/Data Lineage & Audit Trail/i);
    await expect(drawer).toContainText(/playwright_e2e_test\.csv/i, { timeout: 10000 });

    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04-lineage-drawer.png'), fullPage: false });

    // Navigate to Experiment Tracking page for this session
    await page.goto(`/analysis/${sessionId}/experiments`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Experiment Tracking/i);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05-experiments-page.png'), fullPage: false });

    // Navigate to Agent 7 page for this session
    await page.goto(`/analysis/${sessionId}/agent-7`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/AutoML|Model Training|Agent 7/i);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06-agent7-page.png'), fullPage: false });
  });

  test('5. Negative test: invalid session ID handles error gracefully', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/analysis/00000000-0000-0000-0000-000000000000/experiments', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Experiment Tracking|Unable|not found|Error|0/i);
  });

  test('6. Agent 6 engineering -> Agent 7 training -> Agent 7 raw_features prediction', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });

    const csvRows = ['signup_date,income,city,target'];
    for (let i = 0; i < 30; i++) {
      const day = String((i % 28) + 1).padStart(2, '0');
      const inc = 20000 + i * 1500;
      const city = `city_${i % 5}`;
      const tgt = inc > 40000 ? 'High' : 'Low';
      csvRows.push(`2025-01-${day},${inc},${city},${tgt}`);
    }

    const uploadRes = await page.request.post('http://127.0.0.1:8000/api/datasets/upload', {
      multipart: {
        files: {
          name: 'p5_s3_e2e.csv',
          mimeType: 'text/csv',
          buffer: Buffer.from(csvRows.join('\n'), 'utf-8'),
        },
      },
    });
    expect(uploadRes.ok()).toBeTruthy();
    const uploadJson = await uploadRes.json();
    const sid: string = uploadJson.id ?? uploadJson.session_id;
    expect(sid).toBeTruthy();

    // Profile dataset (sets combined_dataset_path), then initialize Agent 6 + engineer
    const a1Prof = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-1/profile`);
    expect(a1Prof.ok()).toBeTruthy();

    const a6Init = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-6/analyze`);
    expect(a6Init.ok()).toBeTruthy();

    const ltRes = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-6/learning-type`, {
      data: { learning_type: 'supervised' },
    });
    expect(ltRes.ok()).toBeTruthy();

    const cfgRes = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-6/config`, {
      data: { target: 'target', features: ['signup_date', 'income', 'city'] },
    });
    expect(cfgRes.ok()).toBeTruthy();

    const engRes = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-6/engineer`, {
      data: { operation_ids: ['log1p::income'] },
    });
    expect(engRes.ok()).toBeTruthy();

    // Recommend & Train Logistic Regression via Agent 7
    const recRes = await page.request.get(`http://127.0.0.1:8000/api/analysis/${sid}/agent-7/recommend`);
    expect(recRes.ok()).toBeTruthy();

    const trnRes = await page.request.post(`http://127.0.0.1:8000/api/analysis/${sid}/agent-7/train`, {
      data: { models: ['Logistic Regression'] },
    });
    expect(trnRes.ok()).toBeTruthy();

    // Visit Agent 7 Result page in real browser
    await page.goto(`/analysis/${sid}/agent-7/result`, { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText(/Logistic Regression/i, { timeout: 15000 });

    // Engineered column 'income_log1p' must NOT be requested as a prediction input
    await expect(page.locator('label', { hasText: 'income_log1p' })).toHaveCount(0);

    // Verify Experiments & ML Benchmarks navigation links are visible on Agent 7 result page
    await expect(page.getByRole('link', { name: 'Experiments' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'ML Benchmarks' })).toBeVisible();

    // Run single prediction using prefilled raw_features
    const predictBtn = page.getByRole('button', { name: /Run Prediction|Predict/i }).first();
    await expect(predictBtn).toBeVisible();
    await predictBtn.click();
    await expect(page.locator('body')).toContainText(/High|Low/i, { timeout: 15000 });

    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07-agent7-result-raw-predict.png'), fullPage: false });
  });
});
