import { fetchApi, resolveApiBaseUrl } from './client';

export type DbProviderType =
  | 'mysql'
  | 'postgresql'
  | 'sqlite'
  | 'mssql'
  | 'mariadb'
  | 'mongodb'
  | 'redis'
  | 'clickhouse'
  | 'duckdb'
  | 'supabase'
  | 'neon';

export interface DbProviderInfo {
  id: DbProviderType;
  name: string;
  category: string;
  description: string;
  default_port: number | null;
  supports_uri: boolean;
  deployment: string;
}

export interface ConnectorCredentialsPayload {
  db_type: DbProviderType;
  host?: string;
  port?: number;
  username?: string;
  password?: string;
  database?: string;
  uri?: string;
  file_path?: string;
  auth_mode?: string;
  sslmode?: string;
  use_ssl?: boolean;
  db?: number;
  bridge_id?: string;
}

export interface BridgeSessionResponse {
  bridge_id: string;
  bridge_token: string;
  owner_token: string;
  expires_at: string;
  expires_in_sec: number;
}

export interface BridgeStatusResponse {
  bridge_id: string;
  connected: boolean;
  client_label?: string | null;
  last_heartbeat?: string | null;
  expires_at: string;
}

export interface TestConnectionResponse {
  connected: boolean;
  db_type: DbProviderType;
  server_version?: string | null;
  message: string;
}

export interface ConnectResponse {
  connection_id: string;
  owner_token: string;
  db_type: DbProviderType;
  display_label: string;
  status: string;
  server_version?: string | null;
  default_database?: string | null;
}

export interface SchemaColumn {
  name: string;
  type: string;
  full_type?: string;
  nullable?: boolean;
  key?: string | null;
}

export interface SchemaResponse {
  database: string | null;
  schema?: string | null;
  table: string;
  estimated_rows?: number | null;
  columns: SchemaColumn[];
}

export interface PreviewResponse {
  database: string | null;
  schema?: string | null;
  table: string;
  columns: string[];
  rows: Record<string, unknown>[];
  returned_rows: number;
  total_rows?: number | null;
  limit: number;
  offset: number;
}

export interface ReadonlyQueryResponse {
  columns: string[];
  rows: Record<string, unknown>[];
  returned_rows: number;
}

export interface ImportedTableItem {
  dataset_id: string;
  original_filename: string;
  rows_imported: number;
  columns: string[];
  file_size_bytes: number;
}

export interface ImportDatasetResponse {
  session_id: string;
  dataset_id: string;
  datasets?: ImportedTableItem[];
  status: string;
  original_filename: string;
  rows_imported: number;
  columns: string[];
  file_size_bytes: number;
  session_token?: string | null;
}

function authHeader(ownerToken: string): Record<string, string> {
  return { 'X-Session-Token': ownerToken };
}

