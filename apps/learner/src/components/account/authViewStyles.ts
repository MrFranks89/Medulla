import { StyleSheet } from 'react-native';

// Stili condivisi dalle viste di autenticazione (AuthViews.tsx e
// AuthViewsSecondary.tsx). Estratti per rispettare la regola delle 400 righe.
export interface AuthViewProps {
  dark: boolean;
  C: any;
  primaryColor: string;
}

export const authViewStyles = StyleSheet.create({
  viewSection: {
    gap: 14,
  },
  subtitle: {
    fontSize: 14,
    color: '#4b5563',
    lineHeight: 20,
    marginBottom: 6,
  },
  hintText: {
    fontSize: 12,
    color: '#6b7280',
    textAlign: 'center',
    marginTop: 8,
  },
  input: {
    height: 48,
    borderWidth: 1,
    borderColor: '#d1d5db',
    borderRadius: 8,
    paddingHorizontal: 14,
    fontSize: 15,
    backgroundColor: '#f9fafb',
    color: '#111827',
  },
  primaryBtn: {
    height: 48,
    borderRadius: 8,
    justifyContent: 'center',
    alignItems: 'center',
    marginTop: 6,
  },
  primaryBtnText: {
    color: '#ffffff',
    fontSize: 15,
    fontWeight: '600',
  },
  secondaryBtn: {
    height: 48,
    borderRadius: 8,
    justifyContent: 'center',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#d1d5db',
    backgroundColor: '#f9fafb',
  },
  secondaryBtnText: {
    color: '#1f2937',
    fontSize: 15,
    fontWeight: '600',
  },
  linkBtn: {
    minHeight: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  linkBtnText: {
    fontSize: 14,
    fontWeight: '500',
  },
  verifyIcon: {
    fontSize: 48,
    textAlign: 'center',
    marginVertical: 12,
  },
  successBox: {
    backgroundColor: '#ecfdf5',
    borderWidth: 1,
    borderColor: '#a7f3d0',
    borderRadius: 8,
    padding: 16,
    alignItems: 'center',
  },
  successText: {
    color: '#065f46',
    fontSize: 14,
    textAlign: 'center',
    lineHeight: 20,
  },
});
