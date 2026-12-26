import AsyncStorage from '@react-native-async-storage/async-storage';
import { normalizeReferralCode } from '../api/referral';

const REF_STORAGE_KEY = '@medulla_pending_invite_ref';
const TOKEN_STORAGE_KEY = '@medulla_pending_invite_token';
const TOKEN_RE = /^[A-Za-z0-9_-]{8,128}$/;

export interface PendingInviteParams {
  referralCode: string;
  inviteToken: string;
}

let cachedParams: PendingInviteParams | null = null;

export function extractInviteParamsFromSearch(search: string): PendingInviteParams {
  const qs = search.startsWith('?') ? search.slice(1) : search;
  const params = new URLSearchParams(qs);
  const rawRef = params.get('ref') || '';
  const rawToken = (params.get('invite') || '').trim();
  const referralCode = rawRef.trim() ? normalizeReferralCode(rawRef) : '';
  const inviteToken = TOKEN_RE.test(rawToken) ? rawToken : '';
  return { referralCode, inviteToken };
}

export async function captureInviteParamsFromLocation(): Promise<PendingInviteParams> {
  if (typeof window === 'undefined' || !window.location?.search) {
    return getPendingInviteParams();
  }
  const parsed = extractInviteParamsFromSearch(window.location.search);
  if (!parsed.referralCode && !parsed.inviteToken) {
    return getPendingInviteParams();
  }
  cachedParams = parsed;
  try {
    if (parsed.referralCode) await AsyncStorage.setItem(REF_STORAGE_KEY, parsed.referralCode);
    if (parsed.inviteToken) await AsyncStorage.setItem(TOKEN_STORAGE_KEY, parsed.inviteToken);
  } catch {
    // Ignore ephemeral storage errors
  }
  return parsed;
}

export async function getPendingInviteParams(): Promise<PendingInviteParams> {
  if (cachedParams) return cachedParams;
  try {
    const [ref, token] = await Promise.all([
      AsyncStorage.getItem(REF_STORAGE_KEY),
      AsyncStorage.getItem(TOKEN_STORAGE_KEY),
    ]);
    cachedParams = {
      referralCode: ref ? normalizeReferralCode(ref) : '',
      inviteToken: token && TOKEN_RE.test(token) ? token : '',
    };
    return cachedParams;
  } catch {
    return { referralCode: '', inviteToken: '' };
  }
}

export async function clearPendingInviteParams(): Promise<void> {
  cachedParams = { referralCode: '', inviteToken: '' };
  try {
    await Promise.all([
      AsyncStorage.removeItem(REF_STORAGE_KEY),
      AsyncStorage.removeItem(TOKEN_STORAGE_KEY),
    ]);
  } catch {
    // Ignore storage errors
  }
}
