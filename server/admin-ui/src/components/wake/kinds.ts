import type { SampleKind } from "../../api/types";

export const KIND_COPY: Record<SampleKind, { title: string; prompt: (phrase: string) => string; help: string }> = {
  positive: {
    title: "The wake phrase",
    prompt: (p) => `Say "${p}"`,
    help: "Say it naturally, once per take. Different people, distances and moods help the most.",
  },
  negative: {
    title: "Other speech",
    prompt: () => "Say something that is not the wake phrase",
    help: "Ordinary sentences, names that sound similar, or just the first word on its own.",
  },
  background: {
    title: "Room sound",
    prompt: () => "Stay quiet and let the room be itself",
    help: "Ten seconds of the room as it normally is: fans, chatter, traffic. Used to make training realistic.",
  },
};

export const KINDS: SampleKind[] = ["positive", "negative", "background"];
