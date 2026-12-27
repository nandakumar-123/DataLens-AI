"use client";

import React, { useState, useRef, useEffect } from 'react';
import {
  Database,
  Server,
  Layers,
  HardDrive,
  Zap,
  Cpu,
  Cloud,
  Box,
  X,
  Eye,
  EyeOff,
  CheckCircle2,
  AlertCircle,
  Table2,
  ChevronRight,
  ChevronLeft,
  ShieldCheck,
  Unplug,
  Loader2,
  ArrowRight,
  RefreshCw,
  Search,
  Terminal,
  Upload,
  Laptop,
  Copy,
  Check,
} from 'lucide-react';
import { Button } from '../ui/Button';
import { DatasetValidationChecklist } from '../upload/DatasetValidationChecklist';
import { FileValidationReport } from '../../lib/api/datasets';
import { resolveApiBaseUrl } from '../../lib/api/client';
import {
  BridgeSessionResponse,
  BridgeStatusResponse,
  connectorsApi,
  ConnectorCredentialsPayload,
  ConnectResponse,
  DbProviderType,
  ImportDatasetResponse,
  PreviewResponse,
  ReadonlyQueryResponse,
  SchemaResponse,
} from '../../lib/api/connectors';

export function isLocalhostAddress(value: string): boolean {
  const clean = (value || '').trim().toLowerCase();
  if (!clean) return false;
  if (clean === 'localhost' || clean === '127.0.0.1' || clean === '0.0.0.0' || clean === '::1') {
    return true;
  }
  return /^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0)(:|\/|$)/i.test(clean) ||
    /^(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis):\/\/(?:[^@]+@)?(localhost|127\.0\.0\.1|0\.0\.0\.0)(:|\/|$)/i.test(clean);
}

export function isHostedEnvironment(): boolean {
  if (typeof window === 'undefined') return false;
  const host = (window.location?.hostname || '').toLowerCase();
  return host !== 'localhost' && host !== '127.0.0.1' && host !== '::1';
}

interface DatabaseConnectorModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImported: (result: ImportDatasetResponse, connection: ConnectResponse | null) => void;
}

type WizardStep = 1 | 2 | 3 | 4;
type ProviderCategory = 'All' | 'SQL' | 'NoSQL & Analytical' | 'Cloud PostgreSQL';

interface ProviderMeta {
  id: DbProviderType;
  name: string;
  category: Exclude<ProviderCategory, 'All'>;
  description: string;
  defaultPort: number | null;
  accent: string;
  badge: string;
  supportLabel: string;
  icon: typeof Database;
}

const CONNECTION_GUIDES: Record<DbProviderType, { steps: string[]; queryExample: string }> = {
  mysql: {
    steps: [
      'Ensure MySQL allows TCP connections on port 3306 (also compatible with PlanetScale & TiDB).',
      'Use a read-only user with SELECT privilege on the target schema.',
      'Enable TLS/SSL when connecting to remote or cloud-hosted MySQL servers.',
    ],
    queryExample: 'SELECT * FROM orders LIMIT 25',
  },
  mariadb: {
    steps: [
      'Connect via TCP on default port 3306 with a read-only MariaDB account.',
      'Provide a Database Name or leave blank to browse accessible databases.',
    ],
    queryExample: 'SELECT * FROM items LIMIT 25',
  },
  postgresql: {
    steps: [
      'Works with PostgreSQL, CockroachDB, TimescaleDB, Railway & Render Postgres.',
      'Paste a full postgresql:// URI or enter Host/Port (5432), Username, and Password.',
      'Choose sslmode=require or verify-full for cloud databases.',
    ],
    queryExample: 'SELECT * FROM public.users LIMIT 25',
  },
  supabase: {
    steps: [
      'Open Supabase Dashboard -> Connect -> Session/Direct Postgres URI.',
      'Paste the URI (SSL is enforced automatically with sslmode=require).',
      'Use the postgres database or specify your target schema after connecting.',
    ],
    queryExample: 'SELECT * FROM public.users LIMIT 25',
  },
  neon: {
    steps: [
      'Copy your Neon Connection String from the Neon Console (keep ?sslmode=require).',
      'Paste it under Connection URI; pooled and direct endpoints are both supported.',
    ],
    queryExample: 'SELECT * FROM public.events LIMIT 25',
  },
  sqlite: {
    steps: [
      'Upload a local .db / .sqlite / .sqlite3 file directly or enter its full disk path.',
      'Opened strictly in read-only URI mode (?mode=ro) so source data is never altered.',
    ],
    queryExample: 'SELECT * FROM customers LIMIT 25',
  },
  duckdb: {
    steps: [
      'Upload a .duckdb file, enter its path, or check In-Memory (:memory:) to test.',
      'File databases open strictly in read-only mode with external access disabled.',
    ],
    queryExample: 'SELECT * FROM events LIMIT 25',
  },
  mssql: {
    steps: [
      'Use port 1433 with SQL Authentication (user/password) or Windows Integrated Auth.',
      'For encrypted cloud SQL Server connections, install Microsoft ODBC Driver 18 for SQL Server.',
      'Use SELECT TOP 25 * instead of LIMIT in the Read-Only Query Runner.',
    ],
    queryExample: 'SELECT TOP 25 * FROM dbo.Invoices',
  },
  mongodb: {
    steps: [
      'For Atlas clusters, select Connection URI and paste your mongodb+srv:// string.',
      'For local auth users defined in admin, append ?authSource=admin to the URI.',
      'In Read-Only Query Runner, pass JSON: {"collection": "name", "filter": {}}.',
    ],
    queryExample: '{"collection": "users", "filter": {}}',
  },
  redis: {
    steps: [
      'Default port is 6379; leave Password blank if local Redis has no auth.',
      'Choose DB index 0–15 and use read-only commands (SCAN, GET, HGETALL).',
    ],
    queryExample: 'SCAN *',
  },
  clickhouse: {
    steps: [
      'Uses ClickHouse HTTP interface: port 8123 (HTTP) or 8443 (HTTPS with TLS checked).',
      'Default username is "default"; all queries execute with readonly=1.',
    ],
    queryExample: 'SELECT * FROM events LIMIT 25',
  },
};

const PROVIDERS: ProviderMeta[] = [
  {
    id: 'mysql',
    name: 'MySQL',
    category: 'SQL',
    description: 'Connect to your MySQL server.',
    defaultPort: 3306,
    accent: 'bg-sky-50 text-sky-700 border-sky-200',
    badge: 'Port 3306',
    supportLabel: 'Cloud + Local Bridge',
    icon: Database,
  },
  {
    id: 'postgresql',
    name: 'PostgreSQL',
    category: 'SQL',
    description: 'Relational SQL with schemas & SSL.',
    defaultPort: 5432,
    accent: 'bg-indigo-50 text-indigo-700 border-indigo-200',
    badge: 'Port 5432',
    supportLabel: 'Cloud + Local Bridge',
    icon: Server,
  },
  {
    id: 'sqlite',
    name: 'SQLite',
    category: 'SQL',
    description: 'Local .db or .sqlite file.',
    defaultPort: null,
    accent: 'bg-slate-100 text-slate-700 border-slate-300',
    badge: 'Local File',
    supportLabel: 'File Upload',
    icon: HardDrive,
  },
  {
    id: 'mssql',
    name: 'Microsoft SQL Server',
    category: 'SQL',
    description: 'SQL or Windows authentication.',
    defaultPort: 1433,
    accent: 'bg-rose-50 text-rose-700 border-rose-200',
    badge: 'Port 1433',
    supportLabel: 'Cloud + Local Bridge',
    icon: Box,
  },
  {
    id: 'mariadb',
    name: 'MariaDB',
    category: 'SQL',
    description: 'Connect to MariaDB database.',
    defaultPort: 3306,
    accent: 'bg-cyan-50 text-cyan-700 border-cyan-200',
    badge: 'Port 3306',
    supportLabel: 'Cloud + Local Bridge',
    icon: Database,
  },
  {
    id: 'mongodb',
    name: 'MongoDB',
    category: 'NoSQL & Analytical',
    description: 'Document collections via URI or host.',
    defaultPort: 27017,
    accent: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    badge: 'Port 27017',
    supportLabel: 'Cloud + Local Bridge',
    icon: Layers,
  },
  {
    id: 'redis',
    name: 'Redis',
    category: 'NoSQL & Analytical',
    description: 'Keys, hashes, lists & structures.',
    defaultPort: 6379,
    accent: 'bg-red-50 text-red-700 border-red-200',
    badge: 'Port 6379',
    supportLabel: 'Cloud + Local Bridge',
    icon: Zap,
  },
  {
    id: 'clickhouse',
    name: 'ClickHouse',
    category: 'NoSQL & Analytical',
    description: 'Columnar OLAP analytics engine.',
    defaultPort: 8123,
    accent: 'bg-amber-50 text-amber-700 border-amber-200',
    badge: 'Port 8123',
    supportLabel: 'Cloud + Local Bridge',
    icon: Cpu,
  },
  {
    id: 'duckdb',
    name: 'DuckDB',
    category: 'NoSQL & Analytical',
    description: 'Local .duckdb file or in-memory.',
    defaultPort: null,
    accent: 'bg-yellow-50 text-yellow-800 border-yellow-200',
    badge: 'Embedded OLAP',
    supportLabel: 'File Upload / Memory',
    icon: HardDrive,
  },
  {
    id: 'supabase',
    name: 'Supabase',
    category: 'Cloud PostgreSQL',
    description: 'Managed Supabase Postgres (SSL).',
    defaultPort: 5432,
    accent: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    badge: 'Cloud SSL',
    supportLabel: 'Cloud',
    icon: Cloud,
  },
  {
    id: 'neon',
    name: 'Neon PostgreSQL',
    category: 'Cloud PostgreSQL',
    description: 'Serverless Neon Postgres (SSL).',
    defaultPort: 5432,
    accent: 'bg-violet-50 text-violet-700 border-violet-200',
    badge: 'Cloud SSL',
    supportLabel: 'Cloud',
    icon: Cloud,
  },
];

