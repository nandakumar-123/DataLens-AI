import { fetchApi, resolveApiBaseUrl } from './client';

export interface ColumnMetadata {
  name: string;
  pandas_type: string;
  inferred_type: string;
  missing_count: number;
  unique_count: number;
  is_possible_key: boolean;
  stats: Record<string, number | null>;
}

export interface DatasetProfile {
  filename: string;
  row_count: number;
  col_count: number;
  duplicate_count: number;
  numerical_columns: number;
  categorical_columns: number;
  datetime_columns: number;
  columns: ColumnMetadata[];
  preview: any[];
}

export interface Relationship {
  left_dataset: string;
  right_dataset: string;
  left_column: string;
  right_column: string;
  confidence: string;
  evidence: string[];
}

export interface CombinationStep {
  step: number;
  combination_type?: string;
  datasets?: string[];
  left_dataset?: string;
  right_dataset?: string;
  left_key?: string;
  right_key?: string;
  join_type?: string;
}

export interface AIRecommendation {
  is_reliable?: boolean;
  recommendation: string;
  confidence: string;
  reason: string;
  relationships: any[];
  combination_plan: CombinationStep[];
  excluded_datasets: string[];
  warnings: string[];
}

export interface Agent1ProfileResponse {
  session_id: string;
  status: string;
  profiles: DatasetProfile[];
  relationships: Relationship[];
  recommendation: AIRecommendation;
}

export interface CombinationPlan {
  combination_type?: string;
  datasets?: string[];
  left?: string;
  right?: string;
  left_key?: string;
  right_key?: string;
  type?: string;
}

export interface CombinationStats {
  left_rows?: number;
  right_rows?: number;
  result_rows: number;
  result_cols: number;
  matched_rows?: number;
  unmatched_rows?: number;
  total_input_rows?: number;
  duplicates_found?: number;
  normalization_log?: string[];
}

export interface CombinationResult {
  status: string;
  result_path: string;
  preview: any[];
  stats: CombinationStats;
}

export interface CleanDecisions {
  duplicates: string;
  missing: Record<string, string>;
  outliers: Record<string, string>;
  normalize_text?: Record<string, string>;
  coerce_types?: Record<string, string>;
}

export interface PreviewCleanResponse {
  rows_before: number;
  rows_after: number;
  rows_removed: number;
  score_before: number;
  score_after: number;
  score_delta: number;
  dimensions_before?: Record<string, number>;
  dimensions_after?: Record<string, number>;
  sample_changes: { row_index: number; column: string; before: string | null; after: string | null }[];
}

export interface SessionLineageResponse {
  session_id: string;
  status: string;
  created_at: string | null;
  can_undo_cleaning: boolean;
  sources: { id: string; filename: string; file_size_bytes: number; mime_type: string | null; created_at: string | null }[];
  versions: { version_number: number; operation: string; quality_score: number | null; file_hash: string | null; created_at: string | null }[];
  ml_lineage: {
    learning_type: string | null;
    problem_type: string | null;
    target: string | null;
    features: string[];
    best_model: string | null;
    best_model_id: string | null;
    best_cv_score: number | null;
    retrain_triggered: boolean;
  };
  audit_trail: { id: string; agent_name: string; action: string; status: string; result_hash: string | null; details: any; created_at: string | null }[];
}

export interface FullLineageResponse {
  session_id: string;
  integrity_note: string;
  dataset_versions: { version: number; path: string | null; sha256: string | null; created_at: string | null }[];
  audit_events: { id: string; agent: string; action: string; status: string; created_at: string | null }[];
  experiments: { experiment_id: string; model_name: string; problem_type: string; artifact_hash: string | null; status: string }[];
  integrity_checks: {
    experiment_id: string;
    model_name: string;
    recorded_hash: string | null;
    computed_hash: string | null;
    integrity_status: 'verified' | 'failed' | 'unavailable';
  }[];
}

export interface Agent2AnalyzeResponse {
  score: number;
  attempts: number;
  report: any;
  recommendations: any;
}

export interface Agent2CleanResponse {
  status: string;
  score: number;
  attempts: number;
  report: any;
  history: any[];
}

export interface Agent2ResultResponse {
  status: string;
  score: number;
  attempts: number;
  initial_report: any;
  current_report: any;
  history: any[];
  ai_summary: string;
}

export interface Agent1ResultResponse {
  status: string;
  datasets_combined: number;
  filename: string;
  rows: number;
  columns: number;
}

