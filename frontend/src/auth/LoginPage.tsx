import { type SubmitEvent, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { errorMessage } from "../api/client";
import { useLogin, useSession } from "./queries";
import { returnPath } from "./returnPath";

export function LoginPage() {
  const location = useLocation();
  const session = useSession();
  const login = useLogin();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  if (session.data) {
    return <Navigate to={returnPath(location.state)} replace />;
  }

  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    login.mutate({ username, password });
  };

  return (
    <main className="login">
      <div className="form">
        <form onSubmit={onSubmit}>
          <fieldset className="fieldset">
            <legend className="legend">Log in</legend>
            <label className="login__label" htmlFor="login-username">
              Username
            </label>
            <input
              id="login-username"
              className="input"
              type="text"
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              autoFocus
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
            <label className="login__label" htmlFor="login-password">
              Password
            </label>
            <input
              id="login-password"
              className="input"
              type="password"
              name="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <button type="submit" className="submit-button" disabled={login.isPending}>
              {login.isPending ? "Logging in…" : "Log in"}
            </button>
          </fieldset>
        </form>
        {login.isError ? (
          <p className="error" role="alert">
            {errorMessage(login.error)}
          </p>
        ) : null}
      </div>
    </main>
  );
}
