import React from 'react';
import { AgentDefinition } from '../../types/workflow';
import { AgentNode } from './AgentNode';

interface AgentWorkflowProps {
  agents: AgentDefinition[];
  className?: string;
}

export function AgentWorkflow({ agents, className = '' }: AgentWorkflowProps) {
  const activeIdx = agents.findIndex(a => a.status === 'active' || a.status === 'processing');
  const progressPct =
    activeIdx >= 0 && agents.length > 1
      ? (activeIdx / (agents.length - 1)) * 100
      : agents.every(a => a.status === 'completed')
      ? 100
      : 0;

  return (
    <div className={`py-6 ${className}`}>
      {/* Mobile / Tablet Responsive Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 md:hidden px-2">
        {agents.map((agent) => (
          <div
            key={agent.id}
            className="flex flex-col items-center p-2.5 rounded-xl border border-gray-100 bg-white shadow-xs"
          >
            <AgentNode agent={agent} />
          </div>
        ))}
      </div>

      {/* Desktop Horizontal Stepper */}
      <div className="hidden md:block overflow-x-auto">
        <div className="flex items-start justify-between min-w-[760px] max-w-5xl mx-auto relative px-6 lg:px-8">
          {/* Connector Line */}
          <div className="absolute top-6 left-12 right-12 h-0.5 bg-gray-200 -z-0">
            <div
              className="h-full bg-indigo-500 transition-all duration-500 ease-in-out"
              style={{ width: `${Math.max(0, progressPct)}%` }}
            ></div>
          </div>

          {agents.map((agent, index) => (
            <AgentNode
              key={agent.id}
              agent={agent}
              isFirst={index === 0}
              isLast={index === agents.length - 1}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
