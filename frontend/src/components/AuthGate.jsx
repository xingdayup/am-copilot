import { useCallback, useEffect, useRef, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import App from "../App";
import { abortBusinessRequests, AUTH_REQUIRED, authRequest } from "../api";
import amwayLogo from "../assets/amway-logo.png";
import "./login.css";

const DEMO_ACCOUNT = { username: "am.admin", password: "AMadmin2026" };

function LoginForm({ onLogin, message }) {
  const [username, setUsername] = useState("");
  const [passwordValue, setPasswordValue] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const user = useRef(null);
  const password = useRef(null);
  const submitBtn = useRef(null);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await onLogin({ username: username.trim(), password: passwordValue });
    } catch (e) {
      setError(e instanceof TypeError ? "无法连接服务，请稍后重试" : e.message);
      password.current?.select();
    } finally {
      setBusy(false);
    }
  }

  function fillDemo() {
    setUsername(DEMO_ACCOUNT.username);
    setPasswordValue(DEMO_ACCOUNT.password);
    setError("");
    submitBtn.current?.focus();
  }

  return (
    <form onSubmit={submit} className="login-form">
      <div className="login-brand">
        <img src={amwayLogo} alt="安利" />
        <h1 id="login-title">AM Copilot</h1>
      </div>
      <div className="login-field">
        <label htmlFor="login-user">账号</label>
        <input id="login-user" ref={user} autoComplete="username" name="username"
          autoCapitalize="none" spellCheck="false" placeholder="输入账号" required
          value={username} onChange={(e) => setUsername(e.target.value)} />
      </div>
      <div className="login-field">
        <label htmlFor="login-password">密码</label>
        <div className="login-password">
          <input ref={password} id="login-password" autoComplete="current-password" name="password"
            type={visible ? "text" : "password"} placeholder="输入密码" required
            value={passwordValue} onChange={(e) => setPasswordValue(e.target.value)} />
          <button type="button" aria-label={visible ? "隐藏密码" : "显示密码"}
            aria-pressed={visible} onClick={() => setVisible((v) => !v)}>
            {visible ? <EyeOff /> : <Eye />}
          </button>
        </div>
      </div>
      <div className="login-feedback" role="alert">{error || message}</div>
      <button ref={submitBtn} className="login-submit" type="submit" disabled={busy}>
        {busy ? "登录中…" : "登录"}
      </button>
      <div className="demo-credentials">
        <button type="button" className="demo-fill" onClick={fillDemo}>填入演示账号</button>
      </div>
    </form>
  );
}

export default function AuthGate() {
  const [state, setState] = useState({ page: "checking" });
  const version = useRef(0);
  const channel = useRef(null);

  const lock = useCallback((next) => {
    version.current++;
    abortBusinessRequests();
    setState(next);
  }, []);

  const check = useCallback(async (expired = false) => {
    const id = ++version.current;
    try {
      const info = await authRequest("status");
      if (id !== version.current) return;
      if (info.enabled && !info.authenticated) {
        lock({ page: "login", message: expired ? "登录已失效，请重新登录" : "" });
      } else {
        setState({ page: "ready", ...info });
      }
    } catch (e) {
      if (id === version.current) {
        lock({ page: "error", message: e instanceof TypeError ? "无法连接工作台，请检查服务是否已启动。" : e.message });
      }
    }
  }, [lock]);

  useEffect(() => {
    const unauthorized = () => {
      lock({ page: "checking" });
      check(true);
    };
    if ("BroadcastChannel" in window) {
      channel.current = new BroadcastChannel("am-copilot-auth");
      channel.current.onmessage = () => lock({ page: "login" });
    }
    window.addEventListener(AUTH_REQUIRED, unauthorized);
    check();
    return () => {
      version.current++;
      channel.current?.close();
      window.removeEventListener(AUTH_REQUIRED, unauthorized);
    };
  }, [check, lock]);

  useEffect(() => {
    if (state.page !== "ready" || !state.authenticated) return;
    const expire = () => lock({ page: "login", message: "登录已过期，请重新登录" });
    const timer = window.setTimeout(expire, state.expires_in * 1000);
    const refresh = () => {
      if (!document.hidden) check(true);
    };
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("pageshow", refresh);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("pageshow", refresh);
    };
  }, [state, check, lock]);

  async function login(credentials) {
    await authRequest("login", credentials);
    const info = await authRequest("status");
    if (!info.authenticated) throw new Error("登录未生效，请确认浏览器允许使用 Cookie。");
    setState({ page: "ready", ...info });
  }

  async function logout() {
    lock({ page: "checking" });
    try {
      await authRequest("logout");
      channel.current?.postMessage("logout");
      lock({ page: "login" });
    } catch {
      lock({ page: "error", retryLogout: true, message: "未能确认退出，请检查服务连接后重试。" });
    }
  }

  useEffect(() => {
    const showPattern = state.page !== "ready";
    document.body.classList.toggle("brand-pattern", showPattern);
    return () => document.body.classList.remove("brand-pattern");
  }, [state.page]);

  if (state.page === "ready") return <App username={state.username} onLogout={logout} />;

  return (
    <main className="login-page">
      <section className="login-panel" aria-labelledby="login-title">
        {state.page === "login" && <LoginForm onLogin={login} message={state.message} />}
        {state.page === "checking" && <p role="status">正在验证登录状态…</p>}
        {state.page === "error" && (
          <div role="alert">
            <p>{state.message}</p>
            <button type="button" className="login-submit" onClick={state.retryLogout ? logout : () => check()}>
              {state.retryLogout ? "重新退出" : "重试"}
            </button>
          </div>
        )}
      </section>
    </main>
  );
}