export function DatabaseConnectorModal({
  isOpen,
  onClose,
  onImported,
}: DatabaseConnectorModalProps) {
  const [step, setStep] = useState<WizardStep>(1);
  const [categoryFilter, setCategoryFilter] = useState<ProviderCategory>('All');
  const [selectedProvider, setSelectedProvider] = useState<DbProviderType | null>(null);

  // Credentials state (strictly in memory)
  const [inputMode, setInputMode] = useState<'fields' | 'uri'>('fields');
  const [uri, setUri] = useState('');
  const [host, setHost] = useState('localhost');
  const [port, setPort] = useState('3306');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [defaultDb, setDefaultDb] = useState('');
  const [filePath, setFilePath] = useState('');
  const [duckdbInMemory, setDuckdbInMemory] = useState(false);
  const [authMode, setAuthMode] = useState<'sql' | 'windows'>('sql');
  const [sslMode, setSslMode] = useState('prefer');
  const [redisDbIndex, setRedisDbIndex] = useState('0');
  const [useSsl, setUseSsl] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [uploadingDbFile, setUploadingDbFile] = useState(false);
  const dbFileInputRef = useRef<HTMLInputElement>(null);

  // Connection & test state
  const [connectionMode, setConnectionMode] = useState<'cloud' | 'local_bridge' | 'file'>('cloud');
  const [bridgeSession, setBridgeSession] = useState<BridgeSessionResponse | null>(null);
  const [bridgeStatus, setBridgeStatus] = useState<BridgeStatusResponse | null>(null);
  const [creatingBridge, setCreatingBridge] = useState(false);
  const [copiedBridgeCmd, setCopiedBridgeCmd] = useState(false);
  const [showNgrokGuide, setShowNgrokGuide] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testStatus, setTestStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [activeConn, setActiveConn] = useState<ConnectResponse | null>(null);

  // Explorer state
  const [databases, setDatabases] = useState<string[]>([]);
  const [loadingDbs, setLoadingDbs] = useState(false);
  const [selectedDb, setSelectedDb] = useState('');
  const [schemas, setSchemas] = useState<string[]>([]);
  const [selectedSchema, setSelectedSchema] = useState('');
  const [tables, setTables] = useState<string[]>([]);
  const [loadingTables, setLoadingTables] = useState(false);
  const [tableSearch, setTableSearch] = useState('');
  const [selectedTables, setSelectedTables] = useState<Set<string>>(new Set());
  const [previewTargetTable, setPreviewTargetTable] = useState('');

  // Schema, Preview & Read-Only Query state
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [schemaData, setSchemaData] = useState<SchemaResponse | null>(null);
  const [previewData, setPreviewData] = useState<PreviewResponse | null>(null);
  const [previewOffset, setPreviewOffset] = useState(0);
  const [showQueryRunner, setShowQueryRunner] = useState(false);
  const [readonlyQuery, setReadonlyQuery] = useState('');
  const [runningQuery, setRunningQuery] = useState(false);
  const [queryResult, setQueryResult] = useState<ReadonlyQueryResponse | null>(null);
  const [nlQuestion, setNlQuestion] = useState('');
  const [nlSqlRunning, setNlSqlRunning] = useState(false);
  const [nlSqlResult, setNlSqlResult] = useState<{ sql: string; columns: string[]; rows: Record<string, unknown>[]; returned_rows: number } | null>(null);
  const [nlSqlError, setNlSqlError] = useState('');

  // Import / Disconnect state
  const [importing, setImporting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [importPermissionConfirmed, setImportPermissionConfirmed] = useState(false);
  const [importConfidentialityConfirmed, setImportConfidentialityConfirmed] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (!isOpen || connectionMode !== 'local_bridge' || !bridgeSession) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const st = await connectorsApi.getBridgeStatus(
          bridgeSession.bridge_id,
          bridgeSession.owner_token
        );
        if (!cancelled) setBridgeStatus(st);
      } catch {
        // Ignore transient poll errors
      }
    };
    poll();
    const timer = setInterval(poll, 2500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [isOpen, connectionMode, bridgeSession]);

  if (!isOpen) return null;

  const resetWizardState = () => {
    setStep(1);
    setSelectedProvider(null);
    setInputMode('fields');
    setUri('');
    setHost('localhost');
    setPort('3306');
    setUsername('');
    setPassword('');
    setDefaultDb('');
    setFilePath('');
    setDuckdbInMemory(false);
    setAuthMode('sql');
    setSslMode('prefer');
    setRedisDbIndex('0');
    setUseSsl(false);
    setShowPassword(false);
    setTestStatus(null);
    setActiveConn(null);
    setDatabases([]);
    setSelectedDb('');
    setSchemas([]);
    setSelectedSchema('');
    setTables([]);
    setTableSearch('');
    setSelectedTables(new Set());
    setPreviewTargetTable('');
    setSchemaData(null);
    setPreviewData(null);
    setPreviewOffset(0);
    setShowQueryRunner(false);
    setReadonlyQuery('');
    setQueryResult(null);
    setConfirmDisconnect(false);
    setImportPermissionConfirmed(false);
    setImportConfidentialityConfirmed(false);
    setErrorMsg('');
  };

  const chooseProvider = (providerId: DbProviderType) => {
    const meta = PROVIDERS.find((p) => p.id === providerId)!;
    setSelectedProvider(providerId);
    setConnectionMode(providerId === 'sqlite' || providerId === 'duckdb' ? 'file' : 'cloud');
    setPort(meta.defaultPort ? String(meta.defaultPort) : '');
    setInputMode(providerId === 'mongodb' || providerId === 'neon' ? 'uri' : 'fields');
    setUseSsl(providerId === 'supabase' || providerId === 'neon');
    setSslMode(providerId === 'supabase' || providerId === 'neon' ? 'require' : 'prefer');
    setUsername(providerId === 'clickhouse' ? 'default' : providerId === 'postgresql' ? 'postgres' : '');
    setDefaultDb(providerId === 'clickhouse' ? 'default' : providerId === 'supabase' ? 'postgres' : '');
    setFilePath('');
    setDuckdbInMemory(false);
    setShowNgrokGuide(false);
    setTestStatus(null);
    setErrorMsg('');
    setStep(2);
  };

  const handleLocalDbFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingDbFile(true);
    setErrorMsg('');
    try {
      const res = await connectorsApi.uploadLocalDbFile(file);
      setFilePath(res.file_path);
      setDuckdbInMemory(false);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to upload database file.');
    } finally {
      setUploadingDbFile(false);
    }
  };

  const hostedLocalhostBlocked =
    isHostedEnvironment() &&
    connectionMode === 'cloud' &&
    selectedProvider !== 'sqlite' &&
    selectedProvider !== 'duckdb' &&
    (inputMode === 'uri' ? isLocalhostAddress(uri) : isLocalhostAddress(host));

  const backendServerBase = resolveApiBaseUrl().replace(/\/api\/?$/, '');
  const bridgeCliCommand = bridgeSession
    ? `python datalens_bridge.py --server ${backendServerBase} --token ${bridgeSession.bridge_token}`
    : '';

  const handleCreateBridgeSession = async () => {
    setErrorMsg('');
    setCreatingBridge(true);
    try {
      const sess = await connectorsApi.createBridgeSession(bridgeSession?.owner_token);
      setBridgeSession(sess);
      setBridgeStatus({
        bridge_id: sess.bridge_id,
        connected: false,
        expires_at: sess.expires_at,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to create local bridge session.';
      if (typeof err === 'object' && err !== null && 'status' in err && (err as { status?: number }).status === 404) {
        setErrorMsg(
          `Bridge endpoint not found (404) on ${backendServerBase}. The hosted backend is still running an older build—deploy the latest commit on Render and retry.`
        );
      } else {
        setErrorMsg(msg);
      }
    } finally {
      setCreatingBridge(false);
    }
  };

  const handleDisconnectBridge = async () => {
    if (!bridgeSession) return;
    try {
      await connectorsApi.disconnectBridge(bridgeSession.bridge_id, bridgeSession.owner_token);
    } catch {
      // Ignore if already expired
    }
    setBridgeSession(null);
    setBridgeStatus(null);
  };

  const buildPayload = (): ConnectorCredentialsPayload => {
    if (!selectedProvider) throw new Error('Select a database provider first.');
    const bridgeId = connectionMode === 'local_bridge' ? bridgeSession?.bridge_id : undefined;
    if (connectionMode === 'local_bridge' && (!bridgeSession || !bridgeStatus?.connected)) {
      throw new Error('Start and connect your Local DataLens Bridge before testing or connecting.');
    }
    if (selectedProvider === 'sqlite') {
      return { db_type: 'sqlite', file_path: filePath.trim() };
    }
    if (selectedProvider === 'duckdb') {
      return {
        db_type: 'duckdb',
        file_path: duckdbInMemory ? ':memory:' : filePath.trim() || ':memory:',
      };
    }
    if (selectedProvider === 'redis') {
      return {
        db_type: 'redis',
        host: host.trim() || 'localhost',
        port: parseInt(port, 10) || 6379,
        password: password || undefined,
        db: parseInt(redisDbIndex, 10) || 0,
        use_ssl: useSsl,
        bridge_id: bridgeId,
      };
    }
    if (inputMode === 'uri') {
      return {
        db_type: selectedProvider,
        uri: uri.trim(),
        database: defaultDb.trim() || undefined,
        use_ssl: useSsl,
        bridge_id: bridgeId,
      };
    }
    return {
      db_type: selectedProvider,
      host: host.trim(),
      port: parseInt(port, 10) || PROVIDERS.find((p) => p.id === selectedProvider)?.defaultPort || undefined,
      username: username.trim() || undefined,
      password,
      database: defaultDb.trim() || undefined,
      auth_mode: selectedProvider === 'mssql' ? authMode : undefined,
      sslmode: ['postgresql', 'supabase', 'neon'].includes(selectedProvider) ? sslMode : undefined,
      use_ssl: useSsl,
      bridge_id: bridgeId,
    };
  };

  const handleTestConnection = async () => {
    setErrorMsg('');
    setTestStatus(null);
    if (hostedLocalhostBlocked) {
      setTestStatus({
        ok: false,
        message:
          "Your database is running on your local computer. The hosted DataLens AI server cannot directly access your computer's localhost.",
      });
      return;
    }
    setTesting(true);
    try {
      const res = await connectorsApi.testConnection(
        buildPayload(),
        connectionMode === 'local_bridge' ? bridgeSession?.owner_token : undefined
      );
      setTestStatus({ ok: true, message: res.message });
    } catch (err: unknown) {
      setTestStatus({ ok: false, message: err instanceof Error ? err.message : 'Connection test failed.' });
    } finally {
      setTesting(false);
    }
  };

  const handleConnect = async () => {
    setErrorMsg('');
    if (hostedLocalhostBlocked) {
      setErrorMsg(
        "Your database is running on your local computer. The hosted DataLens AI server cannot directly access your computer's localhost."
      );
      return;
    }
    setConnecting(true);
    try {
      const conn = await connectorsApi.connect(
        buildPayload(),
        connectionMode === 'local_bridge' ? bridgeSession?.owner_token : undefined
      );
      setActiveConn(conn);
      setStep(3);
      setLoadingDbs(true);
      const dbsRes = await connectorsApi.listDatabases(conn.connection_id, conn.owner_token);
      setDatabases(dbsRes.databases);
      const initialDb =
        (conn.default_database && dbsRes.databases.includes(conn.default_database)
          ? conn.default_database
          : dbsRes.databases[0]) || '';
      if (initialDb) {
        await handleSelectDatabase(initialDb, conn);
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not establish database connection.');
    } finally {
      setConnecting(false);
      setLoadingDbs(false);
    }
  };

  const handleSelectDatabase = async (dbName: string, connOverride?: ConnectResponse) => {
    const conn = connOverride || activeConn;
    if (!conn) return;
    setSelectedDb(dbName);
    setSelectedSchema('');
    setSchemas([]);
    setTables([]);
    setSelectedTables(new Set());
    setErrorMsg('');
    setLoadingTables(true);
    try {
      const schRes = await connectorsApi.listSchemas(conn.connection_id, dbName, conn.owner_token);
      setSchemas(schRes.schemas);
      const defaultSch = schRes.schemas[0] || '';
      setSelectedSchema(defaultSch);
      const tblRes = await connectorsApi.listTables(
        conn.connection_id,
        dbName,
        conn.owner_token,
        schRes.schemas.length > 1 ? defaultSch : undefined
      );
      setTables(tblRes.tables);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : `Failed to browse ${dbName}.`);
    } finally {
      setLoadingTables(false);
    }
  };

  const handleSelectSchema = async (schName: string) => {
    if (!activeConn || !selectedDb) return;
    setSelectedSchema(schName);
    setLoadingTables(true);
    try {
      const tblRes = await connectorsApi.listTables(
        activeConn.connection_id,
        selectedDb,
        activeConn.owner_token,
        schName
      );
      setTables(tblRes.tables);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : `Failed to list tables for schema ${schName}.`);
    } finally {
      setLoadingTables(false);
    }
  };

  const toggleTableSelection = (tbl: string) => {
    const next = new Set(selectedTables);
    if (next.has(tbl)) {
      next.delete(tbl);
    } else {
      next.add(tbl);
    }
    setSelectedTables(next);
  };

  const loadSchemaAndPreview = async (tableName: string, offsetVal: number = 0) => {
    if (!activeConn || !selectedDb) return;
    setPreviewTargetTable(tableName);
    setImportPermissionConfirmed(false);
    setImportConfidentialityConfirmed(false);
    if (!selectedTables.has(tableName)) {
      setSelectedTables(new Set([...selectedTables, tableName]));
    }
    setErrorMsg('');
    setLoadingPreview(true);
    setStep(4);
    const schemaArg = schemas.length > 1 ? selectedSchema : undefined;
    try {
      const [schemaRes, prevRes] = await Promise.all([
        connectorsApi.getSchema(
          activeConn.connection_id,
          selectedDb,
          tableName,
          activeConn.owner_token,
          schemaArg
        ),
        connectorsApi.previewData(
          activeConn.connection_id,
          selectedDb,
          tableName,
          activeConn.owner_token,
          100,
          offsetVal,
          schemaArg
        ),
      ]);
      setSchemaData(schemaRes);
      setPreviewData(prevRes);
      setPreviewOffset(offsetVal);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to retrieve schema and preview.');
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleRunReadonlyQuery = async () => {
    if (!activeConn || !readonlyQuery.trim()) return;
    setRunningQuery(true);
    setErrorMsg('');
    try {
      const res = await connectorsApi.executeReadonlyQuery(
        activeConn.connection_id,
        readonlyQuery.trim(),
        selectedDb || undefined,
        activeConn.owner_token,
        100
      );
      setQueryResult(res);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Read-only query failed.');
    } finally {
      setRunningQuery(false);
    }
  };

  const handleImportTables = async (overrideTables?: string[]) => {
    if (!activeConn || !selectedDb) return;
    const toImport =
      overrideTables && overrideTables.length > 0
        ? overrideTables
        : selectedTables.size > 0
        ? Array.from(selectedTables)
        : previewTargetTable
        ? [previewTargetTable]
        : [];
    if (toImport.length === 0) {
      setErrorMsg('Please select at least one table or collection to import.');
      return;
    }
    setErrorMsg('');
    setImporting(true);
    try {
      const res = await connectorsApi.importData(
        activeConn.connection_id,
        selectedDb,
        toImport,
        activeConn.owner_token,
        schemas.length > 1 ? selectedSchema : undefined
      );
      onImported(res, activeConn);
      onClose();
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Import failed.');
    } finally {
      setImporting(false);
    }
  };

  const handleDisconnect = async () => {
    if (!activeConn) return;
    setDisconnecting(true);
    setErrorMsg('');
    try {
      await connectorsApi.disconnect(activeConn.connection_id, activeConn.owner_token);
      resetWizardState();
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to disconnect.');
    } finally {
      setDisconnecting(false);
      setConfirmDisconnect(false);
    }
  };

  const buildDatabaseImportReport = (): FileValidationReport[] => {
    if (!previewData && !schemaData) return [];
    const cols = schemaData?.columns || [];
    const totalRows = previewData?.total_rows ?? previewData?.returned_rows ?? 0;
    const readableOk = cols.length > 0 && (previewData?.returned_rows ?? 0) > 0;
    const sensitiveRe =
      /(password|passwd|pwd|secret|token|api_key|apikey|ssn|social_security|aadhaar|aadhar|pan_card|credit_card|card_number|cvv|pin|dob|birth|salary|income|medical|diagnosis|patient|email|phone|mobile|address|ip_address)/i;
    const sensitiveCols = cols.filter((c) => sensitiveRe.test(c.name)).map((c) => c.name);
    const canProceed = readableOk && cols.length > 0;

    return [
      {
        filename: `${selectedDb}.${previewTargetTable}`,
        extension: '.csv',
        file_size_bytes: 0,
        is_media: false,
        media_type: null,
        media_warning: null,
        can_proceed: canProceed,
        overall_status: !canProceed ? 'error' : sensitiveCols.length > 0 ? 'warning' : 'valid',
        summary: {
          rows: totalRows,
          columns: cols.length,
          detected_columns: cols.map((c) => ({ name: c.name, type: c.type })),
          sensitive_columns: sensitiveCols,
        },
        checklist: [
          {
            id: 'supported_format',
            label: 'Supported file format (CSV, XLSX, XLS, JSON, Parquet, TXT)',
            status: 'pass',
            message: 'MCP import normalizes tabular records into UTF-8 CSV via Polars.',
          },
          {
            id: 'not_corrupted_or_encrypted',
            label: 'File is not corrupted or password-protected',
            status: 'pass',
            message: 'Database connection authenticated and read-only stream verified.',
          },
          {
            id: 'within_size_limit',
            label: 'File size is within the allowed limit',
            status: 'pass',
            message: 'Bounded MCP import limit (max 100,000 rows) active.',
          },
          {
            id: 'readable_data',
            label: 'Dataset contains readable data',
            status: readableOk ? 'pass' : 'fail',
            message: readableOk
              ? `Table has ${totalRows.toLocaleString()} readable record(s).`
              : 'Selected table/collection has no readable rows to import.',
          },
          {
            id: 'schema_detected',
            label: 'Column names and data types can be detected',
            status: cols.length > 0 ? 'pass' : 'fail',
            message:
              cols.length > 0
                ? `Detected ${cols.length} column(s) and data types.`
                : 'No columns or fields could be detected.',
          },
          {
            id: 'safe_content',
            label: 'No unsupported or executable file content',
            status: 'pass',
            message: 'Read-only MCP query & scalar sanitization enforced.',
          },
          {
            id: 'upload_permission',
            label: 'User has permission to upload and process the data',
            status: 'pending_confirmation',
            message: 'Confirm authorization before importing this database table.',
          },
          {
            id: 'sensitive_data_check',
            label: 'Sensitive or confidential information is handled appropriately',
            status: sensitiveCols.length > 0 ? 'warn' : 'pass',
            message:
              sensitiveCols.length > 0
                ? `Potential sensitive/PII columns detected: ${sensitiveCols.join(', ')}.`
                : 'No obvious PII/secret column names detected; verify confidentiality compliance.',
          },
        ],
      },
    ];
  };

  const importReports = step === 4 && !loadingPreview ? buildDatabaseImportReport() : [];
  const canImportSelected =
    !loadingPreview &&
    importReports.length > 0 &&
    importReports[0].can_proceed &&
    importPermissionConfirmed &&
    importConfidentialityConfirmed;

  const filteredProviders =
    categoryFilter === 'All'
      ? PROVIDERS
      : PROVIDERS.filter((p) => p.category === categoryFilter);

  const filteredTables = tables.filter((t) =>
    t.toLowerCase().includes(tableSearch.trim().toLowerCase())
  );

  const currentMeta = PROVIDERS.find((p) => p.id === selectedProvider);

  const stepLabels = [
    { num: 1, label: 'Database (11)' },
    { num: 2, label: 'Credentials' },
    { num: 3, label: 'Explorer' },
    { num: 4, label: 'Preview & Import' },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="db-connector-modal-title"
    >
      <div className="bg-white w-full max-w-5xl rounded-2xl border border-gray-200 shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="px-6 py-4 border-b border-gray-100 bg-gray-50/70 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shrink-0">
              <Database className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <h2 id="db-connector-modal-title" className="text-base font-bold text-gray-900 truncate">
                Connect Database via MCP
              </h2>
              <p className="text-xs text-gray-500 truncate">
                {activeConn
                  ? `Connected: ${activeConn.display_label}${activeConn.server_version ? ` (${activeConn.server_version})` : ''}`
                  : '11 SQL, NoSQL, Analytical & Cloud PostgreSQL MCP connectors'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {activeConn && (
              confirmDisconnect ? (
                <div className="flex items-center gap-1.5 bg-red-50 border border-red-200 rounded-lg px-2.5 py-1">
                  <span className="text-xs font-medium text-red-700">Disconnect?</span>
                  <button
                    type="button"
                    onClick={handleDisconnect}
                    disabled={disconnecting}
                    className="text-xs font-bold text-red-700 hover:underline px-1"
                  >
                    {disconnecting ? 'Closing...' : 'Yes'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmDisconnect(false)}
                    className="text-xs text-gray-500 hover:text-gray-700 px-1"
                  >
                    No
                  </button>
                </div>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setConfirmDisconnect(true)}
                  className="text-red-600 border-red-200 hover:bg-red-50"
                >
                  <Unplug className="w-3.5 h-3.5 mr-1.5" />
                  Disconnect
                </Button>
              )
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-lg text-gray-400 hover:text-gray-700 hover:bg-gray-100 transition-colors"
              aria-label="Close modal"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Step Indicator */}
        <div className="px-6 py-3 border-b border-gray-100 bg-white">
          <div className="flex items-center justify-between max-w-2xl mx-auto">
            {stepLabels.map((item, idx) => {
              const isCompleted = step > item.num;
              const isActive = step === item.num;
              return (
                <React.Fragment key={item.num}>
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-6 h-6 rounded-full text-xs font-bold flex items-center justify-center transition-colors ${
                        isCompleted
                          ? 'bg-emerald-600 text-white'
                          : isActive
                          ? 'bg-indigo-600 text-white'
                          : 'bg-gray-100 text-gray-400'
                      }`}
                    >
                      {isCompleted ? '✓' : item.num}
                    </span>
                    <span
                      className={`text-xs font-semibold hidden sm:inline ${
                        isActive ? 'text-gray-900' : isCompleted ? 'text-emerald-700' : 'text-gray-400'
                      }`}
                    >
                      {item.label}
                    </span>
                  </div>
                  {idx < stepLabels.length - 1 && (
                    <div className={`flex-1 h-0.5 mx-3 ${step > item.num ? 'bg-emerald-500' : 'bg-gray-200'}`} />
                  )}
                </React.Fragment>
              );
            })}
          </div>
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto flex-1 space-y-5">
          {errorMsg && (
            <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm flex items-start gap-2.5">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* STEP 1: Select from all 11 Databases */}
          {step === 1 && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-base font-bold text-gray-900">Choose a Database Connector</h3>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Select any SQL, NoSQL, analytical, or cloud database powered by MCP.
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(['All', 'SQL', 'NoSQL & Analytical', 'Cloud PostgreSQL'] as ProviderCategory[]).map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setCategoryFilter(cat)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                        categoryFilter === cat
                          ? 'bg-indigo-600 text-white border-indigo-600'
                          : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-50'
                      }`}
                    >
                      {cat === 'All' ? 'All (11)' : cat}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
                {filteredProviders.map((prov) => {
                  const Icon = prov.icon;
                  return (
                    <div
                      key={prov.id}
                      className="p-4 rounded-xl border border-gray-200 bg-white hover:border-indigo-300 hover:shadow-md transition-all flex flex-col justify-between"
                    >
                      <div>
                        <div className="flex items-center justify-between mb-3">
                          <div className={`w-10 h-10 rounded-xl border flex items-center justify-center ${prov.accent}`}>
                            <Icon className="w-5 h-5" />
                          </div>
                          <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-gray-100 text-gray-600">
                            {prov.badge}
                          </span>
                        </div>
                        <h4 className="text-sm font-bold text-gray-900">{prov.name}</h4>
                        <p className="text-xs text-gray-500 mt-1">{prov.description}</p>
                        <span className="inline-block mt-2 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
                          {prov.supportLabel}
                        </span>
                      </div>
                      <Button
                        variant="primary"
                        size="sm"
                        className="mt-4 w-full"
                        onClick={() => chooseProvider(prov.id)}
                      >
                        Connect
                      </Button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* STEP 2: Engine-Specific Connection Form */}
          {step === 2 && selectedProvider && currentMeta && (
            <div className="space-y-5">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-gray-900">{currentMeta.name} Connection Details</h3>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Choose how your database is hosted, then enter credentials you are authorized to access.
                  </p>
                </div>
                <Button variant="ghost" size="sm" onClick={() => setStep(1)}>
                  <ChevronLeft className="w-4 h-4 mr-1" /> Change Database
                </Button>
              </div>

              {/* 3-Mode Connection Selector */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <button
                  type="button"
                  disabled={selectedProvider === 'sqlite' || selectedProvider === 'duckdb'}
                  onClick={() => setConnectionMode('cloud')}
                  className={`p-3 rounded-xl border text-left transition-all ${
                    connectionMode === 'cloud'
                      ? 'border-indigo-600 bg-indigo-50/70 ring-1 ring-indigo-600'
                      : 'border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-45'
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-bold text-gray-900">
                    <Cloud className="w-4 h-4 text-indigo-600" />
                    <span>A. Cloud Database</span>
                  </div>
                  <p className="text-[11px] text-gray-500 mt-1">Public host, URI, or ngrok TCP tunnel</p>
                </button>

                <button
                  type="button"
                  disabled={selectedProvider === 'sqlite' || selectedProvider === 'duckdb'}
                  onClick={() => setConnectionMode('local_bridge')}
                  className={`p-3 rounded-xl border text-left transition-all ${
                    connectionMode === 'local_bridge'
                      ? 'border-indigo-600 bg-indigo-50/70 ring-1 ring-indigo-600'
                      : 'border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-45'
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-bold text-gray-900">
                    <Laptop className="w-4 h-4 text-emerald-600" />
                    <span>B. Local Database (Bridge)</span>
                  </div>
                  <p className="text-[11px] text-gray-500 mt-1">Secure outbound bridge from your PC</p>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    if (selectedProvider !== 'sqlite' && selectedProvider !== 'duckdb') {
                      chooseProvider('sqlite');
                    } else {
                      setConnectionMode('file');
                    }
                  }}
                  className={`p-3 rounded-xl border text-left transition-all ${
                    connectionMode === 'file'
                      ? 'border-indigo-600 bg-indigo-50/70 ring-1 ring-indigo-600'
                      : 'border-gray-200 bg-white hover:bg-gray-50'
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-bold text-gray-900">
                    <HardDrive className="w-4 h-4 text-amber-600" />
                    <span>C. Database File Upload</span>
                  </div>
                  <p className="text-[11px] text-gray-500 mt-1">Upload .db, .sqlite, .sqlite3, .duckdb</p>
                </button>
              </div>

              {/* Hosted Localhost Warning Banner */}
              {hostedLocalhostBlocked && (
                <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 text-xs space-y-2.5">
                  <div className="flex items-start gap-2 font-bold">
                    <AlertCircle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                    <span>
                      Your database is running on your local computer. The hosted DataLens AI server cannot directly access your computer&apos;s localhost.
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-2 pl-6">
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      onClick={() => setConnectionMode('local_bridge')}
                    >
                      Use Local Bridge
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setShowNgrokGuide(true)}
                    >
                      Use ngrok TCP Tunnel
                    </Button>
                  </div>
                </div>
              )}

              {/* Local Bridge Setup & Live Status Panel */}
              {connectionMode === 'local_bridge' && (
                <div className="p-4 rounded-xl bg-emerald-50/60 border border-emerald-200 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`w-2.5 h-2.5 rounded-full ${
                          bridgeStatus?.connected ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'
                        }`}
                      />
                      <span className="font-bold text-gray-900">
                        {bridgeStatus?.connected
                          ? `Bridge Connected (${bridgeStatus.client_label || 'Local PC'})`
                          : bridgeSession
                          ? 'Waiting for local bridge process...'
                          : 'Local Bridge Not Started'}
                      </span>
                    </div>
                    {!bridgeSession ? (
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        isLoading={creatingBridge}
                        onClick={handleCreateBridgeSession}
                      >
                        Generate Bridge Token
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={handleDisconnectBridge}
                        className="text-red-600 border-red-200 hover:bg-red-50"
                      >
                        <Unplug className="w-3.5 h-3.5 mr-1" /> Disconnect Bridge
                      </Button>
                    )}
                  </div>

                  {!bridgeStatus?.connected && (
                    <div className="space-y-2.5 pt-2 border-t border-emerald-200/70">
                      <div className="grid grid-cols-1 gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold shrink-0">1</span>
                          <a
                            href={connectorsApi.getBridgeDownloadUrl()}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs shadow-xs transition-colors"
                          >
                            <Upload className="w-3.5 h-3.5 rotate-180" />
                            <span>Download Bridge (.zip)</span>
                          </a>
                          <span className="text-[11px] text-gray-600">
                            Extract anywhere on your PC (no GitHub repo needed).
                          </span>
                        </div>

                        <div className="flex items-start gap-2">
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold shrink-0 mt-0.5">2</span>
                          <p className="text-gray-700">
                            Open a terminal inside the extracted folder and install once:{' '}
                            <code className="font-mono bg-white px-1.5 py-0.5 rounded border border-emerald-200">
                              pip install -r requirements_bridge.txt
                            </code>
                          </p>
                        </div>

                        <div className="flex items-start gap-2">
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold shrink-0 mt-0.5">3</span>
                          <div className="flex-1 min-w-0 space-y-1.5">
                            <p className="text-gray-700">
                              {bridgeSession
                                ? 'Paste and run this command in that same folder:'
                                : 'Click Generate Bridge Token above to get your run command.'}
                            </p>
                            {bridgeSession && (
                              <div className="flex items-center gap-2 bg-slate-900 text-emerald-300 p-2.5 rounded-lg font-mono text-[11px] overflow-x-auto">
                                <span className="flex-1 whitespace-nowrap">{bridgeCliCommand}</span>
                                <button
                                  type="button"
                                  onClick={() => {
                                    navigator.clipboard?.writeText(bridgeCliCommand);
                                    setCopiedBridgeCmd(true);
                                    setTimeout(() => setCopiedBridgeCmd(false), 2000);
                                  }}
                                  className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-white shrink-0"
                                  aria-label="Copy bridge command"
                                >
                                  {copiedBridgeCmd ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                                </button>
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                      <p className="text-[11px] text-gray-500 pl-7">
                        Short-lived token expires in 15 minutes. No inbound firewall ports required; queries run in read-only mode on your PC.
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* Guided ngrok TCP Tunnel Panel */}
              {connectionMode === 'cloud' && selectedProvider !== 'sqlite' && selectedProvider !== 'duckdb' && (
                <div className="rounded-xl border border-gray-200 bg-gray-50/70 p-3 text-xs">
                  <button
                    type="button"
                    onClick={() => setShowNgrokGuide((v) => !v)}
                    className="w-full flex items-center justify-between font-semibold text-gray-800"
                  >
                    <span>Optional: Connect Local DB via ngrok TCP Tunnel</span>
                    <span className="text-indigo-600">{showNgrokGuide ? 'Hide Guide' : 'Show Guide'}</span>
                  </button>
                  {showNgrokGuide && (
                    <div className="mt-2.5 pt-2.5 border-t border-gray-200 space-y-2 text-gray-600">
                      <p>
                        1. Create a <strong>read-only</strong> database user (never expose <code className="font-mono">root</code>).
                      </p>
                      <p>2. Start an explicit TCP tunnel on your PC for your database port:</p>
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 font-mono text-[11px]">
                        <div className="bg-white p-1.5 rounded border border-gray-200">MySQL: ngrok tcp 3306</div>
                        <div className="bg-white p-1.5 rounded border border-gray-200">Postgres: ngrok tcp 5432</div>
                        <div className="bg-white p-1.5 rounded border border-gray-200">Mongo: ngrok tcp 27017</div>
                        <div className="bg-white p-1.5 rounded border border-gray-200">Redis: ngrok tcp 6379</div>
                      </div>
                      <p>
                        3. Paste the generated <code className="font-mono">0.tcp.*.ngrok.io</code> host and port above. The tunnel stops immediately when you close ngrok.
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* URI vs Fields Toggle for Postgres / MongoDB / Supabase / Neon */}
              {['mongodb', 'postgresql', 'supabase', 'neon'].includes(selectedProvider) && (
                <div className="inline-flex rounded-lg border border-gray-200 bg-gray-50 p-1">
                  <button
                    type="button"
                    onClick={() => setInputMode('fields')}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors ${
                      inputMode === 'fields' ? 'bg-white text-gray-900 shadow-xs' : 'text-gray-500'
                    }`}
                  >
                    Connection Fields
                  </button>
                  <button
                    type="button"
                    onClick={() => setInputMode('uri')}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors ${
                      inputMode === 'uri' ? 'bg-white text-gray-900 shadow-xs' : 'text-gray-500'
                    }`}
                  >
                    Connection URI
                  </button>
                </div>
              )}

              {/* SQLite / DuckDB File Form */}
              {(selectedProvider === 'sqlite' || selectedProvider === 'duckdb') && (
                <div className="space-y-4">
                  {selectedProvider === 'duckdb' && (
                    <label className="flex items-center gap-2 text-xs font-medium text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={duckdbInMemory}
                        onChange={(e) => setDuckdbInMemory(e.target.checked)}
                        className="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>Use ephemeral in-memory DuckDB (:memory:)</span>
                    </label>
                  )}

                  {!duckdbInMemory && (
                    <div className="space-y-3">
                      <div>
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                          Database File Path
                        </label>
                        <input
                          type="text"
                          value={filePath}
                          onChange={(e) => setFilePath(e.target.value)}
                          placeholder={
                            selectedProvider === 'sqlite'
                              ? 'C:\\path\\to\\database.db'
                              : 'C:\\path\\to\\analytics.duckdb'
                          }
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 font-mono"
                        />
                      </div>

                      <div className="flex items-center gap-3">
                        <input
                          ref={dbFileInputRef}
                          type="file"
                          accept=".db,.sqlite,.sqlite3,.duckdb"
                          className="hidden"
                          onChange={handleLocalDbFileUpload}
                        />
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          isLoading={uploadingDbFile}
                          onClick={() => dbFileInputRef.current?.click()}
                        >
                          <Upload className="w-3.5 h-3.5 mr-1.5" />
                          Upload Local DB File
                        </Button>
                        <span className="text-xs text-gray-500">
                          Or upload a .db / .sqlite / .duckdb file directly
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Connection URI Input */}
              {['mongodb', 'postgresql', 'supabase', 'neon'].includes(selectedProvider) &&
                inputMode === 'uri' && (
                  <div className="space-y-4">
                    <div>
                      <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                        {currentMeta.name} Connection URI
                      </label>
                      <input
                        type="text"
                        value={uri}
                        onChange={(e) => setUri(e.target.value)}
                        placeholder={
                          selectedProvider === 'mongodb'
                            ? 'mongodb+srv://user:password@cluster.mongodb.net'
                            : 'postgresql://user:password@host.example.com:5432/postgres?sslmode=require'
                        }
                        className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                        Default Database (Optional)
                      </label>
                      <input
                        type="text"
                        value={defaultDb}
                        onChange={(e) => setDefaultDb(e.target.value)}
                        placeholder="postgres"
                        className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>
                  </div>
                )}

              {/* Structured Host / Port / Auth Form */}
              {selectedProvider !== 'sqlite' &&
                selectedProvider !== 'duckdb' &&
                !(
                  ['mongodb', 'postgresql', 'supabase', 'neon'].includes(selectedProvider) &&
                  inputMode === 'uri'
                ) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-gray-700 mb-1.5">Host</label>
                      <input
                        type="text"
                        value={host}
                        onChange={(e) => setHost(e.target.value)}
                        placeholder="localhost or db.example.com"
                        className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-gray-700 mb-1.5">Port</label>
                      <input
                        type="number"
                        value={port}
                        onChange={(e) => setPort(e.target.value)}
                        className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                    </div>

                    {selectedProvider === 'mssql' && (
                      <div className="sm:col-span-2">
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                          Authentication Mode
                        </label>
                        <select
                          value={authMode}
                          onChange={(e) => setAuthMode(e.target.value as 'sql' | 'windows')}
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        >
                          <option value="sql">SQL Server Authentication (Username & Password)</option>
                          <option value="windows">Windows Integrated Authentication</option>
                        </select>
                      </div>
                    )}

                    {selectedProvider !== 'redis' && !(selectedProvider === 'mssql' && authMode === 'windows') && (
                      <div>
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">Username</label>
                        <input
                          type="text"
                          value={username}
                          onChange={(e) => setUsername(e.target.value)}
                          placeholder="readonly_user"
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        />
                      </div>
                    )}

                    {!(selectedProvider === 'mssql' && authMode === 'windows') && (
                      <div>
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                          Password {selectedProvider === 'redis' ? '(Optional)' : ''}
                        </label>
                        <div className="relative">
                          <input
                            type={showPassword ? 'text' : 'password'}
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="••••••••"
                            className="w-full px-3.5 py-2.5 pr-10 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                          />
                          <button
                            type="button"
                            onClick={() => setShowPassword(!showPassword)}
                            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-700"
                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                          >
                            {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                          </button>
                        </div>
                      </div>
                    )}

                    {selectedProvider === 'redis' ? (
                      <div>
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                          Database Index (0–15)
                        </label>
                        <input
                          type="number"
                          min={0}
                          max={15}
                          value={redisDbIndex}
                          onChange={(e) => setRedisDbIndex(e.target.value)}
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        />
                      </div>
                    ) : (
                      <div className="sm:col-span-2">
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">
                          Database Name (Optional)
                        </label>
                        <input
                          type="text"
                          value={defaultDb}
                          onChange={(e) => setDefaultDb(e.target.value)}
                          placeholder="Leave blank to browse accessible databases"
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        />
                      </div>
                    )}

                    {['postgresql', 'supabase', 'neon'].includes(selectedProvider) && (
                      <div className="sm:col-span-2">
                        <label className="block text-xs font-semibold text-gray-700 mb-1.5">SSL Mode</label>
                        <select
                          value={sslMode}
                          onChange={(e) => setSslMode(e.target.value)}
                          className="w-full px-3.5 py-2.5 text-sm border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        >
                          <option value="prefer">prefer (Default)</option>
                          <option value="require">require (Recommended for Cloud)</option>
                          <option value="verify-full">verify-full</option>
                          <option value="disable">disable (Local only)</option>
                        </select>
                      </div>
                    )}
                  </div>
                )}

              {selectedProvider !== 'sqlite' && selectedProvider !== 'duckdb' && (
                <label className="flex items-center gap-2 text-xs text-gray-600 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={useSsl}
                    onChange={(e) => {
                      const checked = e.target.checked;
                      setUseSsl(checked);
                      if (selectedProvider === 'clickhouse') {
                        if (checked && port === '8123') setPort('8443');
                        if (!checked && port === '8443') setPort('8123');
                      }
                    }}
                    className="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  <span>
                    Enable TLS/SSL secure transport
                    {selectedProvider === 'clickhouse' ? ' (auto-switches port 8123 ↔ 8443)' : ''}
                  </span>
                </label>
              )}

              {/* Provider-Specific Connection Guide */}
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700 space-y-1.5">
                <div className="font-bold text-slate-900">How to Connect — {currentMeta.name}</div>
                <ul className="list-disc list-inside space-y-1 text-slate-600">
                  {CONNECTION_GUIDES[selectedProvider].steps.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>

              <div className="p-3 rounded-xl bg-indigo-50/60 border border-indigo-100 flex items-start gap-2.5 text-xs text-indigo-900">
                <ShieldCheck className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                <span>
                  Read-only MCP access is enforced. Passwords are encrypted with Fernet in SQLite, scoped to your session, and wiped on disconnect.
                </span>
              </div>

              {testStatus && (
                <div
                  className={`p-3.5 rounded-xl border text-sm flex items-center gap-2.5 ${
                    testStatus.ok
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                      : 'bg-red-50 border-red-200 text-red-700'
                  }`}
                >
                  {testStatus.ok ? (
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 shrink-0" />
                  )}
                  <span>{testStatus.message}</span>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-end gap-3 pt-2 border-t border-gray-100">
                <Button variant="outline" onClick={handleTestConnection} isLoading={testing}>
                  Test Connection
                </Button>
                <Button variant="primary" onClick={handleConnect} isLoading={connecting}>
                  Connect & Browse <ArrowRight className="w-4 h-4 ml-1.5" />
                </Button>
              </div>
            </div>
          )}

          {/* STEP 3: Database Explorer (Databases, Schemas, Search, Multi-Select Tables) */}
          {step === 3 && activeConn && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-gray-900">Database Explorer</h3>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Browse databases, filter tables, preview up to 100 rows, or select multiple tables to import.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={async () => {
                      setLoadingDbs(true);
                      try {
                        const r = await connectorsApi.listDatabases(
                          activeConn.connection_id,
                          activeConn.owner_token
                        );
                        setDatabases(r.databases);
                      } finally {
                        setLoadingDbs(false);
                      }
                    }}
                  >
                    <RefreshCw className="w-3.5 h-3.5 mr-1.5" /> Refresh
                  </Button>
                  {selectedTables.size > 0 && (
                    <Button
                      variant="primary"
                      size="sm"
                      isLoading={importing}
                      onClick={() => handleImportTables()}
                    >
                      Import Selected ({selectedTables.size}) <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {/* Left Column: Databases & Schemas */}
                <div className="border border-gray-200 rounded-xl overflow-hidden flex flex-col">
                  <div className="px-4 py-2.5 bg-gray-50 border-b border-gray-200 text-xs font-bold uppercase tracking-wider text-gray-600">
                    Databases ({databases.length})
                  </div>
                  <div className="max-h-52 overflow-y-auto divide-y divide-gray-100">
                    {loadingDbs ? (
                      <div className="p-6 text-center text-xs text-gray-500 flex items-center justify-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-600" /> Loading...
                      </div>
                    ) : databases.length === 0 ? (
                      <div className="p-6 text-center text-xs text-gray-400">No databases found.</div>
                    ) : (
                      databases.map((dbName) => (
                        <button
                          key={dbName}
                          type="button"
                          onClick={() => handleSelectDatabase(dbName)}
                          className={`w-full px-4 py-2.5 text-left text-sm flex items-center justify-between transition-colors ${
                            selectedDb === dbName
                              ? 'bg-indigo-50 text-indigo-700 font-semibold'
                              : 'hover:bg-gray-50 text-gray-700'
                          }`}
                        >
                          <span className="truncate">{dbName}</span>
                          <ChevronRight className="w-4 h-4 shrink-0 opacity-60" />
                        </button>
                      ))
                    )}
                  </div>

                  {schemas.length > 1 && (
                    <div className="p-3 border-t border-gray-200 bg-gray-50/70">
                      <label className="block text-[11px] font-bold uppercase tracking-wider text-gray-500 mb-1">
                        Schema / Type Group
                      </label>
                      <select
                        value={selectedSchema}
                        onChange={(e) => handleSelectSchema(e.target.value)}
                        className="w-full px-2.5 py-1.5 text-xs border border-gray-300 rounded-lg bg-white"
                      >
                        {schemas.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
                </div>

                {/* Right Columns: Searchable Multi-Select Tables / Collections / Keys */}
                <div className="md:col-span-2 border border-gray-200 rounded-xl overflow-hidden flex flex-col">
                  <div className="px-4 py-2 bg-gray-50 border-b border-gray-200 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-gray-600">
                      {activeConn.db_type === 'mongodb'
                        ? 'Collections'
                        : activeConn.db_type === 'redis'
                        ? 'Keys & Structures'
                        : 'Tables'}{' '}
                      ({filteredTables.length})
                    </span>
                    <div className="relative w-full sm:w-56">
                      <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={tableSearch}
                        onChange={(e) => setTableSearch(e.target.value)}
                        placeholder="Search tables..."
                        className="w-full pl-8 pr-2.5 py-1 text-xs border border-gray-300 rounded-md bg-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-gray-100">
                    {!selectedDb ? (
                      <div className="p-8 text-center text-xs text-gray-400">
                        Select a database on the left to browse.
                      </div>
                    ) : loadingTables ? (
                      <div className="p-8 text-center text-xs text-gray-500 flex items-center justify-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-600" /> Loading...
                      </div>
                    ) : filteredTables.length === 0 ? (
                      <div className="p-8 text-center text-xs text-gray-400">No matching tables found.</div>
                    ) : (
                      filteredTables.map((tbl) => {
                        const checked = selectedTables.has(tbl);
                        return (
                          <div
                            key={tbl}
                            className={`px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-gray-50 ${
                              checked ? 'bg-indigo-50/40' : ''
                            }`}
                          >
                            <label className="flex items-center gap-2.5 min-w-0 cursor-pointer flex-1">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleTableSelection(tbl)}
                                className="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
                              />
                              <Table2 className="w-4 h-4 text-gray-400 shrink-0" />
                              <span className="text-sm text-gray-800 truncate">{tbl}</span>
                            </label>
                            <button
                              type="button"
                              onClick={() => loadSchemaAndPreview(tbl, 0)}
                              className="text-xs font-semibold text-indigo-600 hover:underline shrink-0"
                            >
                              Preview &rarr;
                            </button>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* STEP 4: Schema, Preview (100 rows), Read-Only Query & Import */}
          {step === 4 && activeConn && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-gray-900">
                    {selectedDb}.{previewTargetTable}
                  </h3>
                  <p className="text-xs text-gray-500">
                    {previewData?.total_rows !== undefined && previewData?.total_rows !== null
                      ? `${previewData.total_rows.toLocaleString()} total records · `
                      : ''}
                    {schemaData ? `${schemaData.columns.length} columns` : 'Inspecting schema...'}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setShowQueryRunner(!showQueryRunner)}
                  >
                    <Terminal className="w-3.5 h-3.5 mr-1.5" />
                    {showQueryRunner ? 'Hide Read-Only Query' : 'Read-Only Query'}
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => setStep(3)}>
                    <ChevronLeft className="w-4 h-4 mr-1" /> Back to Explorer
                  </Button>
                </div>
              </div>

              {showQueryRunner && (
                <div className="p-4 rounded-xl bg-gray-50 border border-gray-200 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-gray-700">
                      Read-Only Query Runner (SELECT / SHOW / Redis SCAN)
                    </span>
                    <Button
                      variant="primary"
                      size="sm"
                      isLoading={runningQuery}
                      onClick={handleRunReadonlyQuery}
                    >
                      Run Query
                    </Button>
                  </div>
                  <textarea
                    rows={2}
                    value={readonlyQuery}
                    onChange={(e) => setReadonlyQuery(e.target.value)}
                    placeholder={
                      selectedProvider
                        ? CONNECTION_GUIDES[selectedProvider].queryExample
                        : `SELECT * FROM ${previewTargetTable} LIMIT 25`
                    }
                    className="w-full px-3 py-2 text-xs font-mono border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  {queryResult && (
                    <div className="space-y-2">
                      <div className="text-xs text-emerald-700 font-medium">
                        Query returned {queryResult.returned_rows} row(s) ({queryResult.columns.join(', ')}).
                      </div>
                      {queryResult.rows.length > 0 && (
                        <div className="overflow-x-auto max-h-48 border border-gray-200 rounded-lg bg-white">
                          <table className="min-w-full divide-y divide-gray-200 text-xs">
                            <thead className="bg-gray-50 sticky top-0">
                              <tr>
                                {queryResult.columns.map((col) => (
                                  <th key={col} className="px-2.5 py-1.5 text-left font-semibold text-gray-700 whitespace-nowrap">
                                    {col}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-gray-100">
                              {queryResult.rows.slice(0, 25).map((row, idx) => (
                                <tr key={idx}>
                                  {queryResult.columns.map((col) => (
                                    <td key={col} className="px-2.5 py-1.5 text-gray-600 whitespace-nowrap max-w-[180px] truncate">
                                      {row[col] === null || row[col] === undefined ? 'null' : String(row[col])}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {loadingPreview ? (
                <div className="p-12 border border-gray-200 rounded-xl text-center text-sm text-gray-500 flex flex-col items-center gap-3">
                  <Loader2 className="w-7 h-7 animate-spin text-indigo-600" />
                  <span>Fetching schema & sample rows via MCP...</span>
                </div>
              ) : (
                <>
                  {schemaData && schemaData.columns.length > 0 && (
                    <div className="p-3.5 rounded-xl bg-gray-50 border border-gray-200">
                      <div className="text-xs font-bold text-gray-600 uppercase tracking-wider mb-2">
                        Detected Schema
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {schemaData.columns.map((col) => (
                          <span
                            key={col.name}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-white border border-gray-200 text-xs"
                          >
                            <span className="font-semibold text-gray-800">{col.name}</span>
                            <span className="text-indigo-600 font-mono text-[11px]">{col.type}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {previewData && (
                    <div className="border border-gray-200 rounded-xl overflow-hidden">
                      <div className="overflow-x-auto max-h-64">
                        <table className="min-w-full divide-y divide-gray-200 text-xs">
                          <thead className="bg-gray-50 sticky top-0">
                            <tr>
                              {previewData.columns.map((col) => (
                                <th
                                  key={col}
                                  className="px-3 py-2 text-left font-semibold text-gray-700 whitespace-nowrap"
                                >
                                  {col}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-gray-100 bg-white">
                            {previewData.rows.length === 0 ? (
                              <tr>
                                <td
                                  colSpan={Math.max(1, previewData.columns.length)}
                                  className="px-4 py-8 text-center text-gray-400"
                                >
                                  No rows available.
                                </td>
                              </tr>
                            ) : (
                              previewData.rows.map((row, rIdx) => (
                                <tr key={rIdx} className="hover:bg-gray-50">
                                  {previewData.columns.map((col) => (
                                    <td
                                      key={col}
                                      className="px-3 py-2 text-gray-600 whitespace-nowrap max-w-[200px] truncate"
                                    >
                                      {row[col] === null || row[col] === undefined ? (
                                        <span className="text-gray-300 italic">null</span>
                                      ) : (
                                        String(row[col])
                                      )}
                                    </td>
                                  ))}
                                </tr>
                              ))
                            )}
                          </tbody>
                        </table>
                      </div>

                      <div className="px-4 py-2.5 bg-gray-50 border-t border-gray-200 flex items-center justify-between text-xs text-gray-500">
                        <span>
                          Showing {previewData.returned_rows} rows (offset {previewOffset})
                        </span>
                        <div className="flex items-center gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={previewOffset === 0 || loadingPreview}
                            onClick={() =>
                              loadSchemaAndPreview(previewTargetTable, Math.max(0, previewOffset - 100))
                            }
                          >
                            Previous
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={previewData.returned_rows < 100 || loadingPreview}
                            onClick={() =>
                              loadSchemaAndPreview(previewTargetTable, previewOffset + 100)
                            }
                          >
                            Next
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* AI SQL Copilot */}
                  {activeConn?.db_type !== 'mongodb' && activeConn?.db_type !== 'redis' && previewTargetTable && (
                    <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-indigo-900">AI SQL Copilot (Natural Language → Read-Only SQL)</span>
                        <span className="text-[10px] font-semibold text-indigo-600 bg-white px-2 py-0.5 rounded border border-indigo-200">
                          Table: {previewTargetTable}
                        </span>
                      </div>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          value={nlQuestion}
                          onChange={(e) => setNlQuestion(e.target.value)}
                          placeholder={`Ask a question about ${previewTargetTable} (e.g. "Show top 10 rows sorted by amount")`}
                          className="flex-1 px-3 py-2 rounded-lg border border-indigo-200 bg-white text-xs text-slate-800"
                        />
                        <Button
                          variant="primary"
                          size="sm"
                          disabled={nlSqlRunning || !nlQuestion.trim() || !activeConn?.connection_id || !activeConn?.owner_token}
                          onClick={async () => {
                            if (!activeConn?.connection_id || !activeConn?.owner_token || !nlQuestion.trim()) return;
                            setNlSqlRunning(true);
                            setNlSqlError('');
                            try {
                              const res = await connectorsApi.nlSql(
                                activeConn.connection_id,
                                previewTargetTable,
                                nlQuestion.trim(),
                                activeConn.owner_token,
                                selectedDb || undefined,
                                selectedSchema || undefined
                              );
                              setNlSqlResult(res);
                            } catch (err: unknown) {
                              setNlSqlError(err instanceof Error ? err.message : 'AI SQL query failed.');
                            } finally {
                              setNlSqlRunning(false);
                            }
                          }}
                        >
                          {nlSqlRunning ? 'Running...' : 'Ask AI SQL'}
                        </Button>
                      </div>
                      {nlSqlError && <p className="text-xs text-rose-600 font-medium">{nlSqlError}</p>}
                      {nlSqlResult && (
                        <div className="space-y-2">
                          <pre className="p-2.5 rounded-lg bg-slate-900 text-emerald-300 text-[11px] font-mono overflow-x-auto">
                            {nlSqlResult.sql}
                          </pre>
                          <p className="text-[11px] text-slate-600 font-medium">
                            Returned {nlSqlResult.returned_rows} row(s) across {nlSqlResult.columns.length} column(s).
                          </p>
                          {nlSqlResult.rows.length > 0 && (
                            <div className="overflow-x-auto max-h-48 border border-indigo-100 rounded-lg bg-white">
                              <table className="min-w-full divide-y divide-gray-200 text-xs">
                                <thead className="bg-gray-50 sticky top-0">
                                  <tr>
                                    {nlSqlResult.columns.map((col) => (
                                      <th key={col} className="px-2.5 py-1.5 text-left font-semibold text-gray-700 whitespace-nowrap">
                                        {col}
                                      </th>
                                    ))}
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-gray-100">
                                  {nlSqlResult.rows.slice(0, 25).map((row, idx) => (
                                    <tr key={idx}>
                                      {nlSqlResult.columns.map((col) => (
                                        <td key={col} className="px-2.5 py-1.5 text-gray-600 whitespace-nowrap max-w-[180px] truncate">
                                          {row[col] === null || row[col] === undefined ? 'null' : String(row[col])}
                                        </td>
                                      ))}
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  <DatasetValidationChecklist
                    reports={importReports}
                    permissionConfirmed={importPermissionConfirmed}
                    onPermissionChange={setImportPermissionConfirmed}
                    confidentialityConfirmed={importConfidentialityConfirmed}
                    onConfidentialityChange={setImportConfidentialityConfirmed}
                  />

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-gray-100">
                    <span className="text-xs text-gray-500">
                      {selectedTables.size > 1
                        ? `${selectedTables.size} tables selected for multi-table import`
                        : `Importing ${previewTargetTable}`}
                    </span>
                    <div className="flex items-center gap-3">
                      <Button variant="outline" onClick={onClose}>
                        Cancel
                      </Button>
                      <Button
                        variant="primary"
                        disabled={!canImportSelected}
                        onClick={() => handleImportTables()}
                        isLoading={importing}
                      >
                        Import to DataLens AI <ArrowRight className="w-4 h-4 ml-1.5" />
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
