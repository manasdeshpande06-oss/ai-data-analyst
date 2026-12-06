
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowDownRight,
  BarChart3,
  ChevronDown,
  Database,
  LayoutDashboard,
  Loader2,
  RefreshCw,
  Search,
  Settings2,
  Sparkles,
  Table2,
  TrendingUp,
  Upload,
  WifiOff,
  Workflow,
} from "lucide-react";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  API_URL,
  askAnalyst,
  checkHealth,
  DashboardDataset,
  DatasetOverviewResponse,
  getDashboardDatasets,
  getDashboardSummary,
  getDatasetInsights,
  getDatasetOverview,
  getOrderAnalytics,
  getRefundAnalytics,
  getRevenueTrend,
  getSystemInfo,
  getTopProducts,
  getUploadedTables,
  QueryResponse,
  uploadCsvFile,
  UploadCsvResponse,
  UploadedDataset,
} from "@/lib/api";

type Page =
  | "Overview"
  | "AI Analyst"
  | "Data Explorer"
  | "Business Insights"
  | "System Information";

type Message = {
  role: "user" | "assistant";
  content?: string;
  data?: QueryResponse;
  error?: string;
};

const navigation: {
  name: Page;
  icon: typeof LayoutDashboard;
}[] = [
  { name: "Overview", icon: LayoutDashboard },
  { name: "AI Analyst", icon: Sparkles },
  { name: "Data Explorer", icon: Table2 },
  { name: "Business Insights", icon: BarChart3 },
  { name: "System Information", icon: Settings2 },
];

const questions = [
  "What are the top 5 products by revenue?",
  "How many refunds were issued?",
  "Explain the return policy.",
  "How many refunds were issued, and how are refunds processed?",
];

function formatValue(value: unknown, currency = false) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }

  const number = Number(value);

  if (!Number.isFinite(number)) {
    return String(value);
  }

  return new Intl.NumberFormat("en-IN", {
    ...(currency
      ? {
          style: "currency",
          currency: "INR",
          maximumFractionDigits: 0,
        }
      : {}),
    maximumFractionDigits: 2,
  }).format(number);
}

function getRows(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.data)) return data.data;
  if (Array.isArray(data?.rows)) return data.rows;
  if (Array.isArray(data?.results)) return data.results;
  return [];
}

function getMetric(data: any, keys: string[]) {
  if (!data || typeof data !== "object") return null;

  for (const key of keys) {
    if (data[key] !== undefined && data[key] !== null) {
      return data[key];
    }
  }

  return null;
}

function getResult(response: QueryResponse) {
  return response.result || {};
}

function getTableData(result: any) {
  if (!result?.columns || !result?.rows) return null;

  return {
    columns: result.columns as string[],
    rows: result.rows as unknown[][],
  };
}

function normalizeChartRows(data: any) {
  const rows = getRows(data);

  return rows.map((item: any) => {
    if (Array.isArray(item)) {
      return {
        label: String(item[0] ?? ""),
        value: Number(item[1] ?? 0),
      };
    }

    return {
      label: String(
        item.month ??
          item.date ??
          item.product_name ??
          item.name ??
          item.label ??
          ""
      ),
      value: Number(
        item.revenue ??
          item.total_revenue ??
          item.quantity ??
          item.orders ??
          item.count ??
          item.value ??
          0
      ),
    };
  });
}

function Panel({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">{title}</div>
          {subtitle && (
            <div className="panel-description">{subtitle}</div>
          )}
        </div>
      </div>
      {children}
    </section>
  );
}

function EmptyChart({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="empty-chart">
      <div className="empty-chart-icon">
        <TrendingUp size={20} />
      </div>
      <strong>{title}</strong>
      <span>{description}</span>
    </div>
  );
}

