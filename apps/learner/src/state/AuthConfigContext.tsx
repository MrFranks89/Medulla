import React, { createContext, useContext, useMemo } from 'react';

export interface AuthConfigValue {
  authRequired: boolean;
}

const AuthConfigContext = createContext<AuthConfigValue>({ authRequired: true });

export function AuthConfigProvider({
  authRequired,
  children,
}: {
  authRequired: boolean;
  children: React.ReactNode;
}) {
  const value = useMemo(() => ({ authRequired }), [authRequired]);
  return <AuthConfigContext.Provider value={value}>{children}</AuthConfigContext.Provider>;
}

export function useAuthConfig(): AuthConfigValue {
  return useContext(AuthConfigContext);
}