export const connectorsApi = {
  getProviders: async (): Promise<{ providers: DbProviderInfo[] }> => {
    return fetchApi('/connectors/providers', { method: 'GET', timeoutMs: 15000 });
  },

  uploadLocalDbFile: async (
    file: File
  ): Promise<{ file_path: string; original_filename: string; file_size_bytes: number }> => {
    const formData = new FormData();
    formData.append('file', file);
    return fetchApi('/connectors/upload-sqlite', {
      method: 'POST',
      body: formData,
      timeoutMs: 60000,
    });
  },

  testConnection: async (
    payload: ConnectorCredentialsPayload,
    ownerToken?: string
  ): Promise<TestConnectionResponse> => {
    return fetchApi('/connectors/test', {
      method: 'POST',
      headers: ownerToken ? authHeader(ownerToken) : undefined,
      body: JSON.stringify(payload),
      timeoutMs: 15000,
    });
  },

  connect: async (
    payload: ConnectorCredentialsPayload,
    ownerToken?: string
  ): Promise<ConnectResponse> => {
    return fetchApi('/connectors/connect', {
      method: 'POST',
      headers: ownerToken ? authHeader(ownerToken) : undefined,
      body: JSON.stringify(payload),
      timeoutMs: 15000,
    });
  },

  getBridgeDownloadUrl: (): string => {
    return `${resolveApiBaseUrl()}/connectors/bridge/download`;
  },

  createBridgeSession: async (ownerToken?: string): Promise<BridgeSessionResponse> => {
    return fetchApi('/connectors/bridge/session', {
      method: 'POST',
      headers: ownerToken ? authHeader(ownerToken) : undefined,
      timeoutMs: 15000,
    });
  },

  getBridgeStatus: async (bridgeId: string, ownerToken: string): Promise<BridgeStatusResponse> => {
    return fetchApi(`/connectors/bridge/${bridgeId}/status`, {
      method: 'GET',
      headers: authHeader(ownerToken),
      timeoutMs: 10000,
    });
  },

  disconnectBridge: async (
    bridgeId: string,
    ownerToken: string
  ): Promise<{ disconnected: boolean; bridge_id: string }> => {
    return fetchApi(`/connectors/bridge/${bridgeId}/disconnect`, {
      method: 'POST',
      headers: authHeader(ownerToken),
      timeoutMs: 10000,
    });
  },

  listDatabases: async (
    connectionId: string,
    ownerToken: string
  ): Promise<{ databases: string[] }> => {
    return fetchApi(`/connectors/${connectionId}/databases`, {
      method: 'GET',
      headers: authHeader(ownerToken),
      timeoutMs: 15000,
    });
  },

  listSchemas: async (
    connectionId: string,
    database: string,
    ownerToken: string
  ): Promise<{ database: string | null; schemas: string[] }> => {
    return fetchApi(
      `/connectors/${connectionId}/schemas?database=${encodeURIComponent(database)}`,
      {
        method: 'GET',
        headers: authHeader(ownerToken),
        timeoutMs: 15000,
      }
    );
  },

  listTables: async (
    connectionId: string,
    database: string,
    ownerToken: string,
    schemaName?: string
  ): Promise<{ database: string | null; schema?: string | null; tables: string[] }> => {
    const schPart = schemaName ? `&schema=${encodeURIComponent(schemaName)}` : '';
    return fetchApi(
      `/connectors/${connectionId}/tables?database=${encodeURIComponent(database)}${schPart}`,
      {
        method: 'GET',
        headers: authHeader(ownerToken),
        timeoutMs: 15000,
      }
    );
  },

  getSchema: async (
    connectionId: string,
    database: string,
    table: string,
    ownerToken: string,
    schemaName?: string
  ): Promise<SchemaResponse> => {
    const schPart = schemaName ? `&schema=${encodeURIComponent(schemaName)}` : '';
    return fetchApi(
      `/connectors/${connectionId}/schema?database=${encodeURIComponent(database)}&table=${encodeURIComponent(table)}${schPart}`,
      {
        method: 'GET',
        headers: authHeader(ownerToken),
        timeoutMs: 15000,
      }
    );
  },

  previewData: async (
    connectionId: string,
    database: string,
    table: string,
    ownerToken: string,
    limit: number = 100,
    offset: number = 0,
    schemaName?: string
  ): Promise<PreviewResponse> => {
    const schPart = schemaName ? `&schema=${encodeURIComponent(schemaName)}` : '';
    return fetchApi(
      `/connectors/${connectionId}/preview?database=${encodeURIComponent(database)}&table=${encodeURIComponent(table)}&limit=${limit}&offset=${offset}${schPart}`,
      {
        method: 'GET',
        headers: authHeader(ownerToken),
        timeoutMs: 20000,
      }
    );
  },

  executeReadonlyQuery: async (
    connectionId: string,
    query: string,
    database: string | undefined,
    ownerToken: string,
    limit: number = 100
  ): Promise<ReadonlyQueryResponse> => {
    return fetchApi(`/connectors/${connectionId}/query`, {
      method: 'POST',
      headers: authHeader(ownerToken),
      body: JSON.stringify({ query, database, limit }),
      timeoutMs: 20000,
    });
  },

  importData: async (
    connectionId: string,
    database: string,
    tables: string[],
    ownerToken: string,
    schemaName?: string,
    maxRows?: number
  ): Promise<ImportDatasetResponse> => {
    return fetchApi(`/connectors/${connectionId}/import`, {
      method: 'POST',
      headers: authHeader(ownerToken),
      body: JSON.stringify({
        database,
        schema_name: schemaName,
        tables,
        table: tables[0],
        max_rows: maxRows,
      }),
      timeoutMs: 90000,
    });
  },

  disconnect: async (
    connectionId: string,
    ownerToken: string
  ): Promise<{ disconnected: boolean; connection_id: string; status: string }> => {
    return fetchApi(`/connectors/${connectionId}/disconnect`, {
      method: 'POST',
      headers: authHeader(ownerToken),
      timeoutMs: 10000,
    });
  },

  nlSql: async (
    connectionId: string,
    table: string,
    question: string,
    ownerToken: string,
    database?: string,
    schemaName?: string
  ): Promise<{ sql: string; columns: string[]; rows: Record<string, unknown>[]; returned_rows: number }> => {
    return fetchApi(`/connectors/${connectionId}/nl-sql`, {
      method: 'POST',
      headers: authHeader(ownerToken),
      body: JSON.stringify({ table, question, database, schema_name: schemaName, limit: 50 }),
      timeoutMs: 30000,
    });
  },
};
