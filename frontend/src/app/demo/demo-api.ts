import { API_BASE_URL } from "@/services/api.client";

export type Product = {
  id: string;
  sku: string;
  title: string;
  description: string | null;
  price: string;
  currency: string;
  stock_quantity: number;
};

type Receipt = {
  currency: string;
  total: string;
  items: { title: string; quantity: number; unit_price: string; total: string }[];
};

export type DemoMessage = {
  id: string;
  role: "assistant" | "customer" | "system" | "staff";
  text: string;
  activity: string[];
  receipt: Receipt | null;
};

export type DemoSession = {
  conversation_id: string | null;
  messages: DemoMessage[];
  handed_off: boolean;
};

export type DemoStore = {
  products: Product[];
  mode: "guided" | "live";
  session: DemoSession;
};

export type Action =
  | { kind: "chat"; text: string }
  | { kind: "checkout"; items: { product_id: string; quantity: number }[] }
  | { kind: "handoff" };

export const EMPTY_SESSION: DemoSession = {
  conversation_id: null,
  messages: [],
  handed_off: false,
};

const SESSION_KEY = "chatrio-demo-session";

export function getSessionToken(reset = false) {
  const existing = sessionStorage.getItem(SESSION_KEY);
  if (!reset && existing && /^[a-f0-9]{64}$/.test(existing)) return existing;

  const token = Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
  sessionStorage.setItem(SESSION_KEY, token);
  return token;
}

export class DemoRequestError extends Error {
  constructor(message: string, readonly retryable: boolean) {
    super(message);
  }
}

async function request<T>(path: string, token: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/demo/${path}`, {
      cache: "no-store",
      headers: { "X-Demo-Session": token, ...(body ? { "Content-Type": "application/json" } : {}) },
      ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new DemoRequestError("Couldn’t reach the sample store. Please try again.", true);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new DemoRequestError(
      problem?.error?.message ?? "The sample store couldn’t complete this request.",
      response.status >= 500,
    );
  }
  return response.json();
}

export function loadStore(token: string): Promise<DemoStore> {
  return request<DemoStore>("store", token);
}

export function sendTurn(token: string, requestId: string, action: Action): Promise<DemoSession> {
  return request<DemoSession>("turns", token, { request_id: requestId, action });
}
