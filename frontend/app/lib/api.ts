export type Diet = "veg" | "nonveg" | "jain" | "eggetarian";

export type Address = {
  id: string;
  label: string;
  recipient_name: string;
  line1: string;
  line2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
};

export type Account = {
  id: string;
  email: string;
  profile: {
    full_name: string | null;
    phone_number: string | null;
    diet: Diet;
    allergens: string[];
    default_food_budget: string;
    city: string | null;
    addresses: Address[];
  };
};

export type Restaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: string | number;
  description: string;
  delivery_min_minutes: number;
  delivery_max_minutes: number;
  delivery_fee: string | number;
  is_open: boolean;
  can_accept_orders: boolean;
};

export type Dish = {
  id: string;
  restaurant_id: string;
  name: string;
  price: string | number;
  cuisine: string;
  dietary_classification: "vegetarian" | "eggetarian" | "non_vegetarian";
  spice_level: "mild" | "medium" | "hot";
  description: string;
  allergens: string[];
  is_available: boolean;
  orderable: boolean;
  estimated_delivery?: { total_eta_minutes: number } | null;
};

export type Cart = {
  id: string;
  version: number;
  restaurant_id: string | null;
  items: Array<{
    id: string;
    quantity: number;
    unit_price: string | number;
    subtotal: string | number;
    orderable: boolean;
    dish: Dish;
  }>;
  subtotal: string | number;
  delivery_fee: string | number;
  total: string | number;
};

export type Preview = {
  confirmation_id: string;
  expires_at: string;
  delivery_address: Address;
  items: Array<{
    cart_item_id: string;
    dish_name: string;
    quantity: number;
    unit_price: string | number;
    subtotal: string | number;
    estimated_delivery: { total_eta_minutes: number };
  }>;
  subtotal: string | number;
  delivery_fee: string | number;
  total: string | number;
  requires_budget_approval: boolean;
  budget_approval_threshold: string | number;
};

export type Order = {
  id: string;
  status: string;
  subtotal: string | number;
  delivery_fee: string | number;
  total: string | number;
  created_at: string;
  items: Array<{ dish_name: string; quantity: number; unit_price: string | number; line_total: string | number }>;
};

export type GenieReply = {
  conversation_id: string;
  message: string;
  awaiting_approval: boolean;
  confirmation_id: string | null;
  order_id: string | null;
  preview: Preview | null;
  trace: Array<{ tool: string; arguments: Record<string, unknown>; result: string }>;
};

export const API_BASE = "";

export async function api<T>(path: string, token?: string | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      const detail = body.detail ?? body.error?.message;
      if (typeof detail === "string") message = detail;
      else if (Array.isArray(detail)) message = detail.map((item) => item.msg).join(" · ");
    } catch {
      // The status message remains useful when the backend returns no JSON body.
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function money(value: string | number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(value));
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("twiggy_token");
}

export function saveToken(token: string) {
  window.localStorage.setItem("twiggy_token", token);
}
