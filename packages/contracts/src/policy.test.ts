import { describe, expect, it } from 'vitest';
import {
  AVVISO_CARICAMENTO_BASE,
  calcolaPagineAmmesse,
  permessiPerPiano,
} from './policy';

describe('Policy centralizzata Base / Pro / Ultra (Parte C)', () => {
  it('applica correttamente la regola pagine Base: N < 30 -> N, N >= 30 -> floor(N / 2)', () => {
    expect(() => calcolaPagineAmmesse('base', 0)).toThrow();
    expect(() => calcolaPagineAmmesse('base', -3)).toThrow();
    expect(() => calcolaPagineAmmesse('base', 1.5)).toThrow();

    expect(calcolaPagineAmmesse('base', 1)).toBe(1);
    expect(calcolaPagineAmmesse('base', 29)).toBe(29);
    expect(calcolaPagineAmmesse('base', 30)).toBe(15);
    expect(calcolaPagineAmmesse('base', 31)).toBe(15);
    expect(calcolaPagineAmmesse('base', 40)).toBe(20);
  });

  it('non riduce mai le pagine per Pro, Ultra o Admin', () => {
    for (const n of [1, 29, 30, 31, 40, 120]) {
      expect(calcolaPagineAmmesse('pro', n)).toBe(n);
      expect(calcolaPagineAmmesse('ultra', n)).toBe(n);
      expect(calcolaPagineAmmesse('base', n, true)).toBe(n);
    }
  });

  it('rispetta la matrice permessi approvata dal Committente', () => {
    const base = permessiPerPiano('base');
    expect(base.pubblicita).toBe(true);
    expect(base.mappa_concettuale).toBe(false);
    expect(base.ripasso_dinamico_sfida).toBe(false);
    expect(base.ripetizione_voce).toBe(false);
    expect(base.quiz_illimitati).toBe(false);

    const pro = permessiPerPiano('pro');
    expect(pro.pubblicita).toBe(false);
    expect(pro.mappa_concettuale).toBe(true);
    expect(pro.quiz_illimitati).toBe(true);
    expect(pro.ripasso_dinamico_sfida).toBe(false);
    expect(pro.ripetizione_voce).toBe(false);

    const ultra = permessiPerPiano('ultra');
    expect(ultra.pubblicita).toBe(false);
    expect(ultra.mappa_concettuale).toBe(true);
    expect(ultra.quiz_illimitati).toBe(true);
    expect(ultra.ripasso_dinamico_sfida).toBe(true);
    expect(ultra.ripetizione_voce).toBe(true);
    expect(ultra.documento_completo).toBe(true);
  });

  it('espone il testo obbligatorio di avviso caricamento Base', () => {
    expect(AVVISO_CARICAMENTO_BASE).toBe(
      'Attenzione: ogni caricamento equivale a 1 corso e consuma 1 corso della quota mensile Base.',
    );
  });
});
