import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest } from "@/lib/api-client";

describe("apiRequest error normalization", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("throws ApiError with backend detail on HTTP error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Session expired." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await expect(apiRequest("/api/auth/me")).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      message: "Session expired.",
    });
  });

  it("throws 503 ApiError when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("fetch failed"));

    try {
      await apiRequest("/api/health");
      expect.unreachable("Expected ApiError");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).status).toBe(503);
    }
  });
});