function ResultTable({
  columns,
  rows,
}: {
  columns: string[];
  rows: unknown[][];
}) {
  if (!rows.length) {
    return <p className="muted">No records returned.</p>;
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column}>{column.replaceAll("_", " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((value, cellIndex) => (
                <td key={cellIndex}>
                  {value === null || value === undefined
                    ? "—"
                    : String(value)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AnswerView({ data }: { data: QueryResponse }) {
  const intent = data.intent || "UNKNOWN";
  const result = getResult(data);

  if (intent === "DOCUMENT") {
    return (
      <div className="assistant-content">
        <span className="intent-tag">DOCUMENT ANSWER</span>
        <div className="chat-content">
          {data.answer || "No answer returned."}
        </div>
      </div>
    );
  }

  if (intent === "AMBIGUOUS") {
    return (
      <div className="assistant-content">
        <span className="intent-tag">CLARIFICATION</span>
        <p>
          {data.message ||
            "Please ask about business data or company policies."}
        </p>
      </div>
    );
  }

  if (intent === "HYBRID") {
    const table = getTableData(result.data_result);

    return (
      <div className="assistant-content">
        <span className="intent-tag">HYBRID ANALYSIS</span>

        <p className="chat-content">
          {result.final_answer || "Combined analysis completed."}
        </p>

        {table && (
          <div className="page-section">
            <strong>Data results</strong>
            <div style={{ marginTop: 12 }}>
              <ResultTable
                columns={table.columns}
                rows={table.rows}
              />
            </div>
          </div>
        )}

        {result.data_result?.sql && (
          <details className="page-section">
            <summary>View generated SQL</summary>
            <pre className="code-block">
              {result.data_result.sql}
            </pre>
          </details>
        )}

        {result.document_answer && (
          <details className="page-section">
            <summary>View document answer</summary>
            <p className="chat-content">
              {result.document_answer}
            </p>
          </details>
        )}
      </div>
    );
  }

  const table = getTableData(result);
  const insights = Array.isArray(result.insights)
    ? result.insights
    : result.insights
      ? [result.insights]
      : [];

  return (
    <div className="assistant-content">
      <span className="intent-tag">DATA ANALYSIS</span>

      {result.error ? (
        <div className="error-state">{result.error}</div>
      ) : (
        <p className="chat-content">
          {result.answer || "Your query was executed successfully."}
        </p>
      )}

      {table && (
        <div className="page-section">
          <strong>Query results</strong>
          <div style={{ marginTop: 12 }}>
            <ResultTable
              columns={table.columns}
              rows={table.rows}
            />
          </div>
        </div>
      )}

      {insights.length > 0 && (
        <div className="page-section">
          <strong>Business insights</strong>
          {insights.map((insight: string, index: number) => (
            <p key={index} className="chat-content">
              • {insight}
            </p>
          ))}
        </div>
      )}

      {result.sql && (
        <details className="page-section">
          <summary>View generated SQL</summary>
          <pre className="code-block">{result.sql}</pre>
        </details>
      )}
    </div>
  );
}

export default function Home() {
  const [page, setPage] = useState<Page>("Overview");
  const [online, setOnline] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState("");

  const [summary, setSummary] = useState<any>(null);
  const [revenue, setRevenue] = useState<any>(null);
  const [products, setProducts] = useState<any>(null);
  const [orders, setOrders] = useState<any>(null);
  const [refunds, setRefunds] = useState<any>(null);
  const [systemInfo, setSystemInfo] = useState<any>(null);

  const [datasets, setDatasets] = useState<DashboardDataset[]>([]);
  const [activeDataset, setActiveDataset] = useState<string>("ecommerce");
  const [datasetOverview, setDatasetOverview] =
    useState<DatasetOverviewResponse | null>(null);
  const [datasetInsights, setDatasetInsights] = useState<string>("");
  const [insightsLoading, setInsightsLoading] = useState<boolean>(false);

  const [dashboardError, setDashboardError] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [explorerQuestion, setExplorerQuestion] = useState("");
  const [explorerResult, setExplorerResult] =
    useState<QueryResponse | null>(null);
  const [chatError, setChatError] = useState("");

  const [selectedCsvFile, setSelectedCsvFile] = useState<File | null>(null);
  const [customTableName, setCustomTableName] = useState("");
  const [uploadingCsv, setUploadingCsv] = useState(false);
  const [uploadResult, setUploadResult] = useState<UploadCsvResponse | null>(
    null
  );
  const [uploadError, setUploadError] = useState("");
  const [uploadedDatasets, setUploadedDatasets] = useState<UploadedDataset[]>(
    []
  );
  const csvInputRef = useRef<HTMLInputElement | null>(null);

  const today = new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date());

  const loadInsights = useCallback(async (datasetId: string) => {
    setInsightsLoading(true);
    setDatasetInsights("");
    try {
      const res = await getDatasetInsights(datasetId);
      setDatasetInsights(res.insights || "");
    } catch {
      setDatasetInsights("");
    } finally {
      setInsightsLoading(false);
    }
  }, []);

  const loadDashboard = useCallback(
    async (datasetOverride?: string) => {
      const targetDataset = datasetOverride ?? activeDataset;
      setRefreshing(true);
      setDashboardError("");

      const health = await checkHealth();
      setOnline(health);

      if (!health) {
        setDashboardError(
          "Connect your FastAPI service at " +
            API_URL +
            " to load dashboard metrics."
        );
        setRefreshing(false);
        return;
      }

      const datasetsResult = await getDashboardDatasets().catch(() => null);
      if (datasetsResult?.datasets) {
        setDatasets(datasetsResult.datasets);
      }

      if (targetDataset !== "ecommerce") {
        try {
          const [overviewRes, summaryRes, trendRes, topRes, orderRes, refundRes] =
            await Promise.allSettled([
              getDatasetOverview(targetDataset),
              getDashboardSummary(targetDataset),
              getRevenueTrend(targetDataset),
              getTopProducts(targetDataset),
              getOrderAnalytics(targetDataset),
              getRefundAnalytics(targetDataset),
            ]);

          if (overviewRes.status === "fulfilled") {
            setDatasetOverview(overviewRes.value);
          } else {
            setDatasetOverview(null);
            setDashboardError(
              "Unable to load overview for dataset '" + targetDataset + "'."
            );
          }

          setSummary(
            summaryRes.status === "fulfilled" ? summaryRes.value : null
          );
          setRevenue(trendRes.status === "fulfilled" ? trendRes.value : null);
          setProducts(topRes.status === "fulfilled" ? topRes.value : null);
          setOrders(orderRes.status === "fulfilled" ? orderRes.value : null);
          setRefunds(refundRes.status === "fulfilled" ? refundRes.value : null);
        } finally {
          setLastUpdated(new Date().toLocaleTimeString());
          setRefreshing(false);
        }
        loadInsights(targetDataset);
        return;
      }

      const results = await Promise.allSettled([
        getDashboardSummary("ecommerce"),
        getRevenueTrend("ecommerce"),
        getTopProducts("ecommerce"),
        getOrderAnalytics("ecommerce"),
        getRefundAnalytics("ecommerce"),
        getDatasetOverview("ecommerce"),
      ]);

      const [
        summaryResult,
        revenueResult,
        productsResult,
        ordersResult,
        refundsResult,
        overviewResult,
      ] = results;

      setSummary(
        summaryResult.status === "fulfilled" ? summaryResult.value : null
      );
      setRevenue(
        revenueResult.status === "fulfilled" ? revenueResult.value : null
      );
      setProducts(
        productsResult.status === "fulfilled" ? productsResult.value : null
      );
      setOrders(
        ordersResult.status === "fulfilled" ? ordersResult.value : null
      );
      setRefunds(
        refundsResult.status === "fulfilled" ? refundsResult.value : null
      );
      setDatasetOverview(
        overviewResult.status === "fulfilled" ? overviewResult.value : null
      );

      const anyEndpointFailed = results
        .slice(0, 5)
        .some((item) => item.status === "rejected");

      if (anyEndpointFailed) {
        setDashboardError(
          "Some dashboard endpoints are unavailable. The AI Analyst can still use the existing /query endpoint."
        );
      }

      setLastUpdated(new Date().toLocaleTimeString());
      setRefreshing(false);
      loadInsights("ecommerce");
    },
    [activeDataset, loadInsights]
  );

  useEffect(() => {
    loadDashboard(activeDataset);
  }, [activeDataset, loadDashboard]);

  function handleSelectDataset(nextDataset: string) {
    if (nextDataset === activeDataset) return;
    setActiveDataset(nextDataset);
    setExplorerResult(null);
    setChatError("");
  }

  useEffect(() => {
    if (page === "System Information" && online) {
      getSystemInfo()
        .then(setSystemInfo)
        .catch(() => setSystemInfo(null));
    }
    if (page === "Data Explorer" && online) {
      getUploadedTables()
        .then((res) => setUploadedDatasets(res.datasets || []))
        .catch(() => setUploadedDatasets([]));
    }
  }, [page, online]);

  async function handleCsvUpload(event: React.FormEvent) {
    event.preventDefault();
    if (uploadingCsv) return;

    if (!selectedCsvFile) {
      setUploadError("Please choose a CSV file first.");
      return;
    }

    setUploadingCsv(true);
    setUploadError("");
    setUploadResult(null);

    try {
      const result = await uploadCsvFile(selectedCsvFile, customTableName);
      setUploadResult(result);
      setSelectedCsvFile(null);
      setCustomTableName("");
      if (csvInputRef.current) {
        csvInputRef.current.value = "";
      }
      const updated = await getUploadedTables().catch(() => null);
      if (updated?.datasets) {
        setUploadedDatasets(updated.datasets);
      }
      const dsList = await getDashboardDatasets().catch(() => null);
      if (dsList?.datasets) {
        setDatasets(dsList.datasets);
      }
      setActiveDataset(result.table_name);
    } catch (error) {
      setUploadError(
        error instanceof Error ? error.message : "Failed to upload CSV file."
      );
    } finally {
      setUploadingCsv(false);
    }
  }

  async function submitQuestion(
    value: string,
    mode: "chat" | "explorer"
  ) {
    const clean = value.trim();

    if (!clean || loading) return;

    setLoading(true);
    setChatError("");

    if (mode === "chat") {
      setMessages((current) => [
        ...current,
        { role: "user", content: clean },
      ]);
      setQuestion("");
    }

    try {
      const response = await askAnalyst(clean, activeDataset);

      if (mode === "chat") {
        setMessages((current) => [
          ...current,
          { role: "assistant", data: response },
        ]);
      } else {
        setExplorerResult(response);
      }
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "Unable to contact the API.";

      if (mode === "chat") {
        setMessages((current) => [
          ...current,
          { role: "assistant", error: message },
        ]);
      } else {
        setChatError(message);
      }
    } finally {
      setLoading(false);
    }
  }

  function goToAnalyst(prompt?: string) {
    setPage("AI Analyst");
    if (prompt) setQuestion(prompt);
  }

  const revenueRows = normalizeChartRows(revenue);
  const productRows = normalizeChartRows(products);

  const revenueValue = getMetric(summary, [
    "total_revenue",
    "revenue",
  ]);

  const orderValue = getMetric(summary, [
    "total_orders",
    "orders",
  ]);

  const customerValue = getMetric(summary, [
    "total_customers",
    "customers",
  ]);

  const refundValue = getMetric(summary, [
    "total_refunds",
    "refunds",
  ]);

  const refundAmountValue = getMetric(summary, [
    "total_refund_amount",
  ]);

  const averageOrderValue = getMetric(summary, [
    "average_order_value",
  ]);

  const pageTitles: Record<Page, string> = {
    Overview: "Overview",
    "AI Analyst": "AI Analyst",
    "Data Explorer": "Data Explorer",
    "Business Insights": "Business Insights",
    "System Information": "System Information",
  };

  const kpiMetrics = [
    {
      label: "Total revenue",
      value: revenueValue,
      currency: true,
      foot: "All recorded orders",
      icon: BarChart3,
      green: true,
    },
    {
      label: "Total orders",
      value: orderValue,
      foot: "Orders recorded",
      icon: Table2,
    },
    {
      label: "Total customers",
      value: customerValue,
      foot: "Unique customers",
      icon: Activity,
    },
    {
      label: "Total refunds",
      value: refundValue,
      foot: "Refunds recorded",
      icon: ArrowDownRight,
    },
    {
      label: "Refund amount",
      value: refundAmountValue,
      currency: true,
      foot: "Total refund value",
      icon: ArrowDownRight,
    },
    {
      label: "Average order value",
      value: averageOrderValue,
      currency: true,
      foot: "Average revenue per order",
      icon: TrendingUp,
    },
  ];

  const activeDatasetInfo = datasets.find((d) => d.id === activeDataset);
  const activeDatasetLabel =
    activeDataset === "ecommerce"
      ? "Original E-Commerce Database"
      : activeDatasetInfo?.name || datasetOverview?.display_name || activeDataset;
  const activeSuggestedQuestions =
    datasetOverview?.suggested_questions &&
    datasetOverview.suggested_questions.length > 0
      ? datasetOverview.suggested_questions
      : questions;
  const isUploadedActive = activeDataset !== "ecommerce";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand-symbol">
            <Activity size={23} strokeWidth={2.5} />
          </div>
          <div className="brand-name">analyst</div>
          <div className="brand-description">
            BUSINESS INTELLIGENCE
          </div>
        </div>

        <div className="workspace-card" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="workspace-icon">
              <Workflow size={21} />
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="workspace-title">Active dataset</div>
              <div className="workspace-subtitle">
                {isUploadedActive
                  ? `Uploaded · ${activeDatasetInfo?.row_count ?? datasetOverview?.row_count ?? 0} rows`
                  : `${activeDatasetInfo?.table_count ?? 11} tables · public`}
              </div>
            </div>
          </div>

          <select
            aria-label="Active dataset"
            className="select-control"
            value={activeDataset}
            onChange={(event) => handleSelectDataset(event.target.value)}
            style={{
              width: "100%",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "7px 8px",
              fontSize: 12,
              fontWeight: 600,
              background: "white",
            }}
          >
            {datasets.length === 0 ? (
              <option value="ecommerce">Original E-Commerce Database</option>
            ) : (
              datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.type === "ecommerce"
                    ? ds.name
                    : `${ds.name} (${ds.row_count} rows)`}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="nav-heading">WORKSPACE</div>

        <nav className="nav-list">
          {navigation.map((item) => {
            const Icon = item.icon;

            return (
              <button
                key={item.name}
                onClick={() => setPage(item.name)}
                className={`nav-item ${
                  page === item.name ? "active" : ""
                }`}
              >
                <Icon size={20} strokeWidth={1.8} />
                <span>{item.name}</span>
                {item.name === "AI Analyst" && (
                  <span className="nav-tag">AI</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-tech">
            <strong style={{ color: "#57544d" }}>
              ANALYST PLATFORM
            </strong>
            <br />
            PostgreSQL · Llama 3.2
            <br />
            FastAPI · FAISS · RAG
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Workspace</span>
            <span>/</span>
            <strong>{pageTitles[page]}</strong>
          </div>

          <div className="topbar-actions">
            <span className="intent-tag" style={{ marginBottom: 0 }}>
              {activeDatasetLabel}
            </span>

            <span className="last-updated">
              Updated {lastUpdated || "Not updated"}
            </span>

            <button
              className="icon-button"
              onClick={() => loadDashboard(activeDataset)}
              title="Refresh dashboard"
              disabled={refreshing}
            >
              <RefreshCw
                size={18}
                className={refreshing ? "animate-spin" : ""}
              />
            </button>

            <div className="connection-pill">
              <span
                className={`connection-dot ${
                  online ? "online" : ""
                }`}
              />
              {online ? "Connected" : "Disconnected"}
            </div>
          </div>
        </header>

        <div className="content">
          {page === "Overview" && (
            <>
              <div className="eyebrow">
                {today} &nbsp; — &nbsp; EXECUTIVE OVERVIEW
              </div>

              <div className="page-heading-row">
                <div>
                  <h1 className="page-title">
                    {isUploadedActive
                      ? activeDatasetLabel
                      : "Your business at a glance"}
                    <span className="title-mark">↗</span>
                  </h1>
                  <p className="page-subtitle">
                    {isUploadedActive
                      ? `Uploaded dataset (${activeDataset}) · ${
                          datasetOverview?.row_count ?? 0
                        } rows · ${datasetOverview?.column_count ?? 0} columns`
                      : "A clear view of how your business is performing."}
                  </p>
                </div>

                <div className="heading-actions">
                  <button
                    className="button"
                    onClick={() => setPage("Data Explorer")}
                  >
                    <Database size={17} />
                    Explore data
                  </button>
                  <button
                    className="button button-primary"
                    onClick={() => setPage("AI Analyst")}
                  >
                    <Sparkles size={17} />
                    Ask Analyst
                  </button>
                </div>
              </div>

              <div className="performance-row">
                <div className="performance-title">
                  Performance overview
                  <span className="status-inline">
                    <span
                      className={`connection-dot ${
                        online ? "online" : ""
                      }`}
                    />
                    {online ? "API connected" : "API unavailable"}
                  </span>
                </div>

                <div className="performance-actions">
                  <span className="muted" style={{ fontSize: 12 }}>
                    {isUploadedActive ? activeDataset : "All recorded data"}
                  </span>
                  <button
                    className="text-action"
                    onClick={() => loadDashboard(activeDataset)}
                  >
                    <RefreshCw size={15} />
                    Refresh
                  </button>
                </div>
              </div>

              {dashboardError && (
                <div className="warning-banner">
                  <WifiOff size={20} />
                  <div className="warning-copy">
                    <strong>Dashboard data is unavailable</strong>
                    <p>{dashboardError}</p>
                  </div>
                  <button onClick={() => loadDashboard(activeDataset)}>
                    Try again
                  </button>
                </div>
              )}

              {isUploadedActive ? (
                datasetOverview?.is_empty ? (
                  <div className="page-section">
                    <Panel
                      title="Empty dataset"
                      subtitle={`Table ${activeDataset} has 0 rows.`}
                    >
                      <p className="muted">
                        Upload a CSV with data rows or switch to another dataset in the sidebar.
                      </p>
                    </Panel>
                  </div>
                ) : (
                  <>
                    <div className="kpi-grid">
                      {(datasetOverview?.kpis || []).map((metric) => (
                        <div className="kpi-card" key={metric.label}>
                          <div className="kpi-top">
                            <span className="kpi-label">
                              {metric.label}
                            </span>
                            <span
                              className={`kpi-icon ${
                                metric.highlight ? "green" : ""
                              }`}
                            >
                              <BarChart3 size={19} />
                            </span>
                          </div>

                          <div className="kpi-value">
                            {formatValue(metric.value)}
                          </div>

                          <div className="kpi-foot">
                            <span>{metric.footnote || activeDataset}</span>
                            <span>—</span>
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="analytics-grid">
                      <Panel
                        title={
                          datasetOverview?.trend?.title || "Trend overview"
                        }
                        subtitle={datasetOverview?.trend?.subtitle}
                      >
                        {datasetOverview?.trend?.rows?.length ? (
                          <div className="chart-wrap">
                            <ResponsiveContainer width="100%" height="100%">
                              <AreaChart data={datasetOverview.trend.rows}>
                                <defs>
                                  <linearGradient
                                    id="uploadedTrendFill"
                                    x1="0"
                                    y1="0"
                                    x2="0"
                                    y2="1"
                                  >
                                    <stop
                                      offset="0%"
                                      stopColor="#166534"
                                      stopOpacity={0.16}
                                    />
                                    <stop
                                      offset="95%"
                                      stopColor="#166534"
                                      stopOpacity={0}
                                    />
                                  </linearGradient>
                                </defs>
                                <CartesianGrid
                                  stroke="#eeece6"
                                  vertical={false}
                                />
                                <XAxis
                                  dataKey="label"
                                  tick={{ fill: "#89867e", fontSize: 11 }}
                                  axisLine={false}
                                  tickLine={false}
                                />
                                <YAxis
                                  tick={{ fill: "#89867e", fontSize: 11 }}
                                  axisLine={false}
                                  tickLine={false}
                                  tickFormatter={(v) => formatValue(v)}
                                />
                                <Tooltip
                                  formatter={(v) => formatValue(v)}
                                  contentStyle={{
                                    border: "1px solid #e5e3dc",
                                    borderRadius: 7,
                                    fontSize: 12,
                                  }}
                                />
                                <Area
                                  type="monotone"
                                  dataKey="value"
                                  stroke="#166534"
                                  strokeWidth={2.2}
                                  fill="url(#uploadedTrendFill)"
                                />
                              </AreaChart>
                            </ResponsiveContainer>
                          </div>
                        ) : (
                          <EmptyChart
                            title="No time-series or secondary chart"
                            description="This dataset has no date or secondary grouping column."
                          />
                        )}
                      </Panel>

                      <Panel
                        title={
                          datasetOverview?.primary_chart?.title ||
                          "Category breakdown"
                        }
                        subtitle={datasetOverview?.primary_chart?.subtitle}
                      >
                        {datasetOverview?.primary_chart?.rows?.length ? (
                          <div className="chart-wrap">
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart
                                data={datasetOverview.primary_chart.rows}
                                layout="vertical"
                                margin={{
                                  left: 5,
                                  right: 12,
                                  top: 5,
                                  bottom: 5,
                                }}
                              >
                                <CartesianGrid
                                  stroke="#eeece6"
                                  horizontal={false}
                                />
                                <XAxis
                                  type="number"
                                  tick={{ fill: "#89867e", fontSize: 10 }}
                                  axisLine={false}
                                  tickLine={false}
                                  tickFormatter={(v) => formatValue(v)}
                                />
                                <YAxis
                                  type="category"
                                  dataKey="label"
                                  width={115}
                                  tick={{ fill: "#68655e", fontSize: 10 }}
                                  axisLine={false}
                                  tickLine={false}
                                />
                                <Tooltip
                                  formatter={(v) => formatValue(v)}
                                  contentStyle={{
                                    border: "1px solid #e5e3dc",
                                    borderRadius: 7,
                                    fontSize: 12,
                                  }}
                                />
                                <Bar
                                  dataKey="value"
                                  fill="#166534"
                                  radius={[0, 3, 3, 0]}
                                  barSize={19}
                                />
                              </BarChart>
                            </ResponsiveContainer>
                          </div>
                        ) : (
                          <EmptyChart
                            title="No chartable breakdown"
                            description="Upload a dataset with numeric or categorical columns to chart."
                          />
                        )}
                      </Panel>
                    </div>

                    <div className="page-section">
                      <Panel
                        title="AI-generated dataset insights"
                        subtitle={`Automated insights for ${activeDatasetLabel}`}
                      >
                        {insightsLoading ? (
                          <p className="loading">Generating insights...</p>
                        ) : datasetInsights ? (
                          <p className="chat-content" style={{ marginTop: 12 }}>
                            {datasetInsights}
                          </p>
                        ) : (
                          <p className="muted" style={{ marginTop: 12 }}>
                            No automated insights available for this dataset.
                          </p>
                        )}
                      </Panel>
                    </div>

                    <div className="lower-grid">
                      <Panel
                        title={
                          datasetOverview?.primary_breakdown?.title ||
                          "Primary breakdown"
                        }
                        subtitle={datasetOverview?.primary_breakdown?.subtitle}
                      >
                        {datasetOverview?.primary_breakdown?.rows?.length ? (
                          <ResultTable
                            columns={datasetOverview.primary_breakdown.columns}
                            rows={datasetOverview.primary_breakdown.rows}
                          />
                        ) : (
                          <EmptyChart
                            title="No category breakdown"
                            description="No low-cardinality grouping column found."
                          />
                        )}
                      </Panel>

                      <Panel
                        title={
                          datasetOverview?.secondary_breakdown?.title ||
                          "Secondary breakdown"
                        }
                        subtitle={
                          datasetOverview?.secondary_breakdown?.subtitle
                        }
                      >
                        {datasetOverview?.secondary_breakdown?.rows?.length ? (
                          <ResultTable
                            columns={
                              datasetOverview.secondary_breakdown.columns
                            }
                            rows={datasetOverview.secondary_breakdown.rows}
                          />
                        ) : (
                          <EmptyChart
                            title="No secondary breakdown"
                            description="No second categorical column found."
                          />
                        )}
                      </Panel>
                    </div>

                    <div className="page-section">
                      <Panel
                        title={
                          datasetOverview?.sample_records?.title ||
                          "Dataset records"
                        }
                        subtitle={`Showing up to 10 rows from ${activeDataset}`}
                      >
                        {datasetOverview?.sample_records?.rows?.length ? (
                          <ResultTable
                            columns={datasetOverview.sample_records.columns}
                            rows={datasetOverview.sample_records.rows}
                          />
                        ) : (
                          <p className="muted">No records available.</p>
                        )}
                      </Panel>
                    </div>
                  </>
                )
              ) : (
                <>

              <div className="kpi-grid">
                {kpiMetrics.map((metric) => {
                  const Icon = metric.icon;

                  return (
                    <div className="kpi-card" key={metric.label}>
                      <div className="kpi-top">
                        <span className="kpi-label">
                          {metric.label}
                        </span>
                        <span
                          className={`kpi-icon ${
                            metric.green ? "green" : ""
                          }`}
                        >
                          <Icon size={19} />
                        </span>
                      </div>

                      <div className="kpi-value">
                        {metric.currency
                          ? formatValue(metric.value, true)
                          : formatValue(metric.value)}
                      </div>

                      <div className="kpi-foot">
                        <span>{metric.foot}</span>
                        <span>—</span>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="analytics-grid">
                <Panel
                  title="Revenue over time"
                  subtitle="Monthly revenue performance"
                >
                  {revenueRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <AreaChart data={revenueRows}>
                          <defs>
                            <linearGradient
                              id="revenueFill"
                              x1="0"
                              y1="0"
                              x2="0"
                              y2="1"
                            >
                              <stop
                                offset="0%"
                                stopColor="#166534"
                                stopOpacity={0.16}
                              />
                              <stop
                                offset="95%"
                                stopColor="#166534"
                                stopOpacity={0}
                              />
                            </linearGradient>
                          </defs>

                          <CartesianGrid
                            stroke="#eeece6"
                            vertical={false}
                          />
                          <XAxis
                            dataKey="label"
                            tick={{
                              fill: "#89867e",
                              fontSize: 11,
                            }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <YAxis
                            tick={{
                              fill: "#89867e",
                              fontSize: 11,
                            }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                            contentStyle={{
                              border: "1px solid #e5e3dc",
                              borderRadius: 7,
                              fontSize: 12,
                            }}
                          />
                          <Area
                            type="monotone"
                            dataKey="value"
                            stroke="#166534"
                            strokeWidth={2.2}
                            fill="url(#revenueFill)"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No revenue data yet"
                      description="Connect the dashboard API to see your monthly trend."
                    />
                  )}
                </Panel>

                <Panel
                  title="Revenue by product"
                  subtitle="Top products by total revenue"
                >
                  {productRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <BarChart
                          data={productRows}
                          layout="vertical"
                          margin={{
                            left: 5,
                            right: 12,
                            top: 5,
                            bottom: 5,
                          }}
                        >
                          <CartesianGrid
                            stroke="#eeece6"
                            horizontal={false}
                          />
                          <XAxis
                            type="number"
                            tick={{
                              fill: "#89867e",
                              fontSize: 10,
                            }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <YAxis
                            type="category"
                            dataKey="label"
                            width={115}
                            tick={{
                              fill: "#68655e",
                              fontSize: 10,
                            }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                            contentStyle={{
                              border: "1px solid #e5e3dc",
                              borderRadius: 7,
                              fontSize: 12,
                            }}
                          />
                          <Bar
                            dataKey="value"
                            fill="#166534"
                            radius={[0, 3, 3, 0]}
                            barSize={19}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No product data yet"
                      description="Top products will appear when the API provides them."
                    />
                  )}
                </Panel>
              </div>

              <div className="lower-grid">
                <Panel
                  title="Order performance"
                  subtitle="Order activity from available business data"
                >
                  {getRows(orders).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(orders)[0])}
                      rows={getRows(orders).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No order analytics yet"
                      description="Order analytics will appear when the endpoint is connected."
                    />
                  )}
                </Panel>

                <Panel
                  title="Refund overview"
                  subtitle="Refund and return statistics"
                >
                  {getRows(refunds).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(refunds)[0])}
                      rows={getRows(refunds).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No refund breakdown yet"
                      description="Refund details will appear when the endpoint is connected."
                    />
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title="AI-generated business insights"
                  subtitle="Automated insights for the original e-commerce database"
                >
                  {insightsLoading ? (
                    <p className="loading">Generating insights...</p>
                  ) : datasetInsights ? (
                    <p className="chat-content" style={{ marginTop: 12 }}>
                      {datasetInsights}
                    </p>
                  ) : (
                    <p className="muted" style={{ marginTop: 12 }}>
                      Connect the backend to view AI insights.
                    </p>
                  )}
                </Panel>
              </div>
              </>
              )}

              <p className="footer-note">
                Analyst · Business Intelligence Platform
              </p>
            </>
          )}

          {page === "AI Analyst" && (
            <>
              <div className="eyebrow">
                INTELLIGENCE / AI ANALYST
              </div>

              <div className="page-heading-row">
                <div>
                  <h1 className="page-title">AI Analyst</h1>
                  <p className="page-subtitle">
                    {isUploadedActive
                      ? `Querying uploaded dataset: ${activeDatasetLabel} (${activeDataset}) · Policy documents also available`
                      : "Ask questions about business data and company documents."}
                  </p>
                </div>

                <button
                  className="button"
                  onClick={() => setMessages([])}
                >
                  New conversation
                </button>
              </div>

              <div className="page-section">
                <div className="panel">
                  <div className="panel-title">
                    Suggested questions ({activeDatasetLabel})
                  </div>
                  <div className="panel-description">
                    {isUploadedActive
                      ? "Generated dynamically from the active dataset schema."
                      : "Start with a business question or ask about a policy."}
                  </div>

                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 9,
                      marginTop: 15,
                    }}
                  >
                    {activeSuggestedQuestions.map((item) => (
                      <button
                        key={item}
                        className="button"
                        style={{
                          fontSize: 12,
                          minHeight: 37,
                        }}
                        onClick={() =>
                          submitQuestion(item, "chat")
                        }
                        disabled={loading}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="chat-list">
                {messages.map((message, index) => (
                  <div className="chat-message" key={index}>
                    <div className="chat-role">
                      {message.role === "user"
                        ? "YOU"
                        : "ANALYST"}
                    </div>

                    {message.role === "user" ? (
                      <div className="user-bubble">
                        {message.content}
                      </div>
                    ) : message.error ? (
                      <div className="error-state">
                        {message.error}
                      </div>
                    ) : message.data ? (
                      <AnswerView data={message.data} />
                    ) : null}
                  </div>
                ))}
              </div>

              {loading && (
                <div className="loading">
                  <Loader2
                    size={16}
                    className="animate-spin"
                  />
                  &nbsp; Analysing your question...
                </div>
              )}

              <form
                className="page-section"
                onSubmit={(event) => {
                  event.preventDefault();
                  submitQuestion(question, "chat");
                }}
              >
                <textarea
                  className="query-box query-textarea"
                  value={question}
                  onChange={(event) =>
                    setQuestion(event.target.value)
                  }
                  placeholder="Ask about revenue, customers, orders, products or company policies..."
                />

                <div
                  style={{
                    display: "flex",
                    justifyContent: "flex-end",
                    marginTop: 10,
                  }}
                >
                  <button
                    className="button button-primary"
                    type="submit"
                    disabled={loading || !question.trim()}
                  >
                    <Sparkles size={16} />
                    Ask Analyst
                  </button>
                </div>
              </form>
            </>
          )}

          {page === "Data Explorer" && (
            <>
              <div className="eyebrow">DATA / EXPLORER</div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                Explore your data
              </h1>

              <p className="page-subtitle">
                Query business information and inspect structured results.
              </p>

              <div className="page-section">
                <Panel
                  title="Upload CSV dataset"
                  subtitle="Import a CSV file into PostgreSQL and ask natural-language questions about it."
                >
                  <form
                    onSubmit={handleCsvUpload}
                    style={{
                      marginTop: 18,
                      display: "flex",
                      flexDirection: "column",
                      gap: 12,
                    }}
                  >
                    <input
                      ref={csvInputRef}
                      type="file"
                      accept=".csv,text/csv"
                      className="sr-only-input"
                      onChange={(event) => {
                        const file = event.target.files?.[0] || null;
                        setSelectedCsvFile(file);
                        setUploadError("");
                      }}
                    />

                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        flexWrap: "wrap",
                        gap: 12,
                      }}
                    >
                      <button
                        type="button"
                        className="button"
                        disabled={uploadingCsv}
                        onClick={() => {
                          setUploadError("");
                          csvInputRef.current?.click();
                        }}
                      >
                        <Table2 size={16} />
                        Choose CSV
                      </button>

                      <span className="muted" style={{ fontSize: 13 }}>
                        {selectedCsvFile
                          ? `Selected: ${selectedCsvFile.name}`
                          : "No file selected"}
                      </span>
                    </div>

                    <input
                      className="query-box"
                      value={customTableName}
                      onChange={(event) =>
                        setCustomTableName(event.target.value)
                      }
                      placeholder="Optional table name (defaults to CSV file name)"
                    />

                    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                      <button
                        className="button button-primary"
                        type="submit"
                        disabled={uploadingCsv}
                      >
                        {uploadingCsv ? (
                          <Loader2 size={16} className="animate-spin" />
                        ) : (
                          <Upload size={16} />
                        )}
                        {uploadingCsv ? "Uploading..." : "Upload CSV"}
                      </button>
                    </div>
                  </form>

                  {uploadError && (
                    <div
                      className="error-state"
                      style={{ marginTop: 14 }}
                    >
                      {uploadError}
                    </div>
                  )}

                  {uploadResult && (
                    <div
                      style={{
                        marginTop: 16,
                        padding: 14,
                        borderRadius: 8,
                        border: "1px solid #cce3d2",
                        background: "#f2f8f4",
                      }}
                    >
                      <div style={{ fontWeight: 600, color: "#166534" }}>
                        CSV imported successfully
                      </div>
                      <div style={{ marginTop: 8, fontSize: 13 }}>
                        <strong>Table name:</strong>{" "}
                        <code>{uploadResult.table_name}</code> &nbsp;·&nbsp;{" "}
                        <strong>Rows imported:</strong>{" "}
                        {uploadResult.rows_imported}
                      </div>
                      <div style={{ marginTop: 8, fontSize: 13 }}>
                        <strong>Available columns:</strong>
                        <div
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            gap: 6,
                            marginTop: 6,
                          }}
                        >
                          {uploadResult.columns.map((col) => (
                            <span
                              key={col.name}
                              className="intent-tag"
                              style={{ marginBottom: 0 }}
                            >
                              {col.name} ({col.type})
                            </span>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}

                  {uploadedDatasets.length > 0 && (
                    <div style={{ marginTop: 18 }}>
                      <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>
                        Available datasets (click to switch active dashboard &amp; query context):
                      </div>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                        <button
                          type="button"
                          className={`button ${
                            activeDataset === "ecommerce" ? "button-primary" : ""
                          }`}
                          style={{ minHeight: 34, fontSize: 12 }}
                          onClick={() => handleSelectDataset("ecommerce")}
                        >
                          Original E-Commerce Database
                        </button>
                        {uploadedDatasets.map((ds) => (
                          <button
                            key={ds.table_name}
                            type="button"
                            className={`button ${
                              activeDataset === ds.table_name
                                ? "button-primary"
                                : ""
                            }`}
                            style={{ minHeight: 34, fontSize: 12 }}
                            onClick={() => handleSelectDataset(ds.table_name)}
                          >
                            {ds.table_name} ({ds.row_count} rows)
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title={`New data query · ${activeDatasetLabel}`}
                  subtitle="Describe the information you want to retrieve from the active dataset."
                >
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      submitQuestion(
                        explorerQuestion,
                        "explorer"
                      );
                    }}
                    style={{ marginTop: 18 }}
                  >
                    <input
                      className="query-box"
                      value={explorerQuestion}
                      onChange={(event) =>
                        setExplorerQuestion(event.target.value)
                      }
                      placeholder={
                        activeSuggestedQuestions[0]
                          ? `Example: ${activeSuggestedQuestions[0]}`
                          : "Example: What are the top 10 products by revenue?"
                      }
                    />

                    <button
                      className="button button-primary"
                      style={{ marginTop: 12 }}
                      type="submit"
                      disabled={
                        loading || !explorerQuestion.trim()
                      }
                    >
                      <Search size={16} />
                      Run analysis
                    </button>
                  </form>
                </Panel>
              </div>

              {loading && (
                <p className="loading">
                  Executing query...
                </p>
              )}

              {chatError && (
                <div className="error-state">{chatError}</div>
              )}

              {explorerResult && (
                <div className="page-section">
                  <Panel
                    title="Query response"
                    subtitle={`Detected intent: ${
                      explorerResult.intent || "Unknown"
                    }`}
                  >
                    <AnswerView data={explorerResult} />
                  </Panel>
                </div>
              )}
            </>
          )}

          {page === "Business Insights" && (
            <>
              <div className="eyebrow">
                INTELLIGENCE / BUSINESS INSIGHTS
              </div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                Business insights
              </h1>

              <p className="page-subtitle">
                {isUploadedActive
                  ? `Statistical profile, charts, and AI insights for ${activeDatasetLabel} (${activeDataset}).`
                  : "Explore revenue, product performance, order activity and customer refunds."}
              </p>

              {isUploadedActive ? (
                <>
                  <div className="kpi-grid">
                    {(datasetOverview?.kpis || []).slice(0, 4).map((metric) => (
                      <div className="kpi-card" key={metric.label}>
                        <div className="kpi-top">
                          <span className="kpi-label">{metric.label}</span>
                        </div>
                        <div className="kpi-value">
                          {formatValue(metric.value)}
                        </div>
                        <div className="kpi-foot">
                          <span>{metric.footnote || activeDataset}</span>
                          <span>—</span>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="page-section">
                    <Panel
                      title="AI-generated dataset insights"
                      subtitle={`Insights derived from ${activeDatasetLabel}`}
                    >
                      {insightsLoading ? (
                        <p className="loading">Generating insights...</p>
                      ) : datasetInsights ? (
                        <p className="chat-content" style={{ marginTop: 12 }}>
                          {datasetInsights}
                        </p>
                      ) : (
                        <p className="muted" style={{ marginTop: 12 }}>
                          No automated insights available for this dataset.
                        </p>
                      )}
                    </Panel>
                  </div>

                  <div className="analytics-grid">
                    <Panel
                      title={datasetOverview?.trend?.title || "Trend overview"}
                      subtitle={datasetOverview?.trend?.subtitle}
                    >
                      {datasetOverview?.trend?.rows?.length ? (
                        <div className="chart-wrap">
                          <ResponsiveContainer width="100%" height="100%">
                            <AreaChart data={datasetOverview.trend.rows}>
                              <CartesianGrid stroke="#eeece6" vertical={false} />
                              <XAxis
                                dataKey="label"
                                tick={{ fontSize: 11 }}
                                axisLine={false}
                                tickLine={false}
                              />
                              <YAxis
                                tick={{ fontSize: 11 }}
                                axisLine={false}
                                tickLine={false}
                                tickFormatter={(v) => formatValue(v)}
                              />
                              <Tooltip formatter={(v) => formatValue(v)} />
                              <Area
                                type="monotone"
                                dataKey="value"
                                stroke="#166534"
                                strokeWidth={2}
                                fill="#eaf2ec"
                              />
                            </AreaChart>
                          </ResponsiveContainer>
                        </div>
                      ) : (
                        <EmptyChart
                          title="No trend data available"
                          description="No date or secondary breakdown column found."
                        />
                      )}
                    </Panel>

                    <Panel
                      title={
                        datasetOverview?.primary_chart?.title ||
                        "Category breakdown"
                      }
                      subtitle={datasetOverview?.primary_chart?.subtitle}
                    >
                      {datasetOverview?.primary_chart?.rows?.length ? (
                        <div className="chart-wrap">
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart
                              data={datasetOverview.primary_chart.rows}
                              layout="vertical"
                              margin={{ left: 5, right: 12, top: 5, bottom: 5 }}
                            >
                              <CartesianGrid
                                stroke="#eeece6"
                                horizontal={false}
                              />
                              <XAxis
                                type="number"
                                tick={{ fontSize: 10 }}
                                axisLine={false}
                                tickLine={false}
                                tickFormatter={(v) => formatValue(v)}
                              />
                              <YAxis
                                type="category"
                                dataKey="label"
                                width={115}
                                tick={{ fontSize: 10 }}
                                axisLine={false}
                                tickLine={false}
                              />
                              <Tooltip formatter={(v) => formatValue(v)} />
                              <Bar
                                dataKey="value"
                                fill="#166534"
                                radius={[0, 3, 3, 0]}
                                barSize={19}
                              />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      ) : (
                        <EmptyChart
                          title="No category chart available"
                          description="No chartable columns found."
                        />
                      )}
                    </Panel>
                  </div>

                  <div className="page-section">
                    <Panel
                      title="Column summary statistics"
                      subtitle={`Dynamic schema & statistics for ${activeDataset}`}
                    >
                      {datasetOverview?.column_stats?.length ? (
                        <ResultTable
                          columns={[
                            "column",
                            "type",
                            "non_null_count",
                            "distinct_count",
                            "min",
                            "avg",
                            "max",
                          ]}
                          rows={datasetOverview.column_stats.map((st) => [
                            st.column,
                            st.type,
                            st.non_null_count,
                            st.distinct_count,
                            st.min,
                            st.avg,
                            st.max,
                          ])}
                        />
                      ) : (
                        <p className="muted">No column statistics available.</p>
                      )}
                    </Panel>
                  </div>

                  <div className="page-section">
                    <Panel
                      title="Investigate this dataset"
                      subtitle="Open AI Analyst with a dataset-specific question."
                    >
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          gap: 10,
                          marginTop: 17,
                        }}
                      >
                        {activeSuggestedQuestions.map((item) => (
                          <button
                            key={item}
                            className="button"
                            onClick={() => goToAnalyst(item)}
                          >
                            {item}
                          </button>
                        ))}
                      </div>
                    </Panel>
                  </div>
                </>
              ) : (
                <>

              <div className="kpi-grid">
                {[
                  {
                    label: "Revenue",
                    value: revenueValue,
                    currency: true,
                  },
                  {
                    label: "Average order value",
                    value: averageOrderValue,
                    currency: true,
                  },
                  {
                    label: "Refund amount",
                    value: refundAmountValue,
                    currency: true,
                  },
                  {
                    label: "Total refunds",
                    value: refundValue,
                  },
                ].map((metric) => (
                  <div className="kpi-card" key={metric.label}>
                    <div className="kpi-top">
                      <span className="kpi-label">
                        {metric.label}
                      </span>
                    </div>
                    <div className="kpi-value">
                      {metric.currency
                        ? formatValue(metric.value, true)
                        : formatValue(metric.value)}
                    </div>
                  </div>
                ))}
              </div>

              <div className="analytics-grid">
                <Panel
                  title="Monthly revenue trend"
                  subtitle="Revenue generated across recorded months"
                >
                  {revenueRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <AreaChart data={revenueRows}>
                          <CartesianGrid
                            stroke="#eeece6"
                            vertical={false}
                          />
                          <XAxis
                            dataKey="label"
                            tick={{ fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <YAxis
                            tick={{ fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                          />
                          <Area
                            type="monotone"
                            dataKey="value"
                            stroke="#166534"
                            strokeWidth={2}
                            fill="#eaf2ec"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No revenue data available"
                      description="Revenue analytics will appear when the endpoint is connected."
                    />
                  )}
                </Panel>

                <Panel
                  title="Top-performing products"
                  subtitle="Products ranked by revenue"
                >
                  {productRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <BarChart
                          data={productRows}
                          layout="vertical"
                          margin={{
                            left: 5,
                            right: 12,
                            top: 5,
                            bottom: 5,
                          }}
                        >
                          <CartesianGrid
                            stroke="#eeece6"
                            horizontal={false}
                          />
                          <XAxis
                            type="number"
                            tick={{ fontSize: 10 }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <YAxis
                            type="category"
                            dataKey="label"
                            width={115}
                            tick={{ fontSize: 10 }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                          />
                          <Bar
                            dataKey="value"
                            fill="#166534"
                            radius={[0, 3, 3, 0]}
                            barSize={19}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No product data available"
                      description="Product analytics will appear here."
                    />
                  )}
                </Panel>
              </div>

              <div className="lower-grid">
                <Panel
                  title="Order status analysis"
                  subtitle="Distribution of recorded orders by status"
                >
                  {getRows(orders).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(orders)[0])}
                      rows={getRows(orders).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No order analytics available"
                      description="Order status data will appear here."
                    />
                  )}
                </Panel>

                <Panel
                  title="Refund reason analysis"
                  subtitle="Refund count and amount grouped by reason"
                >
                  {getRows(refunds).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(refunds)[0])}
                      rows={getRows(refunds).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No refund analytics available"
                      description="Refund breakdown data will appear here."
                    />
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title="Investigate a business question"
                  subtitle="Use the AI Analyst to explore a pattern in more detail."
                >
                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 10,
                      marginTop: 17,
                    }}
                  >
                    {[
                      "Which products generate the highest revenue?",
                      "What are the main reasons for customer refunds?",
                      "Which order statuses are most common?",
                      "What is the average order value?",
                    ].map((item) => (
                      <button
                        key={item}
                        className="button"
                        onClick={() => goToAnalyst(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </Panel>
              </div>
              </>
              )}
            </>
          )}

          {page === "System Information" && (
            <>
              <div className="eyebrow">
                PLATFORM / SYSTEM INFORMATION
              </div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                System information
              </h1>

              <p className="page-subtitle">
                Application health and technology stack.
              </p>

              <div className="page-section system-grid">
                <div className="system-item">
                  <div className="system-label">
                    FastAPI backend
                  </div>
                  <div className="system-value">
                    {online ? "Connected" : "Disconnected"}
                  </div>
                </div>

                <div className="system-item">
                  <div className="system-label">Backend URL</div>
                  <div
                    className="system-value"
                    style={{ fontSize: 12 }}
                  >
                    {API_URL}
                  </div>
                </div>

                <div className="system-item">
                  <div className="system-label">Active dataset</div>
                  <div className="system-value">{activeDatasetLabel}</div>
                </div>

                <div className="system-item">
                  <div className="system-label">Available datasets</div>
                  <div className="system-value">{datasets.length || 1}</div>
                </div>
              </div>

              <div className="page-section">
                <Panel
                  title="Technology stack"
                  subtitle="Components used by the Analyst platform"
                >
                  {[
                    ["Frontend", "Next.js / TypeScript"],
                    ["Backend", "Python / FastAPI"],
                    ["Database", "PostgreSQL"],
                    ["Language model", "Llama 3.2 via Ollama"],
                    ["Retrieval", "FAISS"],
                    ["Embeddings", "all-MiniLM-L6-v2"],
                    ["Visualization", "Recharts"],
                    ["AI architecture", "Text-to-SQL / RAG / Hybrid"],
                  ].map(([name, value]) => (
                    <div
                      key={name}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        padding: "14px 0",
                        borderBottom: "1px solid #f0eee9",
                        gap: 15,
                      }}
                    >
                      <span className="muted">{name}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}
                </Panel>
              </div>

              {systemInfo && (
                <div className="page-section">
                  <Panel
                    title="Backend information"
                    subtitle="Details returned by the system information endpoint"
                  >
                    <pre className="code-block">
                      {JSON.stringify(systemInfo, null, 2)}
                    </pre>
                  </Panel>
                </div>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