export const analysisApi = {
  runAgent1: async (sessionId: string): Promise<Agent1ProfileResponse> => {
    return fetchApi<Agent1ProfileResponse>(`/analysis/${sessionId}/agent-1/profile`, {
      method: 'POST',
    });
  },
  
  getAgent1Result: async (sessionId: string): Promise<Agent1ResultResponse> => {
    return fetchApi<Agent1ResultResponse>(`/analysis/${sessionId}/agent-1/result`, {
      method: 'GET',
    });
  },
  
  getCombinationPlan: async (sessionId: string, prompt: string): Promise<CombinationStep[]> => {
    return fetchApi<CombinationStep[]>(`/analysis/${sessionId}/agent-1/combination-plan`, {
      method: 'POST',
      body: JSON.stringify({ prompt }),
    });
  },
  
  combineDatasets: async (sessionId: string, plan: CombinationPlan): Promise<CombinationResult> => {
    return fetchApi<CombinationResult>(`/analysis/${sessionId}/agent-1/combine`, {
      method: 'POST',
      body: JSON.stringify(plan),
    });
  },
  
  getDownloadUrl: (sessionId: string): string => {
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-1/download`;
  },
  
  runAgent2Analyze: async (sessionId: string): Promise<Agent2AnalyzeResponse> => {
    return fetchApi<Agent2AnalyzeResponse>(`/analysis/${sessionId}/agent-2/analyze`, {
      method: 'POST',
    });
  },
  
  runAgent2Clean: async (sessionId: string, decisions: CleanDecisions): Promise<Agent2CleanResponse> => {
    return fetchApi<Agent2CleanResponse>(`/analysis/${sessionId}/agent-2/clean`, {
      method: 'POST',
      body: JSON.stringify(decisions),
    });
  },

  previewAgent2Clean: async (sessionId: string, decisions: CleanDecisions): Promise<PreviewCleanResponse> => {
    return fetchApi<PreviewCleanResponse>(`/analysis/${sessionId}/agent-2/preview-clean`, {
      method: 'POST',
      body: JSON.stringify(decisions),
    });
  },

  undoAgent2Clean: async (sessionId: string): Promise<{ status: string; restored_version: number; score: number; attempts: number }> => {
    return fetchApi(`/analysis/${sessionId}/agent-2/undo`, {
      method: 'POST',
    });
  },

  getSessionLineage: async (sessionId: string): Promise<SessionLineageResponse> => {
    return fetchApi<SessionLineageResponse>(`/analysis/${sessionId}/lineage`, {
      method: 'GET',
    });
  },

  getFullLineage: async (sessionId: string): Promise<FullLineageResponse> => {
    return fetchApi<FullLineageResponse>(`/analysis/${sessionId}/lineage/full`, {
      method: 'GET',
    });
  },

  getSessionRecipe: async (sessionId: string): Promise<{ recipe_json: any; python_script: string }> => {
    return fetchApi<{ recipe_json: any; python_script: string }>(`/analysis/${sessionId}/lineage/recipe`, {
      method: 'GET',
    });
  },
  
  getAgent2Result: async (sessionId: string): Promise<Agent2ResultResponse> => {
    return fetchApi<Agent2ResultResponse>(`/analysis/${sessionId}/agent-2/result`, {
      method: 'GET',
    });
  },
  
  validateAgent3: async (sessionId: string): Promise<Agent3ValidationResponse> => {
    return fetchApi<Agent3ValidationResponse>(`/analysis/${sessionId}/agent-3/validate`, {
      method: 'GET',
    });
  },
  
  getAgent3DownloadUrl: (sessionId: string): string => {
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-3/download`;
  },
  
  runAgent4Analyze: async (sessionId: string): Promise<Agent4AnalyzeResponse> => {
    return fetchApi<Agent4AnalyzeResponse>(`/analysis/${sessionId}/agent-4/analyze`, {
      method: 'POST',
    });
  },
  
  askAgent4: async (sessionId: string, question: string): Promise<Agent4AskResponse> => {
    return fetchApi<Agent4AskResponse>(`/analysis/${sessionId}/agent-4/ask`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    });
  },

  getAgent5Explore: async (sessionId: string, filterCol?: string, filterVal?: string): Promise<any> => {
    const params = new URLSearchParams();
    if (filterCol && filterVal) {
      params.set('filter_col', filterCol);
      params.set('filter_val', filterVal);
    }
    const qs = params.toString() ? `?${params.toString()}` : '';
    return fetchApi<any>(`/analysis/${sessionId}/agent-5/explore${qs}`, {
      method: 'GET',
    });
  },

  runAgent5Forecast: async (
    sessionId: string,
    payload: { date_column?: string; metric_column?: string; horizon?: number }
  ): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-5/forecast`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  // Agent 6 Methods
  runAgent6Analyze: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-6/analyze`, {
      method: 'POST',
    });
  },
  
  setAgent6LearningType: async (sessionId: string, learningType: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-6/learning-type`, {
      method: 'POST',
      body: JSON.stringify({ learning_type: learningType }),
    });
  },
  
  setAgent6Config: async (sessionId: string, target: string | null, features: string[]): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-6/config`, {
      method: 'POST',
      body: JSON.stringify({ target, features }),
    });
  },
  
  getAgent6Result: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-6/result`, {
      method: 'GET',
    });
  },

  // Agent 7 Methods
  agent7Recommend: async (sessionId: string): Promise<Agent7RecommendResponse> => {
    return fetchApi<Agent7RecommendResponse>(`/analysis/${sessionId}/agent-7/recommend`, {
      method: 'GET',
      timeoutMs: 0,
    });
  },

  agent7Train: async (sessionId: string, models: string[]): Promise<Agent7TrainResponse> => {
    return fetchApi<Agent7TrainResponse>(`/analysis/${sessionId}/agent-7/train`, {
      method: 'POST',
      body: JSON.stringify({ models }),
      timeoutMs: 0,
    });
  },

  agent7Improve: async (sessionId: string, models: string[], useAiBoost: boolean = true): Promise<Agent7TrainResponse> => {
    return fetchApi<Agent7TrainResponse>(`/analysis/${sessionId}/agent-7/improve`, {
      method: 'POST',
      body: JSON.stringify({ models, use_ai_boost: useAiBoost }),
      timeoutMs: 0,
    });
  },

  getAgent7DownloadUrl: (sessionId: string, modelId: string): string => {
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-7/download/${modelId}`;
  },

  getAgent7BundleUrl: (sessionId: string, modelId: string): string => {
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-7/bundle/${modelId}`;
  },

  getAgent7TrainStreamUrl: (sessionId: string, models: string[]): string => {
    const qs = new URLSearchParams({ models: models.join(',') });
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-7/train-stream?${qs.toString()}`;
  },

  getAgent7ImproveStreamUrl: (sessionId: string, models: string[], useAiBoost: boolean = true): string => {
    const qs = new URLSearchParams({ models: models.join(','), use_ai_boost: String(useAiBoost) });
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-7/improve-stream?${qs.toString()}`;
  },

  agent7ExplainGlobal: async (sessionId: string, modelId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/explain/${modelId}`, { method: 'GET' });
  },

  agent7ExplainLocal: async (sessionId: string, modelId: string, features: Record<string, any>): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/explain-local/${modelId}`, {
      method: 'POST',
      body: JSON.stringify({ features }),
    });
  },

  agent7DriftBaseline: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/drift-baseline`, { method: 'GET' });
  },

  getAgent7Result: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/result`, {
      method: 'GET',
    });
  },

  agent7Predict: async (sessionId: string, modelId: string, features: Record<string, any>): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/predict/${modelId}`, {
      method: 'POST',
      body: JSON.stringify({ features }),
    });
  },

  agent7PredictBatch: async (sessionId: string, modelId: string, file: File): Promise<any> => {
    const formData = new FormData();
    formData.append('file', file);
    return fetchApi<any>(`/analysis/${sessionId}/agent-7/predict-batch/${modelId}`, {
      method: 'POST',
      body: formData,
      timeoutMs: 60000,
    });
  },

  // Agent 8 Methods
  runAgent8: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-8/run`, {
      method: 'POST',
    });
  },
  
  getAgent8Result: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-8/result`, {
      method: 'GET',
    });
  },
  
  getAgent8DownloadUrl: (sessionId: string, format: string = "md"): string => {
    return `${resolveApiBaseUrl()}/analysis/${sessionId}/agent-8/download?format=${format}`;
  },
  
  chatAgent8: async (sessionId: string, message: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-8/chat`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    });
  },

  getLlmProviders: async (): Promise<{ providers: { id: string; name: string; provider: string; model: string; configured: boolean; badge: string }[] }> => {
    return fetchApi(`/analysis/llm-providers`, {
      method: 'GET',
    });
  },

  notebookChatAgent8: async (sessionId: string, message: string, provider: string = 'auto'): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-8/notebook-chat`, {
      method: 'POST',
      body: JSON.stringify({ message, provider }),
    });
  },

  runNotebookCellAgent8: async (sessionId: string, code: string): Promise<{
    status: string;
    warning?: string;
    stdout: string;
    tables: { columns: string[]; rows: Record<string, unknown>[]; total_rows: number }[];
    images: string[];
  }> => {
    return fetchApi(`/analysis/${sessionId}/agent-8/notebook-run`, {
      method: 'POST',
      body: JSON.stringify({ code }),
      timeoutMs: 30000,
    });
  },

  getAgent8Snapshot: async (sessionId: string): Promise<any> => {
    return fetchApi<any>(`/analysis/${sessionId}/agent-8/snapshot`, {
      method: 'GET',
    });
  },

  engineerAgent6: async (sessionId: string, operationIds: string[]): Promise<{ added_columns: string[]; features: string[] }> => {
    return fetchApi(`/analysis/${sessionId}/agent-6/engineer`, {
      method: 'POST',
      body: JSON.stringify({ operation_ids: operationIds }),
    });
  },

  getAgent7ErrorAnalysis: async (sessionId: string, modelId: string, limit: number = 15): Promise<any> => {
    return fetchApi(`/analysis/${sessionId}/agent-7/error-analysis/${modelId}?limit=${limit}`, {
      method: 'GET',
    });
  },

  promoteExperiment: async (sessionId: string, experimentId: string, stage: 'champion' | 'challenger' | 'archived'): Promise<any> => {
    return fetchApi(`/analysis/${sessionId}/experiments/${experimentId}/promote`, {
      method: 'POST',
      body: JSON.stringify({ stage }),
    });
  },

  runAgent2SlaCheck: async (
    sessionId: string,
    rules: { min_rows: number; max_missing_pct: number; max_duplicate_pct: number; non_negative_columns: string[] }
  ): Promise<any> => {
    return fetchApi(`/analysis/${sessionId}/agent-2/sla-check`, {
      method: 'POST',
      body: JSON.stringify(rules),
    });
  }
};

