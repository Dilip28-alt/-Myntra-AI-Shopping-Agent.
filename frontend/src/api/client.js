/**
 * API client connecting the React frontend to the FastAPI backend.
 *
 * Uses Vite's `/api` proxy during local dev (configured in `vite.config.js`),
 * or an explicit `VITE_API_BASE_URL` if set.
 */

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = data.detail || data.error || `Request failed (${response.status})`;
    const err = new Error(message);
    err.status = response.status;
    err.errorCode = data.error_code;
    throw err;
  }
  return data;
}

export function formatINR(amount) {
  const num = Number(amount || 0);
  return `₹${num.toLocaleString('en-IN', {
    minimumFractionDigits: num % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}

export const api = {
  getMe: () => request('/api/me'),
  getCart: () => request('/api/cart'),
  addToCart: (productId, size, quantity = 1) =>
    request('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ product_id: productId, size, quantity }),
    }),
  removeCartItem: (cartItemId) =>
    request(`/api/cart/items/${cartItemId}`, { method: 'DELETE' }),
  updateCartItem: (cartItemId, quantity) =>
    request(`/api/cart/items/${cartItemId}`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),
  clearCart: () => request('/api/cart', { method: 'DELETE' }),
  validateCartStock: () => request('/api/cart/validate-stock'),
  getProduct: (productId) => request(`/api/products/${productId}`),
  sendChat: (message, sessionId) =>
    request('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ message, session_id: sessionId || null }),
    }),
  clearChat: (sessionId) =>
    request(`/api/chat/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }),
  initiateCheckout: () =>
    request('/api/orders/checkout/initiate', { method: 'POST' }),
  cancelCheckout: () =>
    request('/api/orders/checkout/cancel', { method: 'POST' }),
  getPendingCheckout: () => request('/api/orders/checkout/pending'),
  confirmCheckout: (confirmationToken) =>
    request('/api/orders/checkout/confirm', {
      method: 'POST',
      body: JSON.stringify({ confirmation_token: confirmationToken }),
    }),
  placeOrder: () => request('/api/orders/place', { method: 'POST' }),
  getMyOrders: () => request('/api/orders'),
  trackOrder: (orderId) => request(`/api/orders/${orderId}/track`),
  cancelOrder: (orderId) =>
    request(`/api/orders/${orderId}/cancel`, { method: 'POST' }),
  checkReturnEligibility: (orderId) =>
    request(`/api/orders/${orderId}/return-eligibility`),
  startReturn: (orderId, reason) =>
    request(`/api/orders/${orderId}/return`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  getNotifications: () => request('/api/notifications'),
  requestHumanSupport: (issueSummary, orderId = null, sessionId = null, priority = 'MEDIUM') =>
    request('/api/support/handoff', {
      method: 'POST',
      body: JSON.stringify({
        issue_summary: issueSummary,
        order_id: orderId,
        session_id: sessionId,
        priority,
      }),
    }),
  // Day 6 Admin Dashboard APIs (require X-Admin-Key)
  admin: {
    getAnalytics: (adminKey) =>
      request('/api/admin/analytics', { headers: { 'X-Admin-Key': adminKey } }),
    getOrders: (adminKey, status = '') =>
      request(`/api/admin/orders${status ? `?status=${encodeURIComponent(status)}` : ''}`, {
        headers: { 'X-Admin-Key': adminKey },
      }),
    updateOrderStatus: (adminKey, orderId, status) =>
      request(`/api/admin/orders/${orderId}/status`, {
        method: 'PATCH',
        headers: { 'X-Admin-Key': adminKey },
        body: JSON.stringify({ status }),
      }),
    getReturns: (adminKey) =>
      request('/api/admin/returns', { headers: { 'X-Admin-Key': adminKey } }),
    updateReturnStatus: (adminKey, returnId, status) =>
      request(`/api/admin/returns/${returnId}/status`, {
        method: 'PATCH',
        headers: { 'X-Admin-Key': adminKey },
        body: JSON.stringify({ status }),
      }),
    getChats: (adminKey) =>
      request('/api/admin/chats', { headers: { 'X-Admin-Key': adminKey } }),
    getSupportTickets: (adminKey) =>
      request('/api/admin/support-tickets', { headers: { 'X-Admin-Key': adminKey } }),
    updateSupportTicket: (adminKey, ticketId, payload) =>
      request(`/api/admin/support-tickets/${ticketId}`, {
        method: 'PATCH',
        headers: { 'X-Admin-Key': adminKey },
        body: JSON.stringify(payload),
      }),
    getNotifications: (adminKey) =>
      request('/api/admin/notifications', { headers: { 'X-Admin-Key': adminKey } }),
  },
};
