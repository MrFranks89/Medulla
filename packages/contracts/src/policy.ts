import { z } from 'zod';

export const PianoCommercialeSchema = z.enum(['base', 'pro', 'ultra']);
export type PianoCommerciale = z.infer<typeof PianoCommercialeSchema>;

export const PlanPermissionsSchema = z.object({
  mappa_concettuale: z.boolean(),
  ripasso_dinamico_sfida: z.boolean(),
  ripetizione_voce: z.boolean(),
  duelli_creazione: z.boolean(),
  quiz_illimitati: z.boolean(),
  pubblicita: z.boolean(),
  documento_completo: z.boolean(),
});
export type PlanPermissions = z.infer<typeof PlanPermissionsSchema>;

export const QuotaMensileStatoSchema = z.object({
  periodo_mese: z.string(),
  rinnovo_il: z.string(),
  corsi_usati_mese: z.number().int().nonnegative(),
  limite_mensile_base: z.number().int().nonnegative().nullable(),
  corsi_extra_referral: z.number().int().nonnegative(),
  limite_mensile_effettivo: z.number().int().nonnegative().nullable(),
  corsi_residui_mese: z.number().int().nonnegative().nullable(),
  materiali_attivi: z.number().int().nonnegative(),
  quiz_usati_mese: z.number().int().nonnegative(),
  limite_quiz_mensile: z.number().int().nonnegative().nullable(),
  upload_consuma_corso: z.boolean(),
  cancellazione_non_ripristina_quota: z.boolean().optional(),
});
export type QuotaMensileStato = z.infer<typeof QuotaMensileStatoSchema>;

export const AVVISO_CARICAMENTO_BASE =
  'Attenzione: ogni caricamento equivale a 1 corso e consuma 1 corso della quota mensile Base.';

export const NOTA_CANCELLAZIONE_QUOTA =
  'Eliminare un file libera lo spazio tecnico ma non ripristina la quota mensile già consumata.';

/** Policy centralizzata lato client (allineata a services/api/formazione_api/account/policy.py). */
export function permessiPerPiano(piano: PianoCommerciale, isAdmin = false): PlanPermissions {
  if (isAdmin || piano === 'ultra') {
    return {
      mappa_concettuale: true,
      ripasso_dinamico_sfida: true,
      ripetizione_voce: true,
      duelli_creazione: true,
      quiz_illimitati: true,
      pubblicita: false,
      documento_completo: true,
    };
  }
  if (piano === 'pro') {
    return {
      mappa_concettuale: true,
      ripasso_dinamico_sfida: false,
      ripetizione_voce: false,
      duelli_creazione: true,
      quiz_illimitati: true,
      pubblicita: false,
      documento_completo: true,
    };
  }
  return {
    mappa_concettuale: false,
    ripasso_dinamico_sfida: false,
    ripetizione_voce: false,
    duelli_creazione: false,
    quiz_illimitati: false,
    pubblicita: true,
    documento_completo: false,
  };
}

/** Regola pagine Base (C2): N < 30 -> N; N >= 30 -> floor(N / 2). Pro/Ultra/Admin: N. */
export function calcolaPagineAmmesse(
  piano: PianoCommerciale,
  totalePagine: number,
  isAdmin = false,
): number {
  if (!Number.isInteger(totalePagine) || totalePagine <= 0) {
    throw new Error('Il numero totale di pagine deve essere un intero positivo.');
  }
  if (isAdmin || piano !== 'base') {
    return totalePagine;
  }
  return totalePagine < 30 ? totalePagine : Math.floor(totalePagine / 2);
}
