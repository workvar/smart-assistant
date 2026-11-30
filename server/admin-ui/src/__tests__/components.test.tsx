import { fireEvent, render, screen } from "@testing-library/react";
import { SettingField } from "../components/SettingField";
import { levelToUnit, StateOrb } from "../components/StateOrb";
import { Pipeline } from "../components/Pipeline";
import { Verdict } from "../components/wake/Verdict";
import type { Sample } from "../api/types";

const sample = (over: Partial<Sample>): Sample => ({
  id: "a", kind: "positive", source: "device", accepted: true, durationS: 1.2, createdAt: 0,
  reasons: [], warnings: [], transcript: "hello smart assistant", url: "/media/samples/a.wav", ...over,
});

describe("components", () => {
  it("maps mic level to the orb halo", () => {
    expect(levelToUnit(-100)).toBe(0);
    expect(levelToUnit(-10)).toBe(1);
    render(<StateOrb state="listening" levelDb={-40} />);
    expect(screen.getByRole("img")).toHaveAccessibleName("Device is listening");
  });

  it("marks the current pipeline step", () => {
    render(<Pipeline state="thinking" />);
    expect(screen.getByText("Thinking")).toHaveAttribute("aria-current", "step");
  });

  it("says clearly when a sample was taken", () => {
    render(<Verdict sample={sample({})} />);
    expect(screen.getByRole("status")).toHaveTextContent("Sample taken");
  });

  it("says why a sample was not taken", () => {
    render(<Verdict sample={sample({ accepted: false, reasons: ["too quiet; speak up or move closer"] })} />);
    expect(screen.getByRole("status")).toHaveTextContent("Sample not taken");
    expect(screen.getByText(/too quiet/)).toBeInTheDocument();
  });

  it("renders numeric settings as sliders and reports changes", () => {
    const onChange = vi.fn();
    render(
      <SettingField
        field={{ key: "threshold", type: "float", label: "Detection threshold", help: "", min: 0.05, max: 0.99, options: null }}
        value={0.5}
        onChange={onChange}
      />,
    );
    fireEvent.change(screen.getByLabelText(/Detection threshold/), { target: { value: "0.7" } });
    expect(onChange).toHaveBeenCalledWith(0.7);
  });

  it("renders option settings as a select", () => {
    const onChange = vi.fn();
    render(
      <SettingField
        field={{ key: "denoiser", type: "str", label: "Noise reduction", help: "", min: null, max: null, options: ["none", "spectral"] }}
        value="spectral"
        onChange={onChange}
      />,
    );
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "none" } });
    expect(onChange).toHaveBeenCalledWith("none");
  });
});
