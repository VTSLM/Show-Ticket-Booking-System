"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** The browser's speech recogniser (Chrome, Edge and Safari have it; Firefox does not). */
export function getSpeechRecognition(): any | null {
  if (typeof window === "undefined") return null;
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

/** "Spider-Man near me." -> "Spider-Man near me": spoken text comes back with a full stop. */
export function cleanTranscript(text: string): string {
  return (text || "").replace(/\s+/g, " ").trim().replace(/[.?!,;:\s]+$/, "");
}

/** A short message the user can act on, for each kind of recogniser error. */
export function voiceErrorMessage(code: string): string | null {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was denied. Allow it in your browser, or type your search.";
    case "no-speech":
      return "We didn't hear anything. Tap the mic and try again.";
    case "audio-capture":
      return "No microphone was found on this device.";
    case "network":
      return "Voice search needs an internet connection. Please try again.";
    case "aborted":
      return null; // the user stopped it themselves
    default:
      return "Voice search didn't work. Please try again or type your search.";
  }
}

interface Options {
  onResult: (text: string) => void;
  onError?: (message: string) => void;
  lang?: string;
}

/**
 * Voice input for a search box.
 *   const voice = useVoiceSearch({ onResult: (text) => search(text) });
 *   voice.supported  -> show the mic button only when true
 *   voice.listening  -> the mic is open right now
 *   voice.toggle()   -> start, or stop if already listening
 */
export function useVoiceSearch({ onResult, onError, lang = "en-IN" }: Options) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const recognition = useRef<any>(null);
  // always call the latest callbacks without restarting the recogniser
  const handlers = useRef({ onResult, onError });
  handlers.current = { onResult, onError };

  useEffect(() => {
    setSupported(getSpeechRecognition() !== null);
    return () => recognition.current?.abort?.();
  }, []);

  const stop = useCallback(() => recognition.current?.stop?.(), []);

  const start = useCallback(() => {
    const Recognition = getSpeechRecognition();
    if (!Recognition) return;

    const rec = new Recognition();
    rec.lang = lang;
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onstart = () => setListening(true);
    rec.onend = () => {
      setListening(false);
      recognition.current = null;
    };
    rec.onerror = (e: any) => {
      const message = voiceErrorMessage(e?.error);
      if (message) handlers.current.onError?.(message);
    };
    rec.onresult = (e: any) => {
      const text = cleanTranscript(e?.results?.[0]?.[0]?.transcript ?? "");
      if (text) handlers.current.onResult(text);
    };

    recognition.current = rec;
    try {
      rec.start();
    } catch {
      // start() throws if a session is already running
      recognition.current = null;
      setListening(false);
    }
  }, [lang]);

  const toggle = useCallback(() => (recognition.current ? stop() : start()), [start, stop]);

  return { supported, listening, toggle };
}
