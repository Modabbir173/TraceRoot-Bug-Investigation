
import { useState, type FormEvent } from 'react';
import { Link } from 'wouter';
import { forgotPassword } from '@/lib/auth';

export default function ForgotPassword() {
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [resetLink, setResetLink] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setMessage('');
    setResetLink('');
    setIsSubmitting(true);

    try {
      const result = await forgotPassword(email);

      setMessage(result.message || 'If the account exists, reset instructions have been generated.');

      if (result.reset_token) {
        setResetLink(
          `${window.location.origin}/reset-password?token=${encodeURIComponent(result.reset_token)}`,
        );
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to process your request. Please try again.',
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="auth-page bg-background">
      <div className="auth-container">
        <div className="text-center mb-8">
          <div className="brand-mark mx-auto mb-4">T</div>
          <h1 className="text-3xl font-bold tracking-tight">TraceRoot</h1>
          <p className="text-muted-foreground mt-2">Account recovery</p>
        </div>

        <div className="bg-card border rounded-xl p-6 sm:p-8 shadow-sm">
          <h2 className="text-xl font-semibold mb-2">Forgot password?</h2>
          <p className="text-sm text-muted-foreground mb-6">
            Enter your registered email address to generate a password reset link.
          </p>

          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="form-field">
              <label htmlFor="email" className="form-label">
                Email address
              </label>
              <input
                id="email"
                type="email"
                className="field-input"
                placeholder="you@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                required
              />
            </div>

            {message && (
              <p className="text-sm text-emerald-600" role="status">
                {message}
              </p>
            )}

            {error && (
              <p className="error-note" role="alert">{error}</p>
            )}

            {resetLink && (
              <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-4">
                <p className="text-sm font-semibold mb-2">
                  Demo password reset link
                </p>
                <a
                  href={resetLink}
                  className="break-all text-sm text-primary underline"
                >
                  Open password reset page
                </a>
                <p className="mt-2 text-xs text-muted-foreground">
                  This demo link expires after 15 minutes.
                </p>
              </div>
            )}

            <button
              type="submit"
              className="button-primary w-full"
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Processing...' : 'Generate Reset Link'}
            </button>
          </form>

          <p className="text-sm text-center mt-6 text-muted-foreground">
            Remember your password?{' '}
            <Link href="/login" className="font-semibold text-primary">
              Back to login
            </Link>
          </p>
        </div>
      </div>
    </main>
  );
}
