import React, { createContext, useContext, useMemo } from 'react';

export interface AuthConfigValue {
  authRequired: boolean;
  ocrAvailable: boolean;
  ocrAutoDefault: boolean;
}

const AuthConfigContext = createContext<AuthConfigValue>({
  authRequired: true,
  ocrAvailable: true,
  ocrAutoDefault: false,
});

export function AuthConfigProvider({
  authRequired,
  ocrAvailable = true,
  ocrAutoDefault = false,
  children,
}: {
  authRequired: boolean;
  ocrAvailable?: boolean;
  ocrAutoDefault?: boolean;
  children: React.ReactNode;
}) {
  const value = useMemo(
    () => ({ authRequired, ocrAvailable, ocrAutoDefault }),
    [authRequired, ocrAvailable, ocrAutoDefault],
  );
  return <AuthConfigContext.Provider value={value}>{children}</AuthConfigContext.Provider>;
}

export function useAuthConfig(): AuthConfigValue {
  return useContext(AuthConfigContext);
}
