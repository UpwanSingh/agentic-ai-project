import type { AgentName, Fact, RunStatus } from "./api";

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

export function formatValue(value: number | null | undefined, unit: Fact["unit"], currency?: string | null): string {
  if (value === null || value === undefined) return "not reported";
  const sym = SYMBOL[currency ?? ""] ?? "";
  switch (unit) {
    case "pct":
      return `${(value * 100).toFixed(1)}%`;
    case "x":
      return `${value.toFixed(2)}x`;
    case "price":
      return `${sym}${value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    case "currency": {
      const sign = value < 0 ? "\u2212" : "";
      const abs = Math.abs(value);
      if (currency === "INR") return `${sign}${sym}${Math.round(abs / 1e7).toLocaleString("en-IN")} cr`;
      for (const [div, suffix] of [[1e12, "T"], [1e9, "B"], [1e6, "M"]] as const) {
        if (abs >= div) return `${sign}${sym}${(abs / div).toFixed(2)}${suffix}`;
      }
      return `${sign}${sym}${Math.round(abs).toLocaleString()}`;
    }
    default:
      return String(value);
  }
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

export function formatDate(iso: string | null | undefined, withYear = false): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", ...(withYear ? { year: "numeric" } : {}) });
}

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${d.toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })}`;
}

export const AGENT_LABEL: Record<AgentName, string> = {
  orchestrator: "Orchestrator",
  financial: "Financial analyst",
  news: "News and sentiment",
  trend: "Technical trend",
  risk: "Risk reviewer",
  human: "You",
  thesis: "Thesis and report",
};

export const STATUS_LABEL: Record<RunStatus, string> = {
  queued: "Starting",
  running: "Agents working",
  awaiting_review: "Waiting for your review",
  completed: "Report ready to approve",
  approved: "Report approved",
  rejected: "Findings rejected",
  failed: "Run failed",
};