export interface Agent3ValidationResponse {
  status: string;
  filename: string;
  rows: number;
  columns: number;
  numeric_columns: number;
  categorical_columns: number;
  date_columns: number;
  missing_values: number;
  preview: any[];
}

export interface Agent4AnalyzeResponse {
  rows: number;
  columns: number;
  numerical_count: number;
  categorical_count: number;
  descriptive: any[];
  categorical: any[];
  correlations: {
    method: string;
    x: string[];
    y: string[];
    z: (number | null)[][];
    strongest_positive: any[];
    strongest_negative: any[];
  };
  hypothesis_tests: any[];
  ai_summary: string;
  ai_verification?: {
    verified: boolean;
    checked_numbers: number;
    matched_count: number;
    unmatched_numbers: string[];
    status: string;
  };
  discovery?: {
    multivariate_anomalies?: {
      rows_scanned: number;
      total_flagged: number;
      anomaly_rate_pct: number;
      features_used: string[];
      top_anomalies: {
        row_index: number | string;
        anomaly_score: number;
        severity: string;
        reasons: string[];
        values: Record<string, any>;
      }[];
    };
    pattern_rules?: {
      target: string;
      metric: string;
      condition: string;
      support_rows: number;
      segment_value: number;
      baseline_value: number;
      lift: number | null;
      summary: string;
    }[];
    time_trends?: {
      date_column: string;
      metric: string;
      direction: string;
      spearman_rho: number;
      p_value: number;
      spike_periods_count: number;
    }[];
  };
}

