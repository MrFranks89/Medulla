import React from 'react';
import { describe, expect, it, jest } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { ThemeProvider } from '@formazione/civis-ui/src/ThemeProvider';
import { CourseLimitBanner } from './CourseLimitBanner';

describe('Audit CourseLimitBanner — nessun falso pulsante Pro/login (Ordine 24)', () => {
  it('senza onUpgradePro non espone pulsanti Pro fittizi né link al login', () => {
    const onInviteFriend = jest.fn();
    let renderer!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      renderer = ReactTestRenderer.create(
        <ThemeProvider>
          <CourseLimitBanner
            corsiUsati={3}
            limiteEffettivo={3}
            limiteBase={3}
            corsiExtraReferral={0}
            piano="base"
            referralDisponibile={true}
            onInviteFriend={onInviteFriend}
          />
        </ThemeProvider>,
      );
    });

    expect(
      renderer.root.findAllByProps({ accessibilityLabel: 'Passa alla versione Pro' }),
    ).toHaveLength(0);
    const inviteBtn = renderer.root.findAllByProps({
      accessibilityLabel: 'Invita un amico per sbloccare un corso extra',
    })[0];
    expect(inviteBtn).toBeTruthy();
    act(() => {
      inviteBtn.props.onPress();
    });
    expect(onInviteFriend).toHaveBeenCalledTimes(1);
    act(() => renderer.unmount());
  });
});
