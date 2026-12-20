import { describe, expect, it } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, screen } from "@testing-library/react";
import { LoginPage } from "../pages/LoginPage";

describe("LoginPage", () => {
  it("renders OAuth login options for Google and Microsoft Entra ID", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>
    );
    expect(screen.getByText("Nexus")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Continue with Google/i })).toHaveAttribute(
      "href",
      "/api/auth/login/google"
    );
    expect(screen.getByRole("link", { name: /Continue with Microsoft Entra ID/i })).toHaveAttribute(
      "href",
      "/api/auth/login/entra"
    );
  });
});
