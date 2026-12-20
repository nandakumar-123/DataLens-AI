"use client";

import React, { useEffect, useState } from 'react';
import { AgentDefinition, ActivityEvent } from '../../types/workflow';
import { StatusBadge } from '../ui/StatusBadge';
import { ActivityLog } from '../ui/ActivityLog';
import { fetchApi } from '../../lib/api/client';

interface AgentDetailPanelProps {
  agent: AgentDefinition | null;
  events: ActivityEvent[];
  sessionId?: string | null;
  className?: string;
}

interface BackendAuditLog {
  id: string;
  agent_name: string;
  action: string;
  status: string;
  created_at: string | null;
}

function formatActionLabel(agentName: string, action: string): string {
  const cleanAction = (action || '').replace(/_/g, ' ');
  return `${agentName}: ${cleanAction}`;
}

export function AgentDetailPanel({ agent, events, sessionId, className = '' }: AgentDetailPanelProps) {
  const [liveEvents, setLiveEvents] = useState<ActivityEvent[]>([]);
  const [loadingLogs, setLoadingLogs] = useState(false);

  useEffect(() => {
    let active = true;
    if (!sessionId || !agent) {
      setLiveEvents([]);
      return;
    }

    const fetchLogs = async () => {
      setLoadingLogs(true);
      try {
        const res = await fetchApi<any>(`/analysis/${sessionId}/audit-logs`, { method: 'GET' });
        const logs: BackendAuditLog[] = Array.isArray(res) ? res : (res?.audit_logs || []);
        if (!active) return;

        const mapped: ActivityEvent[] = logs.map((log) => {
          const ts = log.created_at ? new Date(log.created_at).toLocaleTimeString() : '';
          const st = (log.status || '').toLowerCase();
          return {
            id: log.id,
            timestamp: ts,
            message: formatActionLabel(log.agent_name || 'system', log.action || 'event'),
            status: st === 'completed' || st === 'success'
              ? 'success'
              : st === 'error' || st === 'failed'
              ? 'error'
              : 'processing',
          };
        });
        setLiveEvents(mapped);
      } catch {
        if (active) setLiveEvents([]);
      } finally {
        if (active) setLoadingLogs(false);
      }
    };

    void fetchLogs();
    return () => {
      active = false;
    };
  }, [sessionId, agent?.id, agent?.status]);

  if (!agent) {
    return (
      <div className={`bg-white rounded-xl border border-gray-200 p-8 text-center shadow-sm ${className}`}>
        <p className="text-gray-500">Select an agent to view details.</p>
      </div>
    );
  }

  const displayedEvents = sessionId ? liveEvents : events;
  const computedProgress =
    agent.status === 'completed'
      ? 100
      : agent.status === 'pending'
      ? 0
      : agent.progress && agent.progress > 0
      ? agent.progress
      : displayedEvents.length > 0
      ? 50
      : 10;

  return (
    <div className={`bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden ${className}`}>
      <div className="px-6 py-5 border-b border-gray-100 bg-gray-50 flex items-center justify-between">
        <div>
          <h3 className="text-lg font-bold text-gray-900">{agent.id} - {agent.name}</h3>
          <p className="text-sm text-gray-500 mt-1">{agent.description}</p>
        </div>
        <StatusBadge status={agent.status} />
      </div>

      <div className="p-6">
        <div className="mb-8">
          <div className="flex justify-between items-center mb-2 text-sm">
            <span className="font-medium text-gray-700">Progress</span>
            <span className="font-bold text-indigo-600">{computedProgress}%</span>
          </div>
          <div className="w-full bg-gray-200 rounded-full h-2.5 overflow-hidden">
            <div
              className="bg-indigo-600 h-2.5 rounded-full transition-all duration-500 ease-out"
              style={{ width: `${computedProgress}%` }}
            />
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-4">
            <h4 className="text-sm font-semibold text-gray-900 uppercase tracking-wider">Activity Log</h4>
            {sessionId && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                LIVE
              </span>
            )}
          </div>
          <div className="bg-gray-50 rounded-lg p-4 border border-gray-100 max-h-64 overflow-y-auto">
            {loadingLogs ? (
              <p className="text-sm text-gray-400 text-center py-4">Loading live activity...</p>
            ) : !sessionId ? (
              <p className="text-sm text-gray-400 text-center py-4">Upload or select a dataset to see live activity logs.</p>
            ) : displayedEvents.length > 0 ? (
              <ActivityLog events={displayedEvents} />
            ) : (
              <p className="text-sm text-gray-400 text-center py-4">No activity recorded for this session yet.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
