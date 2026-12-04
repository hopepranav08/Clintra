import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("renders cite chips", async () => {
    const onCite = vi.fn();
    render(<Markdown text={"Metformin activates AMPK [1] and mTOR [2, 3]."} onCite={onCite} />);
    const chips = screen.getAllByRole("button", { name: /source \d/i });
    expect(chips.map((c) => c.textContent)).toEqual(["1", "2", "3"]);
    await userEvent.click(chips[1]);
    expect(onCite).toHaveBeenCalledWith(2);
  });

  it("leaves markdown links alone", () => {
    render(<Markdown text={"See [the paper](https://pubmed.ncbi.nlm.nih.gov/1/)."} />);
    const link = screen.getByRole("link", { name: "the paper" });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("strips raw html", () => {
    const { container } = render(<Markdown text={'<script>alert(1)</script><b>bold</b> <img src=x onerror="alert(1)">'} />);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
  });

  it("blocks javascript: links", () => {
    const { container } = render(<Markdown text={"[click](javascript:alert(1))"} />);
    const a = container.querySelector("a");
    expect(a?.getAttribute("href") ?? "").not.toMatch(/javascript/i);
  });
});
