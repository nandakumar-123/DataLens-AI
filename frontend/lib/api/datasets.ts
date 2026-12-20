import { fetchApi, resolveApiBaseUrl } from './client';

export interface DatasetMetadata {
  id: string;
  original_filename: string;
  file_size_bytes: number;
  mime_type: string | null;
  created_at: string;
}

export interface AnalysisSessionResponse {
  session_id: string;
  status: string;
  datasets: DatasetMetadata[];
}

export interface RecentSessionItem {
  session_id: string;
  status: string;
  created_at: string | null;
  datasets: string[];
  has_combined: boolean;
  has_model: boolean;
  quality_score?: number | null;
}

export interface ValidationChecklistItem {
  id: string;
  label: string;
  status: 'pass' | 'warn' | 'fail' | 'pending_confirmation';
  message: string;
}

export interface FileValidationReport {
  filename: string;
  extension: string;
  file_size_bytes: number;
  is_media: boolean;
  media_type: 'video' | 'audio' | null;
  media_warning: string | null;
  can_proceed: boolean;
  overall_status: 'valid' | 'warning' | 'error';
  summary: {
    rows: number;
    columns: number;
    detected_columns: { name: string; type: string }[];
    sensitive_columns: string[];
  };
  checklist: ValidationChecklistItem[];
}

export interface ValidateDatasetsResponse {
  can_proceed: boolean;
  has_media_files: boolean;
  media_warnings: string[];
  files: FileValidationReport[];
}

export const datasetsApi = {
  validate: async (files: File[]): Promise<ValidateDatasetsResponse> => {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('files', file);
    });
    return fetchApi<ValidateDatasetsResponse>('/datasets/validate', {
      method: 'POST',
      body: formData,
      timeoutMs: 60000,
    });
  },

  upload: async (files: File[]): Promise<AnalysisSessionResponse> => {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('files', file);
    });

    // We do NOT set the 'Content-Type' header manually here.
    // fetch will automatically set it to 'multipart/form-data' with the correct boundary when passing a FormData object.
    return fetchApi<AnalysisSessionResponse>('/datasets/upload', {
      method: 'POST',
      body: formData,
    });
  },

  loadDemo: async (demoKey: string): Promise<AnalysisSessionResponse> => {
    return fetchApi<AnalysisSessionResponse>(`/datasets/demo/${demoKey}`, {
      method: 'POST',
    });
  },

  planWebCollection: async (topic: string, historical: boolean = false): Promise<{
    found: boolean;
    warning?: string;
    message?: string;
    table_name: string;
    proposed_columns: string[];
    sources_preview: string[];
  }> => {
    return fetchApi('/datasets/collect-web/plan', {
      method: 'POST',
      body: JSON.stringify({ topic, historical }),
      timeoutMs: 30000,
    });
  },

  collectWeb: async (topic: string, maxRows: number = 50, historical: boolean = false): Promise<{
    session_id: string;
    session_token?: string | null;
    filename: string;
    rows: number;
    columns: string[];
    source_urls: string[];
    preview: Record<string, unknown>[];
    progress?: { sources_found: number; records_collected: number; duplicates_removed: number; records_rejected: number };
    quality?: { quality_score: number; missing_cells: number };
  }> => {
    return fetchApi('/datasets/collect-web', {
      method: 'POST',
      body: JSON.stringify({ topic, max_rows: maxRows, historical }),
      timeoutMs: 45000,
    });
  },

  getCollectedDownloadUrl: (sessionId: string, format: 'csv' | 'xlsx' = 'csv'): string => {
    return `${resolveApiBaseUrl()}/datasets/collect-web/${sessionId}/download?format=${format}`;
  },

  getRecentSessions: async (limit: number = 10): Promise<RecentSessionItem[]> => {
    return fetchApi<RecentSessionItem[]>(`/datasets/sessions?limit=${limit}`, {
      method: 'GET',
    });
  }
};
