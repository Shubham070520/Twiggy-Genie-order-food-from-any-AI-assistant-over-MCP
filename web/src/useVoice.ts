// Speech in and out, using what the browser provides. Typing always keeps working.
//
// Chrome, Edge and Safari can recognise speech; some send the audio to their own servers for it.

import { useCallback, useEffect, useRef, useState } from 'react';

// The parts of the Web Speech API used here. TypeScript does not include them.
interface RecognitionResult {
  isFinal: boolean;
  0: { transcript: string; confidence: number };
}
interface Recognition {
  lang: string;
  interimResults: boolean;
  start(): void;
  abort(): void;
  onresult: ((event: { results: ArrayLike<RecognitionResult> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
}
type RecognitionClass = new () => Recognition;

export interface Heard {
  text: string;
  sure: boolean; // The browser reported that it heard clearly.
}

export interface Voice {
  supported: boolean;
  listening: boolean;
  speaking: boolean;
  problem: string | null;
  listen: () => void;
  speak: (text: string) => void;
  stop: () => void;
}

export const VOICE_UNSUPPORTED =
  'This browser cannot recognise speech. Type instead, or use Chrome, Edge or Safari.';
const SURE = 0.7;
const PROBLEMS: Record<string, string> = {
  'not-allowed':
    'The microphone is blocked. Allow it in your browser’s settings for this site, or type instead.',
  'service-not-allowed': 'Speech recognition is turned off in this browser. Type instead.',
  'audio-capture': 'No microphone was found. Type instead.',
  'no-speech': 'I didn’t hear anything. Try again, or type instead.',
  network: 'Speech recognition could not connect. Try again, or type instead.',
};

function recognitionClass(): RecognitionClass | undefined {
  const found = window as unknown as {
    SpeechRecognition?: RecognitionClass;
    webkitSpeechRecognition?: RecognitionClass;
  };
  return found.SpeechRecognition ?? found.webkitSpeechRecognition;
}

/** Reply text as it should be read out. */
export function spoken(text: string): string {
  return text
    .replace(/\*\*/g, '')
    .replace(/₹\s?([\d,]+)/g, (_, amount: string) => `${amount.replace(/,/g, '')} rupees`)
    .trim();
}

export function useVoice(onPartial: (text: string) => void, onHeard: (heard: Heard) => void) {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const active = useRef<Recognition | null>(null);
  const callbacks = useRef({ onPartial, onHeard });
  useEffect(() => {
    callbacks.current = { onPartial, onHeard };
  });

  const stop = useCallback(() => {
    const current = active.current;
    active.current = null; // Anything it still reports is ignored.
    current?.abort();
    setListening(false);
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    setSpeaking(false);
  }, []);

  // Leaving the page must not leave the microphone on or the voice talking.
  useEffect(() => stop, [stop]);

  const listen = useCallback(() => {
    stop(); // Otherwise the microphone would pick up the reply being read out.
    const Recogniser = recognitionClass();
    if (!Recogniser) {
      setProblem(VOICE_UNSUPPORTED);
      return;
    }
    const recogniser = new Recogniser();
    recogniser.lang = 'en-IN';
    recogniser.interimResults = true;
    let heard: Heard | null = null;
    recogniser.onresult = ({ results }) => {
      if (active.current !== recogniser) return;
      const parts = Array.from(results);
      const text = parts
        .map((part) => part[0].transcript)
        .join('')
        .trim();
      callbacks.current.onPartial(text);
      if (text && parts.every((part) => part.isFinal))
        heard = { text, sure: parts.every((part) => part[0].confidence >= SURE) };
    };
    recogniser.onerror = ({ error }) => {
      if (active.current === recogniser)
        setProblem(PROBLEMS[error] ?? 'I couldn’t hear that. Try again, or type instead.');
    };
    recogniser.onend = () => {
      if (active.current !== recogniser) return;
      active.current = null;
      setListening(false);
      if (heard) callbacks.current.onHeard(heard);
    };
    active.current = recogniser;
    setProblem(null);
    try {
      recogniser.start();
      setListening(true);
    } catch {
      active.current = null;
      setProblem('The microphone could not start. Try again, or type instead.');
    }
  }, [stop]);

  const speak = useCallback((text: string) => {
    if (!('speechSynthesis' in window)) return;
    const speech = new SpeechSynthesisUtterance(spoken(text));
    speech.lang = 'en-IN';
    speech.onend = () => setSpeaking(false);
    speech.onerror = () => setSpeaking(false);
    window.speechSynthesis.cancel();
    setSpeaking(true);
    window.speechSynthesis.speak(speech);
  }, []);

  const voice: Voice = {
    supported: recognitionClass() !== undefined,
    listening,
    speaking,
    problem,
    listen,
    speak,
    stop,
  };
  return voice;
}
