import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

// Production sign-in is Google Workspace via Cloudflare Access only: the page signs in with that identity
// automatically. The email/password form is kept for local development (no Cloudflare in front).
const SHOW_PASSWORD_FORM = import.meta.env.DEV;

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [ssoState, setSsoState] = useState<"trying" | "failed">("trying");
  const { login, loginWithSso } = useAuth();
  const navigate = useNavigate();
  const tried = useRef(false);

  useEffect(() => {
    if (tried.current) return;
    tried.current = true;
    loginWithSso()
      .then(() => navigate("/", { replace: true }))
      .catch(() => setSsoState("failed"));
  }, [loginWithSso, navigate]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await login(email, password);
      navigate("/");
    } catch {
      setError("Incorrect email or password.");
    } finally {
      setLoading(false);
    }
  }

  if (ssoState === "trying") {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <h1>Viziwall Quotes</h1>
          <p>Signing in with your Viziwall Google account...</p>
        </div>
      </div>
    );
  }

  if (!SHOW_PASSWORD_FORM) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <h1>Viziwall Quotes</h1>
          <p className="form-error">
            Sign-in failed. Use your @viziwall.com Google Workspace account: sign out of Cloudflare Access and
            sign in again.
          </p>
          <button type="button" onClick={() => (window.location.href = "/cdn-cgi/access/logout")}>
            Sign out and try again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-page">
      <form className="auth-card" onSubmit={handleSubmit}>
        <h1>Viziwall Quotes</h1>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && <p className="form-error">{error}</p>}
        <button type="submit" disabled={loading}>
          {loading ? "Signing in..." : "Sign in"}
        </button>
      </form>
    </div>
  );
}
