"use client";

import { useState, useEffect } from "react";
import { ApiError, authApi, settingsApi, setToken, getToken, type UserRole } from "@/lib/api";

export const STORAGE_KEY_AUTH = "datanarrator_user_logged_in";
export const STORAGE_KEY_USER_PROFILE = "datanarrator_user_profile";
export const EVENT_AUTH_CHANGED = "datanarrator_auth_changed";
let checkedToken: string | null = null;
let profileCheck: { token: string; promise: Promise<void> } | null = null;

function readRole(role: unknown): UserRole {
  return role === "super_admin" || role === "admin" ? role : "user";
}

export function isAdminRole(role?: UserRole): boolean {
  return role === "admin" || role === "super_admin";
}

export interface UserProfile {
  displayName: string;
  username: string;
  email: string;
  role: UserRole;
}


const EMPTY_PROFILE: UserProfile = {
  displayName: "",
  username: "",
  email: "",
  role: "user",
};

export function getStoredUserProfile(): UserProfile {
  if (typeof window === "undefined") return EMPTY_PROFILE;
  try {
    const storage = sessionStorage.getItem(STORAGE_KEY_AUTH) === "true" ? sessionStorage : localStorage;
    const raw = storage.getItem(STORAGE_KEY_USER_PROFILE);
    if (!raw) return EMPTY_PROFILE;
    const parsed = JSON.parse(raw);
    const username = parsed.username || "";
    return {
      displayName: parsed.displayName || parsed.display_name || username || "User",
      username,
      email: parsed.email || "",
      role: readRole(parsed.role),
    };
  } catch (e) {
    return EMPTY_PROFILE;
  }
}

export function saveStoredUserProfile(profile: Partial<UserProfile>): void {
  if (typeof window === "undefined") return;
  try {
    const current = getStoredUserProfile();
    const updated = { ...current, ...profile };
    const storage = sessionStorage.getItem(STORAGE_KEY_AUTH) === "true" ? sessionStorage : localStorage;
    storage.setItem(STORAGE_KEY_USER_PROFILE, JSON.stringify(updated));
    window.dispatchEvent(new Event(EVENT_AUTH_CHANGED));
  } catch (e) {
    // ignore storage error
  }
}


export function getIsLoggedIn(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const sessionVal = sessionStorage.getItem(STORAGE_KEY_AUTH);
    const localVal = localStorage.getItem(STORAGE_KEY_AUTH);
    return (sessionVal === "true" || localVal === "true") && !!getToken();
  } catch (e) {
    return false;
  }
}

export function setLoggedIn(loggedIn: boolean, remember = false): void {
  if (typeof window === "undefined") return;
  try {
    if (loggedIn) {
      sessionStorage.removeItem(STORAGE_KEY_AUTH);
      localStorage.removeItem(STORAGE_KEY_AUTH);
      (remember ? localStorage : sessionStorage).setItem(STORAGE_KEY_AUTH, "true");
    } else {
      checkedToken = null;
      sessionStorage.removeItem(STORAGE_KEY_AUTH);
      localStorage.removeItem(STORAGE_KEY_AUTH);
      localStorage.removeItem(STORAGE_KEY_USER_PROFILE);
      sessionStorage.removeItem(STORAGE_KEY_USER_PROFILE);
      setToken(null);
    }
    window.dispatchEvent(new Event(EVENT_AUTH_CHANGED));
  } catch (e) {
    // ignore storage error
  }
}

export function logout(): void {
  // Notify backend (stateless JWT) then clear the local session
  if (getToken()) settingsApi.logout().catch(() => {});
  setLoggedIn(false);
}

// ==============================================================================
// Backend authentication (Flask /login, /register, /settings/profile)
// ==============================================================================

/** Log in against the backend, store the JWT and cache the user profile. */
export async function loginWithBackend(identifier: string, password: string, remember = false): Promise<UserProfile> {
  const result = await authApi.login(identifier.trim(), password);
  setToken(result.access_token, remember);
  const role = readRole(result.role);

  let profile: UserProfile = {
    displayName: identifier.trim(),
    username: identifier.trim(),
    email: identifier.includes("@") ? identifier.trim() : "",
    role,
  };
  try {
    const { profile: p } = await settingsApi.getProfile();
    checkedToken = result.access_token;
    profile = {
      displayName: p.display_name || p.username,
      username: p.username,
      email: p.email,
      role: p.role,
    };
  } catch (e) {
    // keep the minimal profile
  }

  setLoggedIn(true, remember);
  saveStoredUserProfile(profile);
  return profile;
}

