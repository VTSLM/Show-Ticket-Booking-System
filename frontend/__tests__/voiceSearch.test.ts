// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import {
  cleanTranscript,
  getSpeechRecognition,
  useVoiceSearch,
  voiceErrorMessage,
} from "@/lib/voiceSearch";

class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = "";
  interimResults = true;
  maxAlternatives = 5;
  started = false;
  onstart: (() => void) | null = null;
  onend: (() => void) | null = null;
  onerror: ((e: any) => void) | null = null;
  onresult: ((e: any) => void) | null = null;
  constructor() {
    FakeRecognition.last = this;
  }
  start() {
    this.started = true;
    this.onstart?.();
  }
  stop() {
    this.started = false;
    this.onend?.();
  }
  abort() {
    this.started = false;
  }
  say(text: string) {
    this.onresult?.({ results: [[{ transcript: text }]] });
  }
}

beforeEach(() => {
  FakeRecognition.last = null;
});

afterEach(() => {
  cleanup();
  delete (window as any).SpeechRecognition;
  delete (window as any).webkitSpeechRecognition;
});

describe("cleanTranscript", () => {
  it("trims, collapses spaces and drops the trailing full stop", () => {
    expect(cleanTranscript("  Spider-Man   near me. ")).toBe("Spider-Man near me");
    expect(cleanTranscript("Hindi movies?")).toBe("Hindi movies");
    expect(cleanTranscript("")).toBe("");
  });
});

describe("voiceErrorMessage", () => {
  it("explains each kind of problem", () => {
    expect(voiceErrorMessage("not-allowed")).toMatch(/permission/i);
    expect(voiceErrorMessage("service-not-allowed")).toMatch(/permission/i);
    expect(voiceErrorMessage("no-speech")).toMatch(/didn't hear/i);
    expect(voiceErrorMessage("audio-capture")).toMatch(/microphone/i);
    expect(voiceErrorMessage("network")).toMatch(/internet/i);
    expect(voiceErrorMessage("something-else")).toMatch(/didn't work/i);
  });

  it("stays silent when the user stopped it themselves", () => {
    expect(voiceErrorMessage("aborted")).toBeNull();
  });
});

describe("getSpeechRecognition", () => {
  it("is null in a browser without speech recognition", () => {
    expect(getSpeechRecognition()).toBeNull();
  });

  it("finds the standard and the webkit-prefixed version", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    expect(getSpeechRecognition()).toBe(FakeRecognition);
    (window as any).SpeechRecognition = class Standard {};
    expect(getSpeechRecognition()).toBe((window as any).SpeechRecognition);
  });
});

describe("useVoiceSearch", () => {
  it("reports that voice search is not supported", () => {
    const { result } = renderHook(() => useVoiceSearch({ onResult: vi.fn() }));
    expect(result.current.supported).toBe(false);
    act(() => result.current.toggle()); // does nothing, does not throw
    expect(FakeRecognition.last).toBeNull();
  });

  it("listens, hands over the cleaned text, and stops listening", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    const onResult = vi.fn();
    const { result } = renderHook(() => useVoiceSearch({ onResult }));
    expect(result.current.supported).toBe(true);

    act(() => result.current.toggle());
    expect(result.current.listening).toBe(true);
    expect(FakeRecognition.last?.lang).toBe("en-IN");
    expect(FakeRecognition.last?.interimResults).toBe(false);

    act(() => FakeRecognition.last!.say("Avengers in Ahmedabad."));
    expect(onResult).toHaveBeenCalledWith("Avengers in Ahmedabad");

    act(() => FakeRecognition.last!.stop());
    expect(result.current.listening).toBe(false);
  });

  it("tapping the mic again stops it", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    const { result } = renderHook(() => useVoiceSearch({ onResult: vi.fn() }));
    act(() => result.current.toggle());
    expect(result.current.listening).toBe(true);
    act(() => result.current.toggle());
    expect(result.current.listening).toBe(false);
  });

  it("ignores an empty result", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    const onResult = vi.fn();
    const { result } = renderHook(() => useVoiceSearch({ onResult }));
    act(() => result.current.toggle());
    act(() => FakeRecognition.last!.say("   "));
    expect(onResult).not.toHaveBeenCalled();
  });

  it("passes errors on as readable messages", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    const onError = vi.fn();
    const { result } = renderHook(() => useVoiceSearch({ onResult: vi.fn(), onError }));
    act(() => result.current.toggle());
    act(() => FakeRecognition.last!.onerror?.({ error: "not-allowed" }));
    expect(onError).toHaveBeenCalledWith(expect.stringMatching(/permission/i));
    act(() => FakeRecognition.last!.onerror?.({ error: "aborted" }));
    expect(onError).toHaveBeenCalledTimes(1);
  });

  it("uses a language the caller asks for", () => {
    (window as any).webkitSpeechRecognition = FakeRecognition;
    const { result } = renderHook(() => useVoiceSearch({ onResult: vi.fn(), lang: "hi-IN" }));
    act(() => result.current.toggle());
    expect(FakeRecognition.last?.lang).toBe("hi-IN");
  });
});
