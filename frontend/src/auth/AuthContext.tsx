import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  fetchCurrentUser,
  login as apiLogin,
  logout as apiLogout,
  register as apiRegister,
  type LoginPayload,
  type RegisterPayload,
} from "../api/auth";
import {
  clearStoredSession,
  getStoredToken,
  getStoredUserJson,
  registerUnauthorizedHandler,
  setStoredSession,
} from "../api/client";
import type { UserRead } from "../types/api";

interface AuthContextValue {
  user: UserRead | null;
  token: string | null;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<UserRead>;
  register: (payload: RegisterPayload) => Promise<UserRead>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function parseStoredUser(): UserRead | null {
  const raw = getStoredUserJson();
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserRead;
  } catch {
    return null;
  }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserRead | null>(() => parseStoredUser());
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(getStoredToken()));

  const clearSession = useCallback(() => {
    clearStoredSession();
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      clearSession();
    });
  }, [clearSession]);

  const refreshUser = useCallback(async () => {
    const activeToken = getStoredToken();
    if (!activeToken) {
      clearSession();
      setIsLoading(false);
      return;
    }
    try {
      const me = await fetchCurrentUser();
      setStoredSession(activeToken, JSON.stringify(me));
      setToken(activeToken);
      setUser(me);
    } catch {
      clearSession();
    } finally {
      setIsLoading(false);
    }
  }, [clearSession]);

  useEffect(() => {
    if (token) {
      void refreshUser();
    } else {
      setIsLoading(false);
    }
  }, [token, refreshUser]);

  const login = useCallback(async (payload: LoginPayload) => {
    const res = await apiLogin(payload);
    setStoredSession(res.access_token, JSON.stringify(res.user));
    setToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const register = useCallback(
    async (payload: RegisterPayload) => {
      await apiRegister(payload);
      return login({ email: payload.email, password: payload.password });
    },
    [login]
  );

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await apiLogout();
      }
    } catch {
      // Ignore logout network failures; always clear client session.
    } finally {
      clearSession();
    }
  }, [clearSession]);

  return (
    <AuthContext.Provider
      value={{ user, token, isLoading, login, register, logout, refreshUser }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
