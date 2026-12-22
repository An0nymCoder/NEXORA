import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { middleware } from "@/middleware";

describe("Private route protection middleware", () => {
  it("redirects unauthenticated /dashboard requests to /login", () => {
    const req = new NextRequest("http://localhost:3200/dashboard");
    const res = middleware(req);
    expect(res.status).toBe(307);
    expect(res.headers.get("location")).toBe("http://localhost:3200/login?next=%2Fdashboard");
  });

  it("redirects unauthenticated /profile, /organization, /departments, /agents, /audit, /awa, and /missions requests to /login", () => {
    for (const path of [
      "/profile",
      "/organization",
      "/departments/123",
      "/agents/456",
      "/audit",
      "/awa",
      "/awa/plans",
      "/missions",
      "/missions/789",
      "/supervision",
      "/collaboration",
      "/workflows",
      "/governance",
      "/skills",
    ]) {
      const req = new NextRequest(`http://localhost:3200${path}`);
      const res = middleware(req);
      expect(res.status).toBe(307);
      expect(res.headers.get("location")).toBe(
        `http://localhost:3200/login?next=${encodeURIComponent(path)}`,
      );
    }
  });

  it("allows authenticated /dashboard requests", () => {
    const req = new NextRequest("http://localhost:3200/dashboard", {
      headers: { cookie: `${SESSION_COOKIE_NAME}=sample-jwt-token` },
    });
    const res = middleware(req);
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
  });

  it("allows /login even when a cookie is present so SSR validates the session without looping", () => {
    const req = new NextRequest("http://localhost:3200/login", {
      headers: { cookie: `${SESSION_COOKIE_NAME}=sample-jwt-token` },
    });
    const res = middleware(req);
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
  });
});
