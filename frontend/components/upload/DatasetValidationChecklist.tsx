"use client";

import React from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  ShieldAlert,
  Film,
  Music,
  Loader2,
  ShieldCheck,
} from 'lucide-react';
import { FileValidationReport, ValidationChecklistItem } from '../../lib/api/datasets';

interface DatasetValidationChecklistProps {
  reports: FileValidationReport[];
  isValidating?: boolean;
  hasMediaFiles?: boolean;
  mediaWarnings?: string[];
  permissionConfirmed: boolean;
  onPermissionChange: (checked: boolean) => void;
  confidentialityConfirmed: boolean;
  onConfidentialityChange: (checked: boolean) => void;
}

export function DatasetValidationChecklist({
  reports,
  isValidating = false,
  hasMediaFiles = false,
  mediaWarnings = [],
  permissionConfirmed,
  onPermissionChange,
  confidentialityConfirmed,
  onConfidentialityChange,
}: DatasetValidationChecklistProps) {
  if (isValidating) {
    return (
      <div className="p-4 rounded-xl border border-indigo-100 bg-indigo-50/40 flex items-center gap-3 text-xs text-indigo-800">
        <Loader2 className="w-4 h-4 animate-spin text-indigo-600 shrink-0" />
        <span>Validating file integrity, format, schema, and security checks...</span>
      </div>
    );
  }

  if (reports.length === 0) {
    // Pre-selection compact checklist reminder
    const defaultReminders = [
      'Supported file format (CSV, XLSX, XLS, JSON, Parquet, TXT)',
      'File is not corrupted or password-protected',
      'File size is within the 50 MB limit',
      'Dataset contains readable data & detectable columns/types',
      'No unsupported, media (video/audio), or executable content',
      'Upload permission & confidential data handling confirmed',
    ];
    return (
      <div className="p-4 rounded-xl border border-gray-200 bg-gray-50/70 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-bold text-gray-700 uppercase tracking-wider">
          <ShieldCheck className="w-4 h-4 text-indigo-600" />
          <span>Pre-Upload Validation Checklist</span>
        </div>
        <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
          {defaultReminders.map((item) => (
            <li key={item} className="flex items-start gap-2 text-xs text-gray-500">
              <span className="w-3.5 h-3.5 mt-0.5 rounded border border-gray-300 bg-white shrink-0" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  // Aggregate worst status per checklist item across selected files
  const itemMap = new Map<string, ValidationChecklistItem>();
  const rank: Record<ValidationChecklistItem['status'], number> = {
    fail: 3,
    warn: 2,
    pending_confirmation: 1,
    pass: 0,
  };

  for (const rep of reports) {
    for (const item of rep.checklist) {
      const existing = itemMap.get(item.id);
      if (!existing || rank[item.status] > rank[existing.status]) {
        itemMap.set(item.id, { ...item });
      }
    }
  }

  // Reflect live checkbox state on checklist items 7 & 8
  const permItem = itemMap.get('upload_permission');
  if (permItem) {
    permItem.status = permissionConfirmed ? 'pass' : 'pending_confirmation';
    permItem.message = permissionConfirmed
      ? 'Upload and processing permission confirmed.'
      : 'Please confirm permission to upload and process this data.';
  }

  const sensItem = itemMap.get('sensitive_data_check');
  const allSensitiveCols = Array.from(
    new Set(reports.flatMap((r) => r.summary.sensitive_columns || []))
  );
  if (sensItem && !confidentialityConfirmed && allSensitiveCols.length > 0) {
    sensItem.status = 'warn';
  } else if (sensItem && confidentialityConfirmed && sensItem.status !== 'fail') {
    sensItem.status = 'pass';
  }

  const aggregatedItems = Array.from(itemMap.values());
  const anyError = reports.some((r) => !r.can_proceed);

  return (
    <div className="space-y-3">
      {/* Dedicated Video / Audio Media Warning Banner */}
      {(hasMediaFiles || mediaWarnings.length > 0) && (
        <div className="p-3.5 rounded-xl border border-amber-300 bg-amber-50 text-amber-900 space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-800">
            {reports.some((r) => r.media_type === 'video') ? (
              <Film className="w-4 h-4 shrink-0" />
            ) : (
              <Music className="w-4 h-4 shrink-0" />
            )}
            <span>Media File Detected — Dedicated Processing Required</span>
          </div>
          <p className="text-xs leading-relaxed">
            Video and audio uploads require dedicated media-processing support and cannot be treated as ordinary tabular datasets. Remove the media file(s) to continue.
          </p>
          {mediaWarnings.map((w, i) => (
            <p key={i} className="text-[11px] font-medium text-amber-800">
              • {w}
            </p>
          ))}
        </div>
      )}

      {/* Checklist Card */}
      <div
        className={`p-4 rounded-xl border space-y-3 ${
          anyError
            ? 'border-red-200 bg-red-50/40'
            : allSensitiveCols.length > 0
            ? 'border-amber-200 bg-amber-50/30'
            : 'border-emerald-200 bg-emerald-50/30'
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-bold text-gray-800 uppercase tracking-wider">
            <ShieldAlert className="w-4 h-4 text-indigo-600" />
            <span>Validation & Safety Checklist</span>
          </div>
          <span
            className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
              anyError
                ? 'bg-red-100 text-red-700'
                : allSensitiveCols.length > 0
                ? 'bg-amber-100 text-amber-800'
                : 'bg-emerald-100 text-emerald-700'
            }`}
          >
            {anyError ? 'Blocked' : allSensitiveCols.length > 0 ? 'Warnings' : 'Validated'}
          </span>
        </div>

        {/* Checklist Items */}
        <ul className="space-y-2">
          {aggregatedItems.map((item) => {
            const icon =
              item.status === 'pass' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              ) : item.status === 'warn' ? (
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              ) : item.status === 'fail' ? (
                <XCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-indigo-500 shrink-0 mt-0.5" />
              );

            return (
              <li key={item.id} className="flex items-start gap-2.5 text-xs">
                {icon}
                <div className="min-w-0">
                  <div className="font-semibold text-gray-800">{item.label}</div>
                  <div
                    className={`text-[11px] ${
                      item.status === 'fail'
                        ? 'text-red-700 font-medium'
                        : item.status === 'warn'
                        ? 'text-amber-800'
                        : 'text-gray-500'
                    }`}
                  >
                    {item.message}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>

        {/* User Confirmation Gate */}
        <div className="pt-3 border-t border-gray-200/80 space-y-2">
          <label className="flex items-start gap-2.5 text-xs text-gray-700 cursor-pointer">
            <input
              type="checkbox"
              checked={permissionConfirmed}
              onChange={(e) => onPermissionChange(e.target.checked)}
              className="mt-0.5 rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span>I confirm I have permission to upload and process this data.</span>
          </label>
          <label className="flex items-start gap-2.5 text-xs text-gray-700 cursor-pointer">
            <input
              type="checkbox"
              checked={confidentialityConfirmed}
              onChange={(e) => onConfidentialityChange(e.target.checked)}
              className="mt-0.5 rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span>
              I confirm sensitive or confidential information is handled appropriately
              {allSensitiveCols.length > 0 ? ` (flagged: ${allSensitiveCols.join(', ')})` : ''}.
            </span>
          </label>
        </div>
      </div>
    </div>
  );
}
