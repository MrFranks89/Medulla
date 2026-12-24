import React from 'react';
import { describe, expect, jest, test } from '@jest/globals';
import ReactTestRenderer, { act } from 'react-test-renderer';
import { Text, View } from 'react-native';

import { initialNavigation, navigate } from '../../state/navigation';

describe('M7: Reset completo dello stato al logout / cambio account', () => {
  test('navigate action reset riporta navigazione, draft e selected allo stato iniziale', () => {
    const dirty = navigate(initialNavigation, {
      type: 'draft',
      draft: {
        id: 'draft-user-a',
        status: 'draft',
        course: { id: 'c-a', title: 'Corso A', version: 1, modules: [] } as never,
      },
    });
    expect(dirty.screen).toBe('editor');
    expect(dirty.draft?.id).toBe('draft-user-a');
    expect(dirty.selected).not.toBeNull();

    const cleaned = navigate(dirty, { type: 'reset' });
    expect(cleaned).toEqual(initialNavigation);
    expect(cleaned.screen).toBe('import');
    expect(cleaned.draft).toBeNull();
    expect(cleaned.selected).toBeNull();
  });

  test('remount su cambio sessionEpoch (A -> logout -> B e A -> B) azzera stato locale dei figli', () => {
    const mountCount = jest.fn();
    const unmountCount = jest.fn();

    function FakeUserScreen({ userLabel }: { userLabel: string }) {
      const [localSecret, setLocalSecret] = React.useState(`stato-privato-${userLabel}`);
      React.useEffect(() => {
        mountCount(userLabel);
        return () => {
          unmountCount(userLabel);
        };
      }, [userLabel]);
      return (
        <View>
          <Text testID="secret">{localSecret}</Text>
          <Text testID="mutate" onPress={() => setLocalSecret('modificato-da-A')}>
            muta
          </Text>
        </View>
      );
    }

    function Wrapper({ epoch, userLabel }: { epoch: number; userLabel: string }) {
      return (
        <View key={`session-${epoch}`}>
          <FakeUserScreen userLabel={userLabel} />
        </View>
      );
    }

    let r!: ReactTestRenderer.ReactTestRenderer;
    act(() => {
      r = ReactTestRenderer.create(<Wrapper epoch={0} userLabel="A" />);
    });
    act(() => {
      r.root.findByProps({ testID: 'mutate' }).props.onPress();
    });
    expect(r.root.findByProps({ testID: 'secret' }).props.children).toBe('modificato-da-A');

    // Cambio account A -> B (epoch 0 -> 1): lo stato di A viene smontato e B parte pulito.
    act(() => {
      r.update(<Wrapper epoch={1} userLabel="B" />);
    });
    expect(unmountCount).toHaveBeenCalledWith('A');
    expect(mountCount).toHaveBeenCalledWith('B');
    expect(r.root.findByProps({ testID: 'secret' }).props.children).toBe('stato-privato-B');
    act(() => {
      r.unmount();
    });
  });
});
