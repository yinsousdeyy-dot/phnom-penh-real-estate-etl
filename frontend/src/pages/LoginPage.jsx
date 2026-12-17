import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router';
import { ArrowLeft, Building2, Eye, EyeOff, Lock, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { isUsingDefaultCredentials } from '../lib/auth.js';

export default function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const rawFrom = location.state?.from;
  const fromPath =
    typeof rawFrom === 'string' && rawFrom.startsWith('/') && !rawFrom.startsWith('//')
      ? rawFrom
      : '/admin';

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const errorRef = useRef(null);
  const usernameRef = useRef(null);

  useEffect(() => {
    document.title = 'Sign in | Phnom Penh Rental Portal';
  }, []);

  if (isAuthenticated) {
    return <Navigate to={fromPath} replace />;
  }

  const handleSubmit = (event) => {
    event.preventDefault();
    setError('');
    setSubmitting(true);

    const result = login(username, password, remember);
    setSubmitting(false);

    if (result.ok) {
      navigate(fromPath, { replace: true });
      return;
    }

    setError(result.error);
    requestAnimationFrame(() => {
      if (errorRef.current) errorRef.current.focus();
      else usernameRef.current?.focus();
    });
  };

  const showDefaultHint = isUsingDefaultCredentials();

  return (
    <div className="flex min-h-dvh flex-col bg-pp-bg">
      <main className="mx-auto grid w-full max-w-5xl flex-1 items-center gap-8 px-4 py-10 md:grid-cols-[1.05fr_1fr] lg:px-8">
        {/* Sign-in card placed first in mobile order so keyboards never bury Sign In */}
        <section
          aria-labelledby="signin-heading"
          className="order-1 rounded-2xl border border-pp-line bg-white p-6 shadow-pp-card sm:p-8 md:order-2"
        >
          <div className="mb-6 flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-pp-navy text-white shadow-sm">
              <Building2 className="h-6 w-6" aria-hidden="true" />
            </span>
            <div>
              <h1 id="signin-heading" className="m-0 text-xl font-bold text-pp-ink">
                Portal Admin Sign In
              </h1>
              <p className="mt-0.5 text-sm text-pp-muted">Phnom Penh Rental Market Intelligence</p>
            </div>
          </div>

          {error ? (
            <div
              ref={errorRef}
              tabIndex={-1}
              role="alert"
              id="login-error"
              className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-900"
            >
              {error}
            </div>
          ) : null}

          <form method="post" action="/login" onSubmit={handleSubmit} noValidate={false} className="space-y-5">
            <div>
              <label htmlFor="username" className="mb-1.5 block text-sm font-semibold text-pp-ink">
                Username <span aria-hidden="true" className="text-pp-red">*</span>
              </label>
              <input
                ref={usernameRef}
                id="username"
                name="username"
                type="text"
                autoComplete="username"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                enterKeyHint="next"
                required
                aria-invalid={error ? 'true' : undefined}
                aria-describedby={error ? 'login-error' : undefined}
                value={username}
                onChange={(e) => {
                  setUsername(e.target.value);
                  if (error) setError('');
                }}
                placeholder="admin"
                className="min-h-[48px] w-full rounded-xl border border-slate-400 bg-white px-3.5 py-2.5 text-pp-ink"
              />
            </div>

            <div>
              <label htmlFor="password" className="mb-1.5 block text-sm font-semibold text-pp-ink">
                Password <span aria-hidden="true" className="text-pp-red">*</span>
              </label>
              <div className="relative">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  enterKeyHint="done"
                  required
                  aria-invalid={error ? 'true' : undefined}
                  aria-describedby={error ? 'login-error' : undefined}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (error) setError('');
                  }}
                  placeholder="Enter portal password"
                  className="min-h-[48px] w-full rounded-xl border border-slate-400 bg-white py-2.5 ps-3.5 pe-12 text-pp-ink"
                />
                <button
                  type="button"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute end-1.5 top-1/2 flex h-10 w-10 -translate-y-1/2 cursor-pointer items-center justify-center rounded-lg text-pp-muted hover:bg-slate-100 hover:text-pp-ink"
                >
                  {showPassword ? (
                    <EyeOff className="h-5 w-5" aria-hidden="true" />
                  ) : (
                    <Eye className="h-5 w-5" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <input
                id="remember-session"
                name="remember"
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
                className="h-4 w-4 cursor-pointer rounded border-slate-400"
              />
              <label htmlFor="remember-session" className="cursor-pointer text-sm text-pp-muted">
                Keep me signed in on this browser
              </label>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="flex min-h-[48px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-pp-blue px-4 py-3 text-base font-semibold text-white shadow-sm hover:bg-blue-800 disabled:cursor-wait disabled:opacity-70"
            >
              <Lock className="h-4 w-4" aria-hidden="true" />
              <span>{submitting ? 'Signing in…' : 'Sign In'}</span>
            </button>
          </form>

          {showDefaultHint ? (
            <div className="mt-5 rounded-xl border border-blue-200 bg-blue-50/80 px-4 py-3 text-xs leading-relaxed text-slate-800">
              <p className="m-0 font-semibold text-pp-navy">Temporary default portal access</p>
              <p className="mt-1 mb-0">
                Username: <code className="rounded bg-white px-1.5 py-0.5 font-mono font-semibold">admin</code>{' '}
                · Password: <code className="rounded bg-white px-1.5 py-0.5 font-mono font-semibold">admin</code>
              </p>
            </div>
          ) : null}

          <div className="mt-5 border-t border-pp-line pt-4 text-center">
            <Link
              to="/overview"
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold text-pp-blue no-underline hover:bg-blue-50"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>Back to Market Overview (no sign-in needed)</span>
            </Link>
          </div>
        </section>

        {/* Left info panel */}
        <section className="pp-hero-gradient order-2 rounded-2xl p-8 text-white shadow-pp-card md:order-1">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-white/35 bg-white/15 px-3 py-1 text-xs font-semibold text-white">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            CADT DS-G2 · Admin Tools
          </span>
          <h2 className="mt-4 text-2xl font-bold leading-snug text-white sm:text-3xl">
            Phnom Penh Rental Market Intelligence
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-slate-200">
            All rental market charts, maps, and CSV downloads are open to everyone. Sign in here
            only to open the Portal Admin status page and server tool links.
          </p>
          <ul className="mt-6 space-y-2.5 text-sm text-slate-100">
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-teal-300" />
              <span>Check the active data source, snapshot date, and listing count</span>
            </li>
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-teal-300" />
              <span>Jump straight to Apache Airflow, Hadoop HDFS, and YARN on your server</span>
            </li>
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-teal-300" />
              <span>Copy clean public links for Overview, Districts, Pricing, Map, and Data</span>
            </li>
          </ul>
        </section>
      </main>
    </div>
  );
}
