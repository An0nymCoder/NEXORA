import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "@/components/LoginForm";

const pushMock = vi.fn();
const refreshMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    refresh: refreshMock,
  }),
}));

describe("LoginForm", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    pushMock.mockReset();
    refreshMock.mockReset();
  });

  it("renders email/password inputs and validates empty fields", async () => {
    render(<LoginForm />);

    expect(screen.getByLabelText(/email ceo/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/mot de passe/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /accéder à nexora/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/email valide/i);
  });

  it("displays backend authentication error when login fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Invalid email or password." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<LoginForm />);

    fireEvent.change(screen.getByLabelText(/email ceo/i), {
      target: { value: "ceo@nexora.dev" },
    });
    fireEvent.change(screen.getByLabelText(/mot de passe/i), {
      target: { value: "wrong-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: /accéder à nexora/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    expect(pushMock).not.toHaveBeenCalled();
  });

  it("redirects to dashboard on successful login", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ user: { email: "ceo@nexora.dev", role: "ceo" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<LoginForm nextPath="/dashboard" />);

    fireEvent.change(screen.getByLabelText(/email ceo/i), {
      target: { value: "ceo@nexora.dev" },
    });
    fireEvent.change(screen.getByLabelText(/mot de passe/i), {
      target: { value: "ValidPassword123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /accéder à nexora/i }));

    await waitFor(() => {
      expect(pushMock).toHaveBeenCalledWith("/dashboard");
      expect(refreshMock).toHaveBeenCalled();
    });
  });
});