/** Register a new account on the backend, then log in with it. */
export async function registerWithBackend(data: {
  username: string;
  email: string;
  password: string;
  displayName?: string;
}): Promise<UserProfile> {
  await authApi.register(data.username.trim(), data.email.trim(), data.password);
  const profile = await loginWithBackend(data.username, data.password);
  if (data.displayName && data.displayName.trim() && data.displayName.trim() !== profile.displayName) {
    try {
      await settingsApi.updateProfile(profile.username, data.displayName.trim());
      profile.displayName = data.displayName.trim();
      saveStoredUserProfile({ displayName: profile.displayName });
    } catch (e) {
      // display name is optional
    }
  }
  return profile;
}


export const EVENT_DELETION_REQUESTS_CHANGED = "datanarrator_deletion_requests_changed";

export function login(): void {
  setLoggedIn(true);
}

export function useAuth() {
  const [isLoggedIn, setIsLoggedInState] = useState<boolean>(false);
  const [profile, setProfileState] = useState<UserProfile>(EMPTY_PROFILE);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  useEffect(() => {
    let disposed = false;
    let expiry: ReturnType<typeof setTimeout> | undefined;
    const expireSession = () => setLoggedIn(false);
    const handleAuthChange = () => {
      clearTimeout(expiry);
      const loggedIn = getIsLoggedIn();
      if (loggedIn) {
        try {
          const token = getToken()!;
          const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
          const remaining = JSON.parse(atob(payload)).exp * 1000 - Date.now();
          if (!Number.isFinite(remaining) || remaining <= 0) {
            expireSession();
            return;
          }
          expiry = setTimeout(expireSession, remaining);
          if (checkedToken !== token) {
            if (profileCheck?.token !== token) {
              const promise = settingsApi.getProfile().then(({ profile: actual }) => {
                if (getToken() !== token) return;
                checkedToken = token;
                saveStoredUserProfile({
                  displayName: actual.display_name, username: actual.username,
                  email: actual.email, role: actual.role,
                });
              }).catch((error) => {
                if (getToken() === token && error instanceof ApiError && [401, 404, 422].includes(error.status)) {
                  expireSession();
                }
              }).finally(() => {
                if (profileCheck?.token === token) profileCheck = null;
              });
              profileCheck = { token, promise };
            }
            setIsLoading(true);
            profileCheck.promise.then(() => {
              if (!disposed && getToken() === token) {
                setProfileState(getStoredUserProfile());
                setIsLoading(false);
              }
            });
          } else {
            setIsLoading(false);
          }
        } catch {
          expireSession();
          return;
        }
      }
      if (!loggedIn) setIsLoading(false);
      setIsLoggedInState(loggedIn);
      setProfileState(loggedIn ? getStoredUserProfile() : EMPTY_PROFILE);
    };

    window.addEventListener(EVENT_AUTH_CHANGED, handleAuthChange);
    window.addEventListener("storage", handleAuthChange);
    window.addEventListener("datanarrator_session_expired", expireSession);
    handleAuthChange();

    return () => {
      disposed = true;
      window.removeEventListener(EVENT_AUTH_CHANGED, handleAuthChange);
      window.removeEventListener("storage", handleAuthChange);
      window.removeEventListener("datanarrator_session_expired", expireSession);
      clearTimeout(expiry);
    };
  }, []);

  const isAdmin = isLoggedIn && !isLoading && checkedToken === getToken() && isAdminRole(profile.role);

  return {
    isLoggedIn,
    isAdmin,
    isGuest: !isLoggedIn,
    isLoading,
    profile,
    updateProfile: (p: Partial<UserProfile>) => saveStoredUserProfile(p),
    login: () => setLoggedIn(true),
    logout: () => logout(),
  };
}
