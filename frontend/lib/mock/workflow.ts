import { AgentDefinition, ActivityEvent } from '../../types/workflow';

// MOCK DATA ONLY - DO NOT MIX WITH REAL BACKEND DATA

export const mockAgents: AgentDefinition[] = [
  { id: 'Agent 1', name: 'Data Ingestion', description: 'Loads and combines tabular data.', status: 'completed', progress: 100 },
  { id: 'Agent 2', name: 'Data Quality', description: 'Cleans data and detects anomalies.', status: 'completed', progress: 100 },
  { id: 'Agent 3', name: 'Data Management', description: 'Handles data types and column management.', status: 'processing', progress: 65 },
  { id: 'Agent 4', name: 'Statistics', description: 'Calculates core statistical properties.', status: 'pending', progress: 0 },
  { id: 'Agent 5', name: 'Exploration', description: 'Q&A and visualizations.', status: 'pending', progress: 0 },
  { id: 'Agent 6', name: 'ML Prep', description: 'Prepares features for ML algorithms.', status: 'pending', progress: 0 },
  { id: 'Training', name: 'Evaluation', description: 'Trains and evaluates ML models.', status: 'pending', progress: 0 },
  { id: 'Agent 8', name: 'Insights', description: 'Generates final reporting.', status: 'pending', progress: 0 },
];

export const mockEvents: ActivityEvent[] = [
  { id: '1', timestamp: '10:42:01', message: 'Dataset received and format verified', status: 'success' },
  { id: '2', timestamp: '10:42:03', message: 'Schema detected automatically', status: 'success' },
  { id: '3', timestamp: '10:42:05', message: 'Converting data types based on schema...', status: 'processing' },
];
