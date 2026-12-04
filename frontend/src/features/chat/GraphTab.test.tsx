import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GraphTab } from "./GraphTab";

const GRAPH = {
  nodes: [
    { id: "Chemical:D008687", label: "Metformin", type: "Chemical", count: 3, pmids: ["1", "2", "3"] },
    { id: "Disease:D015179", label: "Colorectal Neoplasms", type: "Disease", count: 2, pmids: ["1", "2"] },
    { id: "Gene:5562", label: "PRKAA1", type: "Gene", count: 1, pmids: ["3"] },
  ],
  edges: [
    { source: "Chemical:D008687", target: "Disease:D015179", weight: 2, pmids: ["1", "2"] },
    { source: "Chemical:D008687", target: "Gene:5562", weight: 1, pmids: ["3"] },
  ],
};

afterEach(() => vi.unstubAllGlobals());

describe("GraphTab", () => {
  it("renders nodes and legend from API data", async () => {
    const fetchFn = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(GRAPH), { headers: { "Content-Type": "application/json" } })),
    );
    vi.stubGlobal("fetch", fetchFn);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <GraphTab pmids={["3", "1", "2"]} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Metformin")).toBeInTheDocument();
    const legend = screen.getByRole("list", { name: /legend/i });
    expect(legend).toHaveTextContent("Chemical");
    expect(legend).toHaveTextContent("Disease");
    expect(legend).toHaveTextContent("Gene");
    expect(String((fetchFn.mock.calls[0] as unknown[])[0])).toContain("pmids=1%2C2%2C3");

    await userEvent.click(screen.getByRole("button", { name: /table/i }));
    expect(screen.getByRole("table")).toHaveTextContent("Colorectal Neoplasms");
  });

  it("explains when there are no papers", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <GraphTab pmids={[]} />
      </QueryClientProvider>,
    );
    expect(screen.getByText(/no papers/i)).toBeInTheDocument();
  });
});
