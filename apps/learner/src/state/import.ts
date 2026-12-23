import { sogliaMinima } from '@formazione/contracts';
import type { Document, Extraction } from '../api/documents';

export type ImportStep = 'config' | 'material' | 'study';
export type ExamModePreference = 'auto' | 'practice' | 'gate';

export type ImportState = {
  document: Document | null;
  range: boolean;
  from: string;
  to: string;
  engine: 'native' | 'docling' | 'trascrizione';
  result: Extraction | null;
  includeMap: boolean;
  includeCourse: boolean;
  includeGamify: boolean;
  includeVoice: boolean;
  examMode: ExamModePreference;
  questionsPerCheck: 1 | 2 | 3;
  passingScoreCheck: number;
  passingScoreGate: number | null;
  maxAttempts: number | null;
  step: ImportStep;
};

export const initialImport: ImportState = {
  document: null,
  range: false,
  from: '1',
  to: '1',
  engine: 'native',
  result: null,
  includeMap: true,
  includeCourse: true,
  includeGamify: true,
  includeVoice: true,
  examMode: 'auto',
  questionsPerCheck: 2,
  passingScoreCheck: 2,
  passingScoreGate: null,
  maxAttempts: null,
  step: 'config',
};

export type ImportAction =
  | { type: 'document'; value: Document }
  | { type: 'resetDocument' }
  | { type: 'range'; value: boolean }
  | { type: 'from' | 'to'; value: string }
  | { type: 'engine'; value: 'native' | 'docling' | 'trascrizione' }
  | { type: 'result'; value: Extraction }
  | { type: 'step'; value: ImportStep }
  | { type: 'toggleMap' | 'toggleCourse' | 'toggleGamify' | 'toggleVoice' }
  | { type: 'includeMap' | 'includeCourse' | 'includeGamify' | 'includeVoice'; value: boolean }
  | { type: 'examMode'; value: ExamModePreference }
  | { type: 'questionsPerCheck'; value: 1 | 2 | 3 }
  | { type: 'passingScoreCheck'; value: number }
  | { type: 'passingScoreGate'; value: number | null }
  | { type: 'maxAttempts'; value: number | null };

export function importReducer(state: ImportState, action: ImportAction): ImportState {
  switch (action.type) {
    case 'document': {
      const isImage = action.value.kind === 'image';
      const isAudio = action.value.kind === 'audio';
      return {
        ...initialImport,
        includeMap: state.includeMap,
        includeCourse: state.includeCourse,
        includeGamify: state.includeGamify,
        includeVoice: state.includeVoice,
        examMode: state.examMode,
        questionsPerCheck: state.questionsPerCheck,
        passingScoreCheck: state.passingScoreCheck,
        passingScoreGate: state.passingScoreGate,
        maxAttempts: state.maxAttempts,
        step: state.step === 'study' ? 'material' : state.step,
        engine: isAudio ? 'trascrizione' : isImage || action.value.hasDigitalText === false ? 'docling' : 'native',
        range: false,
        from: isImage || isAudio ? '' : '1',
        to: isImage || isAudio ? '' : String(action.value.pageCount || 1),
        document: action.value,
      };
    }
    case 'resetDocument':
      return {
        ...initialImport,
        includeMap: state.includeMap,
        includeCourse: state.includeCourse,
        includeGamify: state.includeGamify,
        includeVoice: state.includeVoice,
        examMode: state.examMode,
        questionsPerCheck: state.questionsPerCheck,
        passingScoreCheck: state.passingScoreCheck,
        passingScoreGate: state.passingScoreGate,
        maxAttempts: state.maxAttempts,
        step: 'material',
      };
    case 'result':
      return { ...state, result: action.value, step: 'study' };
    case 'step':
      return { ...state, step: action.value };
    case 'toggleMap':
      return { ...state, includeMap: !state.includeMap };
    case 'toggleCourse':
      return { ...state, includeCourse: !state.includeCourse };
    case 'toggleGamify':
      return { ...state, includeGamify: !state.includeGamify };
    case 'toggleVoice':
      return { ...state, includeVoice: !state.includeVoice };
    case 'questionsPerCheck': {
      const n = action.value;
      const min = sogliaMinima(n);
      const nextCheck = Math.min(n, Math.max(min, state.passingScoreCheck));
      const nextGate =
        state.passingScoreGate === null
          ? null
          : Math.min(n, Math.max(min, state.passingScoreGate));
      return {
        ...state,
        questionsPerCheck: n,
        passingScoreCheck: nextCheck,
        passingScoreGate: nextGate,
      };
    }
    case 'includeMap':
    case 'includeCourse':
    case 'includeGamify':
    case 'includeVoice':
    case 'examMode':
    case 'passingScoreCheck':
    case 'passingScoreGate':
    case 'maxAttempts':
      return { ...state, [action.type]: action.value };
    default:
      return { ...state, [action.type]: action.value, result: null };
  }
}
