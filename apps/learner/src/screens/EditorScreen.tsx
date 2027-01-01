import React, { useEffect, useReducer, useRef, useState } from 'react';
import { View, Text, TextInput, Switch } from 'react-native';
import { draftRequest, type Draft } from '../api/generation';
import {
  createEditorState,
  editorReducer,
  erroriDomande,
  erroriSoglia,
} from '../state/editor';
import {
  bozzaBloccata,
  messaggioErrore,
  richiestaPubblicazione,
  richiestaSalvataggio,
  validaBozza,
} from '../state/bozza';
import { DomandaEditor } from '../components/DomandaEditor';
import { EditorTabs, type TabItem } from '../components/EditorTabs';
import { ExamRulesSummary } from '../components/ExamRulesSummary';
import { Button, Card, Notice, useUiStyles } from '../components/ui';

export function EditorScreen({
  draft,
  onChange,
  onPreview,
  onPublished,
  initialTab,
}: {
  draft: Draft;
  onChange: (draft: Draft) => void;
  onPreview: () => void;
  onPublished?: (draft: Draft) => void;
  initialTab?: string;
}) {
  const styles = useUiStyles();
  const [{ course, dirty, reviewed, busy, error }, dispatch] = useReducer(
    editorReducer,
    draft.course,
    createEditorState,
  );
  const defaultTab = course.modules.length > 0 ? 'modulo-1' : 'panoramica';
  const [activeTab, setActiveTab] = useState<string>(initialTab ?? defaultTab);
  const published = draft.status === 'published';

  // Una soglia sotto il minimo blocca salvataggio e pubblicazione finché non viene corretta.
  const soglie = erroriSoglia(course);
  // Lo stesso per le regole dei tipi di domanda: errore sotto il campo, salvataggio bloccato.
  const domande = erroriDomande(course);
  const bloccata = bozzaBloccata(soglie, domande);
  // Esito autoritativo lato server: impedisce la finalizzazione se rileva segnaposto o campi incompleti.
  const qualityIssues = Array.isArray(draft.qualityIssues) ? draft.qualityIssues : [];
  const qualityBlocked = !published && (draft.publishable === false || qualityIssues.length > 0);

  const tabs: TabItem[] = [
    { id: 'panoramica', label: 'Panoramica' },
    ...course.modules.map((_, i) => ({
      id: `modulo-${i + 1}`,
      label: `Modulo ${i + 1}`,
    })),
    {
      id: 'domande',
      label: 'Domande & Quiz',
      badge: course.questions.length,
    },
    { id: 'tutto', label: 'Tutto' },
  ];

  function isTabActive(tabId: string) {
    return activeTab === 'tutto' || activeTab === tabId;
  }

  function change(path: (string | number)[], value: unknown) {
    dispatch({ type: 'change', path, value });
  }

  function field(label: string, path: (string | number)[], value: string, multiline = false) {
    return (
      <View key={path.join('.')} style={{ gap: 6 }}>
        <Text style={styles.muted}>{label}</Text>
        <TextInput
          accessibilityLabel={label}
          editable={!busy && !published}
          style={[styles.input, multiline && { minHeight: 100, textAlignVertical: 'top' }]}
          multiline={multiline}
          value={value}
          onChangeText={(text) => change(path, text)}
        />
      </View>
    );
  }

  const mountedRef = useRef(true);
  const saveTimeoutRef = useRef<any>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
    };
  }, []);

  async function save() {
    if (!mountedRef.current) return;
    dispatch({ type: 'start' });
    try {
      const richiesta = richiestaSalvataggio(draft, validaBozza(course));
      const next = await draftRequest(richiesta.path, richiesta.method, richiesta.body);
      if (!mountedRef.current) return;
      onChange(next);
      dispatch({ type: 'saved', course: next.course });
    } catch (e) {
      if (!mountedRef.current) return;
      dispatch({
        type: 'error',
        message: messaggioErrore(e, 'Salvataggio non riuscito.'),
      });
    } finally {
      if (mountedRef.current) dispatch({ type: 'end' });
    }
  }

  const saveRef = useRef(save);
  saveRef.current = save;

  useEffect(() => {
    if (!dirty || busy || published || bloccata) return;
    if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
    saveTimeoutRef.current = setTimeout(() => {
      void saveRef.current();
    }, 800);
    return () => {
      if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
    };
  }, [dirty, course, busy, published, bloccata]);

  async function publish() {
    dispatch({ type: 'start' });
    try {
      const richiesta = richiestaPubblicazione(draft, reviewed);
      const publishedDraft = await draftRequest(richiesta.path, richiesta.method, richiesta.body);
      if (!mountedRef.current) return;
      onChange(publishedDraft);
      if (onPublished) onPublished(publishedDraft);
      else onPreview();
    } catch (e) {
      if (!mountedRef.current) return;
      dispatch({ type: 'reviewed', value: false });
      dispatch({
        type: 'error',
        message: messaggioErrore(e, 'Pubblicazione non riuscita.'),
      });
    } finally {
      if (mountedRef.current) dispatch({ type: 'end' });
    }
  }

  return (
    <View style={{ gap: 20 }}>
      <Text style={styles.title}>{published ? 'Corso completato' : 'Revisione del corso'}</Text>
      <Notice
        text={`${published ? 'Corso pronto per lo studio' : 'Corso in preparazione'} · ID ${draft.id} · revisione ${draft.revision ?? 1}`}
      />
      {!!error && <Notice error text={error} />}

      <EditorTabs tabs={tabs} activeTab={activeTab} onSelectTab={setActiveTab} />

      <View style={{ display: isTabActive('panoramica') ? 'flex' : 'none', gap: 20 }}>
        {!!draft.warnings?.length && (
          <Card>
            <Text style={styles.subtitle}>Avvisi sul corso</Text>
            {draft.warnings.map((avviso, i) => (
              <Text key={i} style={styles.body}>
                • {avviso}
              </Text>
            ))}
          </Card>
        )}
        <Card>
          {field('Titolo del corso', ['title'], course.title)}
          {field('Descrizione', ['description'], course.description, true)}
        </Card>
      </View>

      {course.modules.map((module, mi) => (
        <View
          key={module.id}
          style={{ display: isTabActive(`modulo-${mi + 1}`) ? 'flex' : 'none' }}
        >
          <Card>
            <Text style={styles.subtitle}>{module.title}</Text>
            {module.lessons.map((lesson, li) => (
              <View key={lesson.id} style={{ gap: 16 }}>
                {lesson.slides.map((slide, si) => (
                  <View key={slide.id} style={{ gap: 12 }}>
                    {field(
                      `Titolo slide ${mi + 1}.${li + 1}.${si + 1}`,
                      ['modules', mi, 'lessons', li, 'slides', si, 'heading'],
                      slide.heading,
                    )}
                    {field(
                      `Testo slide ${mi + 1}.${li + 1}.${si + 1}`,
                      ['modules', mi, 'lessons', li, 'slides', si, 'body'],
                      slide.body,
                      true,
                    )}
                    <Text style={styles.muted}>Fonti: {slide.sourceRefs.join(', ')}</Text>
                  </View>
                ))}
              </View>
            ))}
            {module.exam && (
              <ExamRulesSummary
                moduleIndex={mi}
                exam={module.exam}
                sogliaErrore={soglie[mi]}
                disabled={busy || published}
                onChange={change}
              />
            )}
          </Card>
        </View>
      ))}

      <View style={{ display: isTabActive('domande') ? 'flex' : 'none' }}>
        <Card>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text style={styles.subtitle}>Domande e risposte</Text>
            <Text style={styles.muted}>{course.questions.length} totali</Text>
          </View>
          {course.questions.map((question, qi) => (
            <DomandaEditor
              key={question.id}
              question={question}
              qi={qi}
              errori={domande[qi]}
              disabled={busy || published}
              change={change}
            />
          ))}
        </Card>
      </View>

      <Card>
        <Text style={styles.subtitle}>Stato e finalizzazione</Text>
        {qualityBlocked && (
          <Notice
            error
            text={`Contenuti non finalizzabili: ${
              qualityIssues.length > 0
                ? qualityIssues.slice(0, 3).join('; ')
                : 'il server ha rilevato contenuti segnaposto o incompleti.'
            } Correggi i campi segnalati e attendi il salvataggio prima di finalizzare.`}
          />
        )}
        <View style={styles.row}>
          <View
            accessibilityLabel="Stato salvataggio"
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              paddingVertical: 8,
              paddingHorizontal: 12,
              backgroundColor:
                error || bloccata || qualityBlocked
                  ? '#fef2f2'
                  : busy || dirty
                    ? '#fef3c7'
                    : '#ecfdf5',
              borderRadius: 8,
            }}
          >
            <Text
              style={{
                fontSize: 13,
                fontWeight: '600',
                color:
                  error || bloccata || qualityBlocked
                    ? '#991b1b'
                    : busy || dirty
                      ? '#92400e'
                      : '#065f46',
              }}
            >
              {busy
                ? 'Salvataggio in corso…'
                : error || bloccata
                  ? 'Salvataggio non riuscito'
                  : dirty
                    ? 'Modifiche non salvate'
                    : qualityBlocked
                      ? 'Bozza salvata · contenuti da correggere'
                      : '✓ Salvato'}
            </Text>
          </View>
          <Button
            label={published ? 'Apri corso' : 'Anteprima corso'}
            secondary
            disabled={busy || dirty || bloccata || !!error}
            onPress={onPreview}
          />
        </View>
        {!published && (
          <Text style={styles.muted}>
            Il salvataggio conserva la bozza ma non certifica la qualità didattica dei contenuti.
          </Text>
        )}
        {!published && (
          <>
            <View style={styles.row}>
              <Switch
                accessibilityLabel="Confermo la revisione di lezioni quiz e fonti"
                disabled={busy || bloccata || qualityBlocked}
                value={reviewed && !qualityBlocked}
                onValueChange={(value) => dispatch({ type: 'reviewed', value })}
              />
              <Text style={styles.body}>Confermo la revisione di lezioni, quiz e fonti</Text>
            </View>
            <Button
              label="Finalizza corso"
              disabled={busy || dirty || !reviewed || bloccata || qualityBlocked}
              onPress={publish}
            />
          </>
        )}
        <Text style={styles.muted}>
          Identità, versione e fonti originali restano protette. La pubblicazione crea una copia non
          modificabile.
        </Text>
      </Card>
    </View>
  );
}
