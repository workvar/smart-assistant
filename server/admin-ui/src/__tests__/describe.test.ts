import type { AssistantEvent } from "../api/types";
import { groupEvents } from "../components/Timeline";
import { describeEvent } from "../lib/describe";

const ev = (id: number, kind: string, data: Record<string, unknown> = {}, turnId = "t1", topic = "turn"): AssistantEvent =>
  ({ id, ts: 1700000000 + id, topic, kind, deviceId: "pi", turnId, data });

describe("event descriptions", () => {
  it("explains rejections with the reason", () => {
    expect(describeEvent(ev(1, "wake_rejected", { reason: "phrase not heard", heard: "hello mara" })))
      .toBe('Ignored a false wake (phrase not heard: "hello mara")');
  });

  it("hides events the operator does not need", () => {
    expect(describeEvent(ev(1, "progress", {}, "", "training"))).toBeNull();
  });

  it("groups a turn under what the visitor said, newest first", () => {
    const groups = groupEvents([
      ev(1, "wake_detected", { score: 0.9 }),
      ev(2, "transcript", { text: "where is the library" }),
      ev(3, "turn_done"),
      ev(4, "wake_detected", { score: 0.8 }, "t2"),
    ]);
    expect(groups).toHaveLength(2);
    expect(groups[1].title).toBe('"where is the library"');
    expect(groups[1].items).toHaveLength(3);
  });
});
