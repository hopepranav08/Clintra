import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { ICONS } from "./icons";
import { Icon } from "./Icon";
import { MASCOT_FRAMES } from "./Mascot";
import { ProgressBar } from "./ProgressBar";

describe("pixel kit", () => {
  it("Button renders and fires onClick", async () => {
    const onClick = vi.fn();
    render(
      <Button variant="sun" icon="send" onClick={onClick}>
        Ask
      </Button>,
    );
    const btn = screen.getByRole("button", { name: "Ask" });
    expect(btn).toHaveClass("px-btn", "sun");
    await userEvent.click(btn);
    expect(onClick).toHaveBeenCalledOnce();
  });

  it("Button shows busy state and blocks clicks", async () => {
    const onClick = vi.fn();
    render(
      <Button busy onClick={onClick}>
        Save
      </Button>,
    );
    const btn = screen.getByRole("button", { name: /save/i });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
  });

  it("every icon is a 12x12 grid", () => {
    for (const [name, rows] of Object.entries(ICONS)) {
      expect(rows, name).toHaveLength(12);
      for (const row of rows) expect(row, name).toMatch(/^[.#]{12}$/);
    }
  });

  it("Icon is decorative unless labelled", () => {
    const { container } = render(<Icon name="flask" />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    render(<Icon name="flask" label="Clintra" />);
    expect(screen.getByRole("img", { name: "Clintra" })).toBeInTheDocument();
  });

  it("mascot frames are 16x16", () => {
    for (const [state, rows] of Object.entries(MASCOT_FRAMES)) {
      expect(rows, state).toHaveLength(16);
      for (const row of rows) expect(row, state).toHaveLength(16);
    }
  });

  it("ProgressBar fills segments by stage", () => {
    const { container } = render(<ProgressBar stage="ranking" />);
    const on = container.querySelectorAll("i.on").length;
    expect(on).toBeGreaterThan(2);
    expect(on).toBeLessThan(8);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow");
  });
});