export interface Agent4AskResponse {
  answer: string;
  verification?: {
    verified: boolean;
    checked_numbers: number;
    unmatched_numbers: string[];
    status: string;
  };
}

export interface Agent6State {
  metadata: any;
  learning_type: string | null;
  ai_learning_type_rec: {
    learning_type: string;
    reason: string;
  } | null;
  ai_xy_rec: {
    target: string | null;
    features: string[];
    reason: string;
  } | null;
  target: string | null;
  features: string[];
  imbalance: any;
  leakage: any[];
  preprocessing: any;
}

export interface Agent7RecommendResponse {
  learning_type: string;
  problem_type: string | null;
  target: string | null;
  features: string[];
  ai_recommended_models: { name: string; reason: string }[];
  compatible_models: string[];
}

export interface TrainedModelResult {
  model_id: string;
  name: string;
  main_score: number;
  cv_score: number;
  metrics: any;
  train_time_sec: number;
  status: string;
  path: string;
  generalization_gap?: number;
  is_fallback?: boolean;
  attempts?: any[];
}

export interface Agent7TrainResponse {
  trained_models: TrainedModelResult[];
  best_model: TrainedModelResult;
  is_reliable?: boolean;
  retrain_triggered?: boolean;
  retrain_notes?: string[];
  baseline_profile?: any;
  explanation: string;
}
