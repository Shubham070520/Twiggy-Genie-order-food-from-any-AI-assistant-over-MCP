// Calls to the Twiggy API. The session cookie is sent automatically, from the same origin.

export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg';
export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'] as const;
export type City = (typeof CITIES)[number];

export interface Profile {
  address: string | null;
  city: City;
  lat: number;
  lng: number;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
}

export interface Account {
  email: string | null;
  is_eval: boolean;
  profile: Profile | null;
}

export interface ProfileInput {
  address: string | null;
  city: City;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
}

export interface Problem {
  code: string;
  message: string;
  next_step?: string | null;
}

export interface CartItem {
  dish_id: string;
  name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  spice_level: number;
  allergens?: string[]; // Missing from previews saved before allergens were shown.
  conflict: Problem | null;
}

export interface Cart {
  restaurant: { id: string; name: string; is_open: boolean } | null;
  items: CartItem[];
  total: number;
  eta_minutes: number | null;
  problems: Problem[];
  warnings: string[];
}

export interface PreviewCardData {
  stage: 1 | 2;
  // Stage 1 is a preview; stage 2 is a second confirmation, with the cart attached.
  cart: Cart | null;
  total?: number;
  eta_minutes?: number;
  address?: string;
  warnings?: string[];
  reasons?: string[];
  message?: string;
}

export type OrderStatus =
  'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';

export interface OrderSummary {
  id: string;
  status: OrderStatus;
  restaurant_name: string;
  total: number;
  placed_at: string;
}

export interface Order {
  id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: { dish_id: string; name: string; quantity: number; line_total: number }[];
  total: number;
  address: string;
  history: { status: OrderStatus; at: string }[];
  eta_minutes: number | null;
  can_cancel: boolean;
}

export interface TraceStep {
  name: string;
  ok: boolean;
  summary: string;
}

export interface StoredMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  trace: TraceStep[];
  preview: PreviewCardData | null;
}

export interface LatestConversation {
  conversation: { id: string; awaiting_confirmation: boolean; messages: StoredMessage[] } | null;
  replying: boolean;
  chat_available: boolean;
}

export interface HostGroup {
  token: string;
  expires_at: string;
  link_expired: boolean;
  guests: string[];
  added: { dish_id: string; name: string; quantity: number }[];
}

export interface TokenStatus {
  active: boolean;
  created_at: string | null;
  expires_at: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly nextStep: string | null;

  constructor(status: number, problem: Problem) {
    super(problem.message);
    this.status = status;
    this.code = problem.code;
    this.nextStep = problem.next_step ?? null;
  }
}

export async function problemFrom(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Problem;
    return new ApiError(response.status, body);
  } catch {
    return new ApiError(response.status, {
      code: 'UNAVAILABLE',
      message: 'The server did not answer properly. Please try again.',
    });
  }
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: 'same-origin',
      headers: body === undefined ? headers : { ...headers, 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, {
      code: 'OFFLINE',
      message: 'Could not reach Twiggy. Check your connection and try again.',
    });
  }
  if (!response.ok) throw await problemFrom(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  account: () => request<Account>('GET', '/api/profile'),
  signUp: (email: string, password: string) =>
    request<Account>('POST', '/api/auth/signup', { email, password }),
  logIn: (email: string, password: string) =>
    request<Account>('POST', '/api/auth/login', { email, password }),
  logOut: () => request<void>('POST', '/api/auth/logout'),
  saveProfile: (profile: ProfileInput) => request<Profile>('PUT', '/api/profile', profile),
  cart: () => request<Cart>('GET', '/api/cart'),
  setQuantity: (dishId: string, quantity: number) =>
    request<Cart>('PATCH', `/api/cart/items/${encodeURIComponent(dishId)}`, { quantity }),
  emptyCart: () => request<Cart>('DELETE', '/api/cart/items'),
  orders: () => request<OrderSummary[]>('GET', '/api/orders'),
  order: (id: string) =>
    request<{ order: Order }>('GET', `/api/orders/${encodeURIComponent(id)}`).then(
      (found) => found.order,
    ),
  cancelOrder: (id: string) =>
    request<unknown>('POST', `/api/orders/${encodeURIComponent(id)}/cancel`),
  latestConversation: () => request<LatestConversation>('GET', '/api/conversations/latest'),
  group: () => request<HostGroup | null>('GET', '/api/group-order'),
  startGroup: (hostName: string) =>
    request<HostGroup>('POST', '/api/group-order', { host_name: hostName }),
  endGroup: () => request<void>('DELETE', '/api/group-order'),
  tokenStatus: () => request<TokenStatus>('GET', '/api/mcp-tokens'),
  newToken: () => request<{ token: string; note: string }>('POST', '/api/mcp-tokens'),
  revokeToken: () => request<void>('DELETE', '/api/mcp-tokens'),
};

export function rupees(amount: number): string {
  return `₹${amount.toLocaleString('en-IN')}`;
}

export const STATUS_LABEL: Record<OrderStatus, string> = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted by the restaurant',
  PREPARING: 'Being prepared',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};
