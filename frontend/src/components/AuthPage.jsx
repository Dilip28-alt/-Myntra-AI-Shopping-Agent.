import React, { useState } from 'react';
import {
  AlertCircle,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  MapPin,
  Phone,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  User,
  UserPlus,
} from 'lucide-react';
import { api, setAuthToken } from '../api/client';

const AUTH_MODES = [
  {
    id: 'customer_login',
    label: 'Customer Login',
    badge: 'Shopper',
    icon: ShoppingBag,
    subtitle: 'Sign in to shop with AI, track orders, and manage your bag.',
  },
  {
    id: 'customer_register',
    label: 'Customer Register',
    badge: 'New Shopper',
    icon: UserPlus,
    subtitle: 'Create your shopper account to receive order & return emails at your inbox.',
  },
  {
    id: 'admin_login',
    label: 'Admin Login',
    badge: 'Operations',
    icon: ShieldCheck,
    subtitle: 'Sign in to access the Admin Operations & AI Monitoring Dashboard.',
  },
  {
    id: 'admin_register',
    label: 'Admin Register',
    badge: 'Invite Only',
    icon: KeyRound,
    subtitle: 'Register an administrator account using a backend-verified invitation code.',
  },
];

export default function AuthPage({ onAuthSuccess }) {
  const [mode, setMode] = useState('customer_login');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const [form, setForm] = useState({
    name: '',
    email: '',
    phone: '',
    city: 'Bengaluru',
    delivery_address: '',
    password: '',
    confirm_password: '',
    invitation_code: '',
  });

  const activeMode = AUTH_MODES.find((m) => m.id === mode) || AUTH_MODES[0];
  const isRegister = mode === 'customer_register' || mode === 'admin_register';
  const isAdmin = mode === 'admin_login' || mode === 'admin_register';

  function updateField(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }));
    if (error) setError(null);
  }

  function handleSwitchMode(nextMode) {
    setMode(nextMode);
    setError(null);
    setForm((prev) => ({
      ...prev,
      password: '',
      confirm_password: '',
      invitation_code: '',
    }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);

    if (isRegister) {
      if (form.password.length < 8) {
        setError('Password must be at least 8 characters long.');
        return;
      }
      if (form.password !== form.confirm_password) {
        setError('Password and Confirm Password do not match.');
        return;
      }
    }

    setLoading(true);
    try {
      let response;
      if (mode === 'customer_login') {
        response = await api.auth.loginCustomer(form.email.trim(), form.password);
      } else if (mode === 'customer_register') {
        response = await api.auth.registerCustomer({
          name: form.name.trim(),
          email: form.email.trim(),
          phone: form.phone.trim(),
          city: form.city.trim() || 'Bengaluru',
          delivery_address: form.delivery_address.trim(),
          password: form.password,
          confirm_password: form.confirm_password,
        });
      } else if (mode === 'admin_login') {
        response = await api.auth.loginAdmin(form.email.trim(), form.password);
      } else {
        response = await api.auth.registerAdmin({
          name: form.name.trim(),
          email: form.email.trim(),
          phone: form.phone.trim(),
          password: form.password,
          confirm_password: form.confirm_password,
          invitation_code: form.invitation_code.trim(),
        });
      }

      setAuthToken(response.access_token);
      onAuthSuccess(response.user);
    } catch (err) {
      setError(err.message || 'Authentication failed. Please check your details.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-gradient-to-br from-myntra-blush via-white to-myntra-surface">
      {/* Top Branding Bar */}
      <header className="border-b border-myntra-border bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-myntra-pink to-orange-500 text-lg font-black text-white shadow-sm">
              M
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <h1 className="text-lg font-extrabold tracking-tight text-myntra-ink">
                  MYNTRA <span className="text-myntra-pink">AI</span>
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full bg-myntra-blush px-2 py-0.5 text-[11px] font-semibold text-myntra-pink">
                  <Sparkles className="h-3 w-3" />
                  Shopping Agent
                </span>
              </div>
              <p className="text-xs text-myntra-muted">
                Secure Role-Based Access • Live PostgreSQL Inventory &amp; Email Automation
              </p>
            </div>
          </div>
          <div className="hidden items-center gap-2 text-xs font-semibold text-myntra-muted sm:flex">
            <Lock className="h-3.5 w-3.5 text-myntra-pink" />
            bcrypt + JWT Protected Sessions
          </div>
        </div>
      </header>

      {/* Main Centered Auth Card */}
      <main className="mx-auto flex w-full max-w-5xl flex-1 items-center justify-center px-4 py-8 sm:px-6">
        <div className="grid w-full overflow-hidden rounded-3xl border border-myntra-border bg-white shadow-xl lg:grid-cols-12">
          {/* Left Side: Four Separate Auth Options + Feature Summary */}
          <div className="flex flex-col justify-between bg-myntra-ink p-6 text-white sm:p-8 lg:col-span-5">
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-pink-200">
                <Sparkles className="h-3 w-3" />
                Choose Portal
              </span>
              <h2 className="mt-4 text-2xl font-extrabold leading-tight">
                Welcome to Myntra AI Shopping Agent
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-gray-300">
                Select one of the four secure authentication options below. Customers are directed
                to the AI Shopping Studio; verified Administrators are directed to the Operations
                Dashboard.
              </p>

              {/* 4 Separate Auth Mode Cards */}
              <div className="mt-6 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-1">
                {AUTH_MODES.map((opt) => {
                  const Icon = opt.icon;
                  const active = mode === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => handleSwitchMode(opt.id)}
                      className={`flex items-center justify-between rounded-xl border px-3.5 py-3 text-left transition ${
                        active
                          ? 'border-myntra-pink bg-myntra-pink text-white shadow-md'
                          : 'border-white/15 bg-white/5 text-gray-200 hover:border-white/40 hover:bg-white/10'
                      }`}
                    >
                      <div className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="text-xs font-extrabold">{opt.label}</span>
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          active ? 'bg-white/20 text-white' : 'bg-white/10 text-gray-300'
                        }`}
                      >
                        {opt.badge}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="mt-8 rounded-xl border border-white/10 bg-white/5 p-3.5 text-[11px] text-gray-300">
              <p className="font-bold text-white">Security Highlights</p>
              <ul className="mt-1.5 space-y-1">
                <li>• Passwords hashed with bcrypt &amp; tokens revoked on logout</li>
                <li>• Every customer receives order &amp; return emails at their own inbox</li>
                <li>• Admin registration requires a backend-verified invitation code</li>
              </ul>
            </div>
          </div>

          {/* Right Side: Active Form */}
          <div className="p-6 sm:p-8 lg:col-span-7">
            <div className="mb-5">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-myntra-blush px-2.5 py-1 text-[11px] font-bold text-myntra-pink">
                {isAdmin ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShoppingBag className="h-3.5 w-3.5" />}
                {activeMode.badge}
              </div>
              <h3 className="mt-2 text-xl font-extrabold text-myntra-ink">{activeMode.label}</h3>
              <p className="mt-1 text-xs text-myntra-muted">{activeMode.subtitle}</p>
            </div>

            {error && (
              <div className="mb-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-semibold text-red-700">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3.5">
              {isRegister && (
                <div>
                  <label className="mb-1 block text-xs font-bold text-myntra-ink">
                    Full Name
                  </label>
                  <div className="relative">
                    <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                    <input
                      type="text"
                      required
                      minLength={2}
                      value={form.name}
                      onChange={(e) => updateField('name', e.target.value)}
                      placeholder={isAdmin ? 'e.g. Store Operations Lead' : 'e.g. Priya Sharma'}
                      className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-3 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                    />
                  </div>
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-bold text-myntra-ink">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => updateField('email', e.target.value)}
                    placeholder="you@example.com"
                    className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-3 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                  />
                </div>
              </div>

              {isRegister && (
                <div>
                  <label className="mb-1 block text-xs font-bold text-myntra-ink">
                    Phone Number
                  </label>
                  <div className="relative">
                    <Phone className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                    <input
                      type="tel"
                      required
                      minLength={7}
                      value={form.phone}
                      onChange={(e) => updateField('phone', e.target.value)}
                      placeholder="+91-9876543210"
                      className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-3 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                    />
                  </div>
                </div>
              )}

              {mode === 'customer_register' && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-bold text-myntra-ink">City</label>
                    <div className="relative">
                      <MapPin className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                      <input
                        type="text"
                        value={form.city}
                        onChange={(e) => updateField('city', e.target.value)}
                        placeholder="Bengaluru"
                        className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-3 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-bold text-myntra-ink">
                      Delivery Address
                    </label>
                    <input
                      type="text"
                      value={form.delivery_address}
                      onChange={(e) => updateField('delivery_address', e.target.value)}
                      placeholder="Flat / Street, Area, PIN"
                      className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 px-3 py-2.5 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                    />
                  </div>
                </div>
              )}

              <div className={isRegister ? 'grid grid-cols-1 gap-3 sm:grid-cols-2' : ''}>
                <div>
                  <label className="mb-1 block text-xs font-bold text-myntra-ink">Password</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                    <input
                      type={showPassword ? 'text' : 'password'}
                      required
                      minLength={isRegister ? 8 : 1}
                      value={form.password}
                      onChange={(e) => updateField('password', e.target.value)}
                      placeholder={isRegister ? 'Min 8 characters' : 'Enter your password'}
                      className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-9 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((s) => !s)}
                      className="absolute right-2.5 top-2.5 text-myntra-muted hover:text-myntra-ink"
                      aria-label="Toggle password visibility"
                    >
                      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                {isRegister && (
                  <div>
                    <label className="mb-1 block text-xs font-bold text-myntra-ink">
                      Confirm Password
                    </label>
                    <div className="relative">
                      <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-muted" />
                      <input
                        type={showPassword ? 'text' : 'password'}
                        required
                        minLength={8}
                        value={form.confirm_password}
                        onChange={(e) => updateField('confirm_password', e.target.value)}
                        placeholder="Re-enter password"
                        className="w-full rounded-xl border border-myntra-border bg-myntra-surface/40 py-2.5 pl-9 pr-3 text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                      />
                    </div>
                  </div>
                )}
              </div>

              {mode === 'admin_register' && (
                <div>
                  <label className="mb-1 block text-xs font-bold text-myntra-ink">
                    Admin Invitation Code
                  </label>
                  <div className="relative">
                    <KeyRound className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-myntra-pink" />
                    <input
                      type="text"
                      required
                      value={form.invitation_code}
                      onChange={(e) => updateField('invitation_code', e.target.value)}
                      placeholder="Enter backend-issued code (e.g. MYN-ADM-...)"
                      className="w-full rounded-xl border border-myntra-pink/40 bg-myntra-blush/30 py-2.5 pl-9 pr-3 font-mono text-sm text-myntra-ink focus:border-myntra-pink focus:bg-white focus:outline-none"
                    />
                  </div>
                  <p className="mt-1 text-[11px] text-myntra-muted">
                    Validated strictly on the backend against hashed PostgreSQL invite records.
                  </p>
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className={`mt-2 w-full rounded-xl px-4 py-3 text-sm font-extrabold text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-60 ${
                  isAdmin
                    ? 'bg-myntra-ink hover:bg-slate-800'
                    : 'bg-myntra-pink hover:bg-myntra-pinkDark'
                }`}
              >
                {loading
                  ? 'Please wait...'
                  : mode === 'customer_login'
                  ? 'Login as Customer'
                  : mode === 'customer_register'
                  ? 'Create Customer Account'
                  : mode === 'admin_login'
                  ? 'Login to Admin Dashboard'
                  : 'Register Administrator Account'}
              </button>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
