import { z } from 'zod';
import { PlanPermissionsSchema, QuotaMensileStatoSchema } from './policy';

export const PianoSchema = z.enum(['base', 'pro', 'ultra']);
export type Piano = z.infer<typeof PianoSchema>;

export const UtenteVistaSchema = z.object({
  user_id: z.string(),
  email: z.string().nullable(),
  nome_visualizzato: z.string().max(40).nullable(),
  piano_effettivo: PianoSchema,
  is_admin: z.boolean().optional(),
  limite_base: z.number().int().nonnegative().nullable(),
  corsi_extra_referral: z.number().int().nonnegative(),
  limite_effettivo: z.number().int().nonnegative().nullable(),
  corsi_usati: z.number().int().nonnegative(),
  auth_required: z.boolean().optional().default(true),
  permessi: PlanPermissionsSchema.nullable().optional(),
  quota_mensile: QuotaMensileStatoSchema.nullable().optional(),
});
export type UtenteVista = z.infer<typeof UtenteVistaSchema>;

/** Un utente con user_id diverso da 'local' in ambiente authRequired è sempre un profilo cloud,
 * anche se un payload server restituisse un flag auth_required incoerente. */
export function isCloudProfileUser(
  utente: UtenteVista | null | undefined,
  authRequired: boolean,
): utente is UtenteVista {
  return Boolean(authRequired && utente && utente.user_id !== 'local');
}

export const CourseLimitReachedSchema = z.object({
  code: z.literal('COURSE_LIMIT_REACHED'),
  message: z.string(),
  limite_base: z.number().int().nonnegative(),
  corsi_extra_referral: z.number().int().nonnegative(),
  limite_effettivo: z.number().int().nonnegative(),
  corsi_usati: z.number().int().nonnegative(),
  piano: PianoSchema,
  referral_disponibile: z.boolean(),
  periodo_mese: z.string().optional(),
  rinnovo_il: z.string().optional(),
});
export type CourseLimitReached = z.infer<typeof CourseLimitReachedSchema>;

export const PatchMeRichiestaSchema = z.object({
  nome_visualizzato: z.string().trim().min(1).max(40),
});
export type PatchMeRichiesta = z.infer<typeof PatchMeRichiestaSchema>;

export const AccountErrorCodeSchema = z.enum([
  'AUTH_TOKEN_MISSING',
  'AUTH_TOKEN_INVALID',
  'AUTH_TOKEN_EXPIRED',
  'AUTH_REQUIRED_FOR_FEATURE',
  'FEATURE_NOT_ENABLED',
  'ADMIN_REQUIRED',
  'PLAN_PAGE_LIMIT_EXCEEDED',
  'QUIZ_LIMIT_REACHED',
  'COURSE_LIMIT_REACHED',
  'RATE_LIMITED',
]);
export type AccountErrorCode = z.infer<typeof AccountErrorCodeSchema>;
