import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "./AuthProvider";
import Login from "./Login";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const USER = {
  id: 1,
  email: "a@example.com",
  username: "alice",
  full_name: null,
  role: "user",
  created_at: "2026-01-01T00:00:00Z",
};

function setup(loginResponse: () => Response) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/auth/me") return Promise.resolve(json({ error: { code: "not_authenticated" } }, 401));
      if (url === "/api/auth/refresh") return Promise.resolve(json({ error: {} }, 401));
      if (url === "/api/auth/login") return Promise.resolve(loginResponse());
      return Promise.resolve(json({}));
    }),
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/app" element={<p>chat home</p>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  document.cookie = "clintra_csrf=tok; path=/";
});
afterEach(() => vi.unstubAllGlobals());

describe("Login", () => {
  it("shows generic error on 401", async () => {
    setup(() =>
      json({ error: { code: "invalid_credentials", message: "Wrong email/username or password." } }, 401),
    );
    await userEvent.type(await screen.findByLabelText(/email or username/i), "alice");
    await userEvent.type(screen.getByLabelText(/^password/i), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email/username or password.");
  });

  it("redirects to /app on success", async () => {
    setup(() => json(USER));
    await userEvent.type(await screen.findByLabelText(/email or username/i), "alice");
    await userEvent.type(screen.getByLabelText(/^password/i), "a-long-enough-password");
    await userEvent.click(screen.getByRole("button", { name: /log in/i }));
    await waitFor(() => expect(screen.getByText("chat home")).toBeInTheDocument());
  });
});
