import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  CheckCircle2,
  Headphones,
  Mail,
  MessageSquare,
  Package,
  RefreshCw,
  RotateCcw,
  Shield,
  Wrench,
} from 'lucide-react';
import { api, formatINR } from '../api/client';

const ORDER_STATUSES = ['PLACED', 'CONFIRMED', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'RETURNED'];
const RETURN_STATUSES = ['REQUESTED', 'APPROVED', 'PICKED_UP', 'REFUNDED', 'REJECTED'];
const TICKET_STATUSES = ['OPEN', 'IN_PROGRESS', 'RESOLVED'];

export default function AdminDashboard({ onError }) {
  const [adminKey, setAdminKey] = useState('dev-admin-key');
  const [section, setSection] = useState('orders'); // orders | returns | chats | support | emails
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState(null);

  const [analytics, setAnalytics] = useState(null);
  const [orders, setOrders] = useState([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [returns, setReturns] = useState([]);
  const [chats, setChats] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [emails, setEmails] = useState([]);

  const [ticketEdits, setTicketEdits] = useState({});

  async function loadDashboard() {
    setLoading(true);
    try {
      const [ana, ord, ret, cht, tkt, eml] = await Promise.all([
        api.admin.getAnalytics(adminKey),
        api.admin.getOrders(adminKey, statusFilter),
        api.admin.getReturns(adminKey),
        api.admin.getChats(adminKey),
        api.admin.getSupportTickets(adminKey),
        api.admin.getNotifications(adminKey),
      ]);
      setAnalytics(ana);
      setOrders(ord);
      setReturns(ret);
      setChats(cht);
      setTickets(tkt);
      setEmails(eml);
    } catch (err) {
      onError?.(`Admin load failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDashboard();
  }, [statusFilter]);

  function showToast(msg) {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  }

  async function handleOrderStatusChange(orderId, newStatus) {
    try {
      await api.admin.updateOrderStatus(adminKey, orderId, newStatus);
      showToast(
        newStatus === 'SHIPPED' || newStatus === 'DELIVERED'
          ? `Order #${orderId} updated to ${newStatus} & automated email sent!`
          : `Order #${orderId} updated to ${newStatus}.`
      );
      await loadDashboard();
    } catch (err) {
      onError?.(err.message);
    }
  }

  async function handleReturnStatusChange(returnId, newStatus) {
    try {
      await api.admin.updateReturnStatus(adminKey, returnId, newStatus);
      showToast(`Return #${returnId} updated to ${newStatus}.`);
      await loadDashboard();
    } catch (err) {
      onError?.(err.message);
    }
  }

  async function handleSaveTicket(ticket) {
    const draft = ticketEdits[ticket.ticket_id] || {};
    try {
      await api.admin.updateSupportTicket(adminKey, ticket.ticket_id, {
        status: draft.status ?? ticket.status,
        assigned_agent: draft.assigned_agent ?? ticket.assigned_agent ?? 'Priya (Support Lead)',
        resolution_notes: draft.resolution_notes ?? ticket.resolution_notes ?? '',
      });
      showToast(`Support Ticket #${ticket.ticket_id} updated.`);
      await loadDashboard();
    } catch (err) {
      onError?.(err.message);
    }
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-5 p-4 sm:px-6">
      {/* Header Bar */}
      <div className="flex flex-col justify-between gap-3 rounded-2xl border border-myntra-border bg-white p-4 shadow-sm sm:flex-row sm:items-center">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-myntra-ink text-white">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-myntra-ink">
              Admin Operations &amp; AI Monitoring Dashboard
            </h2>
            <p className="text-xs text-myntra-muted">
              Manage Orders, Returns, Automated Emails, AI Chats &amp; Human Support Handoffs
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="password"
            value={adminKey}
            onChange={(e) => setAdminKey(e.target.value)}
            placeholder="X-Admin-Key"
            className="w-36 rounded-lg border border-myntra-border px-2.5 py-1.5 text-xs focus:border-myntra-pink focus:outline-none"
            title="Admin API Key (dev default: dev-admin-key)"
          />
          <button
            type="button"
            onClick={loadDashboard}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-myntra-pink px-3 py-1.5 text-xs font-bold text-white hover:bg-myntra-pinkDark disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {toast && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-bold text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {toast}
        </div>
      )}

      {/* KPI Strip */}
      {analytics && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <KpiCard label="Total Revenue" value={formatINR(analytics.total_revenue)} accent="pink" />
          <KpiCard label="Total Orders" value={analytics.total_orders} />
          <KpiCard label="Open Returns" value={`${analytics.open_returns} / ${analytics.total_returns}`} />
          <KpiCard label="Support Queue" value={analytics.open_support_tickets} accent="amber" />
          <KpiCard label="AI Chat Turns" value={analytics.total_chat_turns} />
          <KpiCard label="Auto Emails" value={analytics.total_emails_sent} />
        </div>
      )}

      {/* Section Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'orders', label: `Orders (${orders.length})`, icon: Package },
          { id: 'returns', label: `Returns (${returns.length})`, icon: RotateCcw },
          { id: 'chats', label: `AI Chat Monitor (${chats.length})`, icon: MessageSquare },
          { id: 'support', label: `Human Support (${tickets.length})`, icon: Headphones },
          { id: 'emails', label: `Email Log (${emails.length})`, icon: Mail },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = section === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSection(tab.id)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-extrabold transition ${
                active
                  ? 'bg-myntra-ink text-white shadow-sm'
                  : 'border border-myntra-border bg-white text-myntra-ink hover:border-myntra-pink'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Main Section Panel */}
      <div className="overflow-hidden rounded-2xl border border-myntra-border bg-white shadow-sm">
        {/* 1. ORDERS MANAGER */}
        {section === 'orders' && (
          <div className="p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 className="text-sm font-extrabold text-myntra-ink">
                Order Fulfillment &amp; Automated Shipping Updates
              </h3>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-myntra-border px-2.5 py-1.5 text-xs font-semibold"
              >
                <option value="">All Statuses</option>
                {ORDER_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-myntra-border bg-myntra-surface/60 text-[11px] uppercase text-myntra-muted">
                  <tr>
                    <th className="px-3 py-2.5">Order</th>
                    <th className="px-3 py-2.5">Customer</th>
                    <th className="px-3 py-2.5">Items</th>
                    <th className="px-3 py-2.5">Total</th>
                    <th className="px-3 py-2.5">Status (Auto-Emails on Ship/Deliver)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-myntra-border">
                  {orders.map((o) => (
                    <tr key={o.order_id} className="hover:bg-myntra-surface/40">
                      <td className="px-3 py-2.5 font-extrabold text-myntra-ink">#{o.order_id}</td>
                      <td className="px-3 py-2.5">
                        <p className="font-bold text-myntra-ink">{o.customer_name}</p>
                        <p className="text-[11px] text-myntra-muted">{o.customer_email}</p>
                      </td>
                      <td className="px-3 py-2.5">{o.item_count} item(s)</td>
                      <td className="px-3 py-2.5 font-extrabold">{formatINR(o.total)}</td>
                      <td className="px-3 py-2.5">
                        <select
                          value={o.status}
                          onChange={(e) => handleOrderStatusChange(o.order_id, e.target.value)}
                          className="rounded-lg border border-myntra-border bg-white px-2.5 py-1 text-xs font-bold focus:border-myntra-pink focus:outline-none"
                        >
                          {ORDER_STATUSES.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* 2. RETURNS TRACKER */}
        {section === 'returns' && (
          <div className="p-4">
            <h3 className="mb-3 text-sm font-extrabold text-myntra-ink">Return Request Tracking</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-myntra-border bg-myntra-surface/60 text-[11px] uppercase text-myntra-muted">
                  <tr>
                    <th className="px-3 py-2.5">Return</th>
                    <th className="px-3 py-2.5">Order</th>
                    <th className="px-3 py-2.5">Customer</th>
                    <th className="px-3 py-2.5">Reason</th>
                    <th className="px-3 py-2.5">Refund Amt</th>
                    <th className="px-3 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-myntra-border">
                  {returns.map((r) => (
                    <tr key={r.return_id} className="hover:bg-myntra-surface/40">
                      <td className="px-3 py-2.5 font-extrabold">#{r.return_id}</td>
                      <td className="px-3 py-2.5 font-bold">#{r.order_id}</td>
                      <td className="px-3 py-2.5">{r.customer_name}</td>
                      <td className="max-w-xs px-3 py-2.5 text-myntra-muted">{r.reason}</td>
                      <td className="px-3 py-2.5 font-extrabold">{formatINR(r.order_total)}</td>
                      <td className="px-3 py-2.5">
                        <select
                          value={r.status}
                          onChange={(e) => handleReturnStatusChange(r.return_id, e.target.value)}
                          className="rounded-lg border border-myntra-border bg-white px-2.5 py-1 text-xs font-bold"
                        >
                          {RETURN_STATUSES.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* 3. AI CHAT MONITOR */}
        {section === 'chats' && (
          <div className="space-y-3 p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-extrabold text-myntra-ink">Live AI Conversation Monitor</h3>
              {analytics?.top_tools_called?.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <BarChart3 className="h-3.5 w-3.5 text-myntra-pink" />
                  {analytics.top_tools_called.slice(0, 4).map((t) => (
                    <span
                      key={t.tool}
                      className="rounded-full bg-myntra-blush px-2 py-0.5 font-bold text-myntra-pink"
                    >
                      {t.tool}: {t.count}
                    </span>
                  ))}
                </div>
              )}
            </div>
            {chats.length === 0 ? (
              <p className="py-8 text-center text-xs text-myntra-muted">
                No AI chat turns logged yet. Send a message in Shopping Chat to see live monitoring!
              </p>
            ) : (
              chats.map((c) => (
                <div key={c.log_id} className="rounded-xl border border-myntra-border p-3.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-extrabold text-myntra-ink">
                      {c.customer_name} • Session {c.session_id.slice(0, 8)}
                    </span>
                    <div className="flex items-center gap-2">
                      {c.escalated_to_human && (
                        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                          ESCALATED TO HUMAN
                        </span>
                      )}
                      <span className="text-[11px] text-myntra-muted">
                        {new Date(c.created_at).toLocaleString('en-IN')}
                      </span>
                    </div>
                  </div>
                  <p className="mt-2 rounded-lg bg-myntra-surface px-3 py-2 font-semibold text-myntra-ink">
                    Customer: {c.user_message}
                  </p>
                  <p className="mt-1.5 whitespace-pre-wrap px-1 text-myntra-muted">
                    AI: {c.ai_reply}
                  </p>
                  {c.tools_called.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {c.tools_called.map((tool, i) => (
                        <span
                          key={`${tool}-${i}`}
                          className="inline-flex items-center gap-1 rounded bg-myntra-blush px-2 py-0.5 text-[10px] font-bold text-myntra-pink"
                        >
                          <Wrench className="h-2.5 w-2.5" />
                          {tool}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {/* 4. HUMAN SUPPORT HANDOFF QUEUE */}
        {section === 'support' && (
          <div className="space-y-3 p-4">
            <h3 className="text-sm font-extrabold text-myntra-ink">Human Support Handoff Queue</h3>
            {tickets.length === 0 ? (
              <p className="py-8 text-center text-xs text-myntra-muted">
                No human support tickets yet. Customers can escalate via chat or the Human Help button.
              </p>
            ) : (
              tickets.map((t) => {
                const draft = ticketEdits[t.ticket_id] || {};
                return (
                  <div key={t.ticket_id} className="rounded-xl border border-myntra-border p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-extrabold text-myntra-ink">
                          Ticket #{t.ticket_id} — {t.customer_name} ({t.customer_email})
                        </span>
                        {t.order_id && (
                          <span className="ml-2 rounded bg-myntra-surface px-1.5 py-0.5 font-bold">
                            Order #{t.order_id}
                          </span>
                        )}
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          t.priority === 'HIGH'
                            ? 'bg-red-100 text-red-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {t.priority} PRIORITY • {t.status}
                      </span>
                    </div>

                    <p className="mt-2 rounded-lg bg-myntra-surface/70 p-2.5 text-myntra-ink">
                      {t.issue_summary}
                    </p>

                    <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-4">
                      <select
                        value={draft.status ?? t.status}
                        onChange={(e) =>
                          setTicketEdits((prev) => ({
                            ...prev,
                            [t.ticket_id]: { ...draft, status: e.target.value },
                          }))
                        }
                        className="rounded-lg border border-myntra-border px-2.5 py-1.5 text-xs font-bold"
                      >
                        {TICKET_STATUSES.map((st) => (
                          <option key={st} value={st}>
                            {st}
                          </option>
                        ))}
                      </select>

                      <input
                        type="text"
                        placeholder="Assign human agent..."
                        value={draft.assigned_agent ?? t.assigned_agent ?? ''}
                        onChange={(e) =>
                          setTicketEdits((prev) => ({
                            ...prev,
                            [t.ticket_id]: { ...draft, assigned_agent: e.target.value },
                          }))
                        }
                        className="rounded-lg border border-myntra-border px-2.5 py-1.5 text-xs"
                      />

                      <input
                        type="text"
                        placeholder="Resolution notes..."
                        value={draft.resolution_notes ?? t.resolution_notes ?? ''}
                        onChange={(e) =>
                          setTicketEdits((prev) => ({
                            ...prev,
                            [t.ticket_id]: { ...draft, resolution_notes: e.target.value },
                          }))
                        }
                        className="rounded-lg border border-myntra-border px-2.5 py-1.5 text-xs"
                      />

                      <button
                        type="button"
                        onClick={() => handleSaveTicket(t)}
                        className="rounded-lg bg-myntra-pink px-3 py-1.5 text-xs font-extrabold text-white hover:bg-myntra-pinkDark"
                      >
                        Save Handoff Update
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* 5. AUTOMATED EMAIL AUDIT LOG */}
        {section === 'emails' && (
          <div className="space-y-2.5 p-4">
            <h3 className="text-sm font-extrabold text-myntra-ink">Automated Email Notification Audit Log</h3>
            {emails.length === 0 ? (
              <p className="py-8 text-center text-xs text-myntra-muted">
                No automated emails logged yet. Place an order or update an order to SHIPPED!
              </p>
            ) : (
              emails.map((e) => (
                <div key={e.notification_id} className="rounded-xl border border-myntra-border p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-extrabold text-myntra-ink">{e.subject}</span>
                    <span className="rounded-full bg-myntra-blush px-2 py-0.5 text-[10px] font-bold text-myntra-pink">
                      {e.event_type} • {e.delivery_status}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-myntra-muted">
                    To: {e.recipient_email} • {new Date(e.created_at).toLocaleString('en-IN')}
                  </p>
                  <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-myntra-surface/60 p-2.5 font-sans text-[11px] text-myntra-ink">
                    {e.body}
                  </pre>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function KpiCard({ label, value, accent }) {
  return (
    <div className="rounded-2xl border border-myntra-border bg-white p-3.5 shadow-sm">
      <p className="text-[11px] font-bold uppercase tracking-wider text-myntra-muted">{label}</p>
      <p
        className={`mt-1 text-lg font-extrabold ${
          accent === 'pink'
            ? 'text-myntra-pink'
            : accent === 'amber'
            ? 'text-amber-600'
            : 'text-myntra-ink'
        }`}
      >
        {value}
      </p>
    </div>
  );
}
