import AsyncStorage from '@react-native-async-storage/async-storage';
import { normalizeReferralCode } from '../api/referral';

const REF_STORAGE_KEY = '@medulla_pending_invite_ref';
const TOKEN_STORAGE_KEY = '@medulla_pending_invite_token';
const EMAIL_STORAGE_KEY = '@medulla_pending_invite_email';
const TOKEN_RE = /^[A-Za-z0-9_-]{8,128}$/;

export interface PendingInviteParams {
  referralCode: string;
  inviteToken: string;
  email?: string;
}

let cachedParams: PendingInviteParams | null = null;

export function hasPendingInvite(params: PendingInviteParams | null | undefined): boolean {
  return Boolean(params && (params.referralCode || params.inviteToken));
}

export function extractInviteParamsFromSearch(search: string): PendingInviteParams {
  const qs = search.startsWith('?') ? search.slice(1) : search;
  const params = new URLSearchParams(qs);
  const rawRef = params.get('ref') || '';
  const rawToken = (params.get('invite') || '').trim();
  const rawEmail = (params.get('email') || '').trim().toLowerCase();
  const referralCode = rawRef.trim() ? normalizeReferralCode(rawRef) : '';
  const inviteToken = TOKEN_RE.test(rawToken) ? rawToken : '';
  const email = rawEmail.includes('@') && rawEmail.length <= 254 ? rawEmail : '';
  return { referralCode, inviteToken, ...(email ? { email } : {}) };
}

export async function captureInviteParamsFromLocation(): Promise<PendingInviteParams> {
  if (typeof window === 'undefined' || !window.location?.search) {
    return getPendingInviteParams();
  }
  const parsed = extractInviteParamsFromSearch(window.location.search);
  if (!parsed.referralCode && !parsed.inviteToken && !parsed.email) {
    return getPendingInviteParams();
  }
  cachedParams = parsed;
  try {
    if (parsed.referralCode) await AsyncStorage.setItem(REF_STORAGE_KEY, parsed.referralCode);
    if (parsed.inviteToken) await AsyncStorage.setItem(TOKEN_STORAGE_KEY, parsed.inviteToken);
    if (parsed.email) await AsyncStorage.setItem(EMAIL_STORAGE_KEY, parsed.email);
    else await AsyncStorage.removeItem(EMAIL_STORAGE_KEY);
  } catch {
    // Ignore ephemeral storage errors
  }
  return parsed;
}

export async function getPendingInviteParams(): Promise<PendingInviteParams> {
  if (cachedParams) return cachedParams;
  try {
    const [ref, token, email] = await Promise.all([
      AsyncStorage.getItem(REF_STORAGE_KEY),
      AsyncStorage.getItem(TOKEN_STORAGE_KEY),
      AsyncStorage.getItem(EMAIL_STORAGE_KEY),
    ]);
    cachedParams = {
      referralCode: ref ? normalizeReferralCode(ref) : '',
      inviteToken: token && TOKEN_RE.test(token) ? token : '',
      ...(email ? { email } : {}),
    };
    return cachedParams;
  } catch {
    return { referralCode: '', inviteToken: '' };
  }
}

export function resetInviteParamsCacheForTests(): void {
  cachedParams = null;
}

export async function clearPendingInviteParams(): Promise<void> {
  cachedParams = { referralCode: '', inviteToken: '' };
  try {
    await Promise.all([
      AsyncStorage.removeItem(REF_STORAGE_KEY),
      AsyncStorage.removeItem(TOKEN_STORAGE_KEY),
      AsyncStorage.removeItem(EMAIL_STORAGE_KEY),
    ]);
  } catch {
    // Ignore storage errors
  }
}
