
import { useState, type FormEvent } from 'react';
import { Link, useLocation } from 'wouter';
import { resetPassword } from '@/lib/auth';

export default function ResetPassword() {
  const [, setLocation] = useLocation();

  const token = new URLSearchParams(window.location.search).get('token') || '';

  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const requirements = [
    { label: 'At least 8 characters', valid: password.length >= 8 },
    { label: 'One uppercase letter', valid: /[A-Z]/.test(password) },
    { label: 'One lowercase letter', valid: /[a-z]/.test(password) },
    { label: 'One number', valid: /\d/.test(password) },
    {
      label: 'One special character',
      valid: /[!@#$%^&*(),.?":{}|<>]/.test(password),
    },
  ];

  const isStrongPassword = requirements.every((item) => item.valid);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setSuccess('');

    if (!token) {
      setError('Reset token is missing. Please request a new reset link.');
      return;
    }

    if (!isStrongPassword) {
      setError('Please meet all password requirements.');
      return;
    }

    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setIsSubmitting(true);

    try {
      const result = await resetPassword(token, password);
      setSuccess(result.message || 'Your password has been reset successfully.');
      setPassword('');
      setConfirmPassword('');
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to reset password. Please request a new link.',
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
          <p className="text-muted-foreground mt-2">Secure account recovery</p>
        </div>

        <div className="bg-card border rounded-xl p-6 sm:p-8 shadow-sm">
          <h2 className="text-xl font-semibold mb-2">Reset password</h2>
          <p className="text-sm text-muted-foreground mb-6">
            Create a new strong password for your account.
          </p>

          {!token && (
            <p className="error-note mb-4" role="alert">
              Reset token is missing. Please request a new reset link.
            </p>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="form-field">
              <label htmlFor="new-password" className="form-label">
                New password
              </label>
              <input
                id="new-password"
                type="password"
                className="field-input"
                placeholder="Enter your new password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="new-password"
                maxLength={128}
                required
              />
            </div>

            <div className="rounded-lg border bg-muted/30 p-3">
              <p className="text-sm font-semibold mb-2">
                Password requirements
              </p>
              <ul className="space-y-2">
                {requirements.map((item) => (
                  <li
                    key={item.label}
                    className={`flex items-center gap-2 text-xs ${
                      item.valid ? 'text-emerald-600' : 'text-muted-foreground'
                    }`}
                  >
                    <span>{item.valid ? '✓' : '○'}</span>
                    {item.label}
                  </li>
                ))}
              </ul>
            </div>

            <div className="form-field">
              <label htmlFor="confirm-password" className="form-label">
                Confirm new password
              </label>
              <input
                id="confirm-password"
                type="password"
                className="field-input"
                placeholder="Enter your password again"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                autoComplete="new-password"
                required
              />
            </div>

            {error && (
              <p className="error-note" role="alert">{error}</p>
            )}

            {success && (
              <div className="space-y-3">
                <p className="text-sm text-emerald-600" role="status">
                  {success}
                </p>
                <button
                  type="button"
                  onClick={() => setLocation('/login')}
                  className="button-primary w-full"
                >
                  Go to Login
                </button>
              </div>
            )}

            {!success && (
              <button
                type="submit"
                className="button-primary w-full"
                disabled={isSubmitting || !token}
              >
                {isSubmitting ? 'Resetting password...' : 'Reset Password'}
              </button>
            )}
          </form>

          <p className="text-sm text-center mt-6 text-muted-foreground">
            <Link href="/login" className="font-semibold text-primary">
              Back to login
            </Link>
          </p>
        </div>
      </div>
    </main>
  );
}
