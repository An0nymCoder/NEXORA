import http from "node:http";

const PORT = Number(process.env.MOCK_API_PORT || 8199);

const ORG_ID = "11111111-1111-1111-1111-111111111111";
const USER_CEO_ID = "22222222-2222-2222-2222-222222222222";
const DEPT_ID = "33333333-3333-3333-3333-333333333333";
const AGENT_AWA_ID = "44444444-4444-4444-4444-444444444444";
const AGENT_MOUSSA_ID = "55555555-5555-5555-5555-555555555555";
const CONV_ID = "66666666-6666-6666-6666-666666666666";
const DRAFT_ID = "77777777-7777-7777-7777-777777777777";
const MISSION_ID = "88888888-8888-8888-8888-888888888888";
const ORCH_ID = "99999999-9999-9999-9999-999999999999";
const WF_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const GOV_REQ_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";

let draftStatus = "proposed";
let missionStatus = "approved";
let govStatus = "PENDING";
let isViewerMode = false;

function json(res, status, data) {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(JSON.stringify(data));
}

function readBody(req) {
  return new Promise((resolve) => {
    let raw = "";
    req.on("data", (c) => (raw += c));
    req.on("end", () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch {
        resolve({});
      }
    });
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", `http://127.0.0.1:${PORT}`);
  const path = url.pathname;
  const method = req.method || "GET";

  if (path === "/api/v1/health") {
    return json(res, 200, {
      status: "healthy",
      service: "NEXORA",
      environment: "local",
      dependencies: {
        postgresql: { status: "up", latency_ms: 2, detail: null },
        redis: { status: "up", latency_ms: 1, detail: null },
        outbox_worker: {
          status: "up",
          latency_ms: 0.5,
          detail: "pending=0,failed=0,alive=true",
        },
      },
    });
  }

  if (path === "/api/v1/auth/login" && method === "POST") {
    const body = await readBody(req);
    if (body.password === "wrong-password") {
      return json(res, 401, { detail: "Identifiants invalides." });
    }
    isViewerMode = String(body.email || "").includes("viewer");
    return json(res, 200, {
      access_token: isViewerMode ? "mock-viewer-token" : "mock-ceo-token",
      token_type: "bearer",
      expires_in: 3600,
      user: {
        id: USER_CEO_ID,
        email: isViewerMode ? "viewer@nexora.dev" : "ceo@nexora.dev",
        full_name: isViewerMode ? "Observateur" : "CEO NEXORA",
        role: isViewerMode ? "viewer" : "ceo",
        is_active: true,
      },
    });
  }

  if (path === "/api/v1/auth/me") {
    const auth = req.headers.authorization || "";
    if (!auth.includes("mock-")) {
      return json(res, 401, { detail: "Non authentifié." });
    }
    const viewer = auth.includes("viewer") || isViewerMode;
    return json(res, 200, {
      user: {
        id: USER_CEO_ID,
        email: viewer ? "viewer@nexora.dev" : "ceo@nexora.dev",
        full_name: viewer ? "Observateur" : "CEO NEXORA",
        role: viewer ? "viewer" : "ceo",
        is_active: true,
      },
    });
  }

  if (path === "/api/v1/auth/logout") {
    return json(res, 200, { ok: true });
  }

  if (path === "/api/v1/organization/overview") {
    const awaAgent = {
      id: AGENT_AWA_ID,
      slug: "awa",
      display_name: "Awa",
      role_title: "Assistante centrale",
      department_id: DEPT_ID,
      department_slug: "management",
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      status: "ready",
      mission: "Coordination centrale CEO",
    };
    return json(res, 200, {
      organization: { id: ORG_ID, name: "NEXORA", slug: "nexora", vision: "Test org" },
      departments: [
        {
          id: DEPT_ID,
          name: "Direction",
          slug: "management",
          description: "Direction transversale",
          is_operational: false,
          agents: [awaAgent],
        },
      ],
      phase_1_leads: [awaAgent],
      phase_2_specialists: [],
      phase_2_specialists_count: 18,
      phase_2_enabled_count: 0,
    });
  }

  if (path === "/api/v1/departments") {
    return json(res, 200, [
      {
        id: DEPT_ID,
        slug: "development",
        name: "Développement",
        mission: "Architecture et qualité logicielle",
        color_hex: "#38bdf8",
        is_operational: true,
        lead_slug: "moussa",
        lead_name: "Moussa",
        active_agents_count: 1,
        planned_agents_count: 4,
      },
    ]);
  }

  if (path === "/api/v1/agents") {
    return json(res, 200, [
      {
        id: AGENT_AWA_ID,
        slug: "awa",
        display_name: "Awa",
        role_title: "Secrétaire Générale · Chief of Staff IA",
        department_id: DEPT_ID,
        department_slug: "management",
        department_name: "Direction",
        department_color: "#4fd1ff",
        department_is_operational: false,
        phase: 1,
        is_lead: true,
        is_enabled: true,
        is_executable: false,
        status: "configured",
        mission: "Coordination centrale CEO",
        responsibilities: [],
        exclusions: [],
        governance_rules: {},
        ai_routing: {},
        reports_to_slug: "ceo",
      },
      {
        id: AGENT_MOUSSA_ID,
        slug: "moussa",
        display_name: "Moussa",
        role_title: "CTO · Development Lead",
        department_id: DEPT_ID,
        department_slug: "development",
        department_name: "Développement",
        department_color: "#38bdf8",
        department_is_operational: true,
        phase: 1,
        is_lead: true,
        is_enabled: true,
        is_executable: false,
        status: "configured",
        mission: "Architecture et qualité logicielle",
        responsibilities: [],
        exclusions: [],
        governance_rules: {},
        ai_routing: {},
        reports_to_slug: "awa",
      },
    ]);
  }

  if (path === "/api/v1/runtime/status") {
    return json(res, 200, {
      configured_binary_path: "/usr/local/libexec/agy/agy",
      binary_present: true,
      runtime_enabled: false,
      required_tool_permission: "strict",
      max_concurrent_sessions: 2,
      default_timeout_seconds: 60,
      workspaces_root: "/tmp/nexora_ws",
      sandbox_mode: "docker",
      docker_image: "nexora-runtime-sandbox:local",
      sandbox_network_mode: "none",
      docker_available: true,
      sandbox_image_present: true,
      seccomp_profile_present: true,
      cgroup_v2_available: true,
      lot_1_agents: ["awa", "moussa", "software-analyst", "software-developer", "qa-engineer"],
    });
  }

  if (path === "/api/v1/execution/storage/status") {
    return json(res, 200, {
      backend: "local_rclone",
      local_root: "/home/an0nymcoder/Documents/NexoraDoc",
      local_root_exists: true,
      local_root_writable: true,
      rclone_available: true,
      rclone_sync_enabled: true,
      rclone_remote_name: "gdrive",
      rclone_remote: "gdrive:Documents/NexoraDoc",
      max_file_bytes: 26214400,
      api_upload_max_bytes: 1048576,
      sync_mode: "copyto_non_destructive",
    });
  }

  if (path === "/api/v1/awa/llm/status") {
    return json(res, 200, {
      provider: "antigravity",
      model: "gemini-4-hydrogen-low",
      effort: "low",
      planning_llm_enabled: false,
      ollama_planning_enabled: false,
      mission_runtime_enabled: false,
      retry_attempts: 1,
      timeout_seconds: 60,
      max_conversation_turns: 12,
      monthly_budget_usd: 0,
      monthly_token_limit: 50000,
      budget_protection: "tokens",
      allow_client_override: false,
      monthly_usage: {
        input_tokens: 0,
        output_tokens: 0,
        thinking_tokens: 0,
        cache_read_tokens: 0,
        total_tokens: 0,
        calls_count: 0,
        estimated_cost_usd: null,
        cost_status: "no_usage",
      },
      available_providers: ["antigravity", "ollama"],
    });
  }

  if (path === "/api/v1/conversations") {
    return json(res, 200, [
      {
        id: CONV_ID,
        title: "Plan Phase 6 E2E",
        status: "active",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
    ]);
  }

  if (path === `/api/v1/conversations/${CONV_ID}`) {
    return json(res, 200, {
      conversation: {
        id: CONV_ID,
        title: "Plan Phase 6 E2E",
        status: "active",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      messages: [
        {
          id: "msg-1",
          role: "assistant",
          sender_type: "agent",
          content: "Plan simulé prêt pour validation CEO.",
          structured_payload: {},
          created_at: new Date().toISOString(),
        },
      ],
      missions: [],
    });
  }

  if (path === "/api/v1/awa/conversations") {
    if (method === "POST") {
      return json(res, 201, {
        id: CONV_ID,
        title: "Plan Phase 6 E2E",
        status: "active",
        messages: [],
        created_at: new Date().toISOString(),
      });
    }
    return json(res, 200, [
      {
        id: CONV_ID,
        title: "Plan Phase 6 E2E",
        status: "active",
        context_summary: "",
        analysis_state: "idle",
        identified_objectives: [],
        identified_constraints: [],
        missing_information: [],
        planning_context: {},
        message_count: 1,
        drafts_count: 1,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
    ]);
  }

  if (path === `/api/v1/awa/conversations/${CONV_ID}`) {
    return json(res, 200, {
      id: CONV_ID,
      title: "Plan Phase 6 E2E",
      status: "active",
      messages: [
        {
          id: "msg-1",
          role: "assistant",
          content: "Plan simulé prêt pour validation CEO.",
          created_at: new Date().toISOString(),
        },
      ],
      drafts: [
        {
          id: DRAFT_ID,
          title: "Audit sécurité automatisé",
          objective: "Préparer les missions sans exécution réelle",
          status: draftStatus,
          priority: "high",
          selected_lead_slug: "moussa",
          selected_skills: [],
          subtasks: [],
          created_at: new Date().toISOString(),
        },
      ],
    });
  }

  if (path === "/api/v1/awa/drafts") {
    return json(res, 200, {
      items: [
        {
          id: DRAFT_ID,
          conversation_id: CONV_ID,
          title: "Audit sécurité automatisé",
          objective: "Préparer les missions sans exécution réelle",
          status: draftStatus,
          priority: "high",
          selected_lead_slug: "moussa",
          selected_skills: [],
          subtasks: [],
          created_at: new Date().toISOString(),
        },
      ],
      total: 1,
      counts_by_status: {
        planned: 0,
        approved: 1,
        running: 0,
        completed: 0,
        blocked: 0,
        failed: 0,
        cancelled: 0,
      },
    });
  }

  if (path === `/api/v1/awa/drafts/${DRAFT_ID}/approve` && method === "POST") {
    if (isViewerMode) {
      return json(res, 403, { detail: "Permission required: awa:approve." });
    }
    draftStatus = "approved";
    return json(res, 200, {
      draft_id: DRAFT_ID,
      status: "approved",
      created_missions: [{ id: MISSION_ID, title: "Audit sécurité automatisé" }],
    });
  }

  if (path === "/api/v1/missions") {
    return json(res, 200, {
      items: [
        {
          id: MISSION_ID,
          title: "Audit sécurité automatisé",
          objective: "Préparer sans lancer d'agent réel",
          status: missionStatus,
          priority: "high",
          department_id: DEPT_ID,
          assigned_agent_id: AGENT_MOUSSA_ID,
          created_at: new Date().toISOString(),
        },
      ],
      total: 1,
      counts_by_status: {
        planned: 0,
        approved: 1,
        running: 0,
        completed: 0,
        blocked: 0,
        failed: 0,
        cancelled: 0,
      },
    });
  }

  if (path === "/api/v1/supervision/overview") {
    return json(res, 200, {
      organization_id: ORG_ID,
      missions_total: 1,
      missions_by_status: { approved: 1 },
      missions_preparing: 0,
      missions_awaiting_validation: 0,
      missions_blocked: 0,
      missions_ready_for_execution: 1,
      orchestrations_total: 1,
      orchestrations_by_status: { READY: 1 },
      workflows_total: 1,
      workflows_by_status: { READY: 1 },
      active_assignments: 1,
      enabled_leads: 5,
      disabled_specialists: 18,
      pending_collaborations: 0,
      pending_governance_requests: govStatus === "PENDING" ? 1 : 0,
      phase6_execution_locked: true,
      missions_awaiting_execution_auth: 1,
      runtime_sessions_active: 0,
      outbox_pending_count: 0,
      outbox_failed_count: 0,
      budget_spent_usd: 0,
      budget_limit_usd: 0,
      recent_events: [
        {
          id: "evt-1",
          sequence_id: 1,
          type: "orchestration.created",
          aggregate_type: "orchestration",
          aggregate_id: ORCH_ID,
          organization_id: ORG_ID,
          actor_id: USER_CEO_ID,
          correlation_id: "e2e",
          payload: { mission_id: MISSION_ID },
          created_at: new Date().toISOString(),
        },
      ],
      counts_by_status_meta: {},
    });
  }

  if (path === "/api/v1/supervision/agents") {
    return json(res, 200, {
      active_leads: [
        {
          id: AGENT_AWA_ID,
          slug: "awa",
          display_name: "Awa",
          role_title: "Secrétaire Générale · Chief of Staff IA",
          department_id: DEPT_ID,
          department_slug: "management",
          department_name: "Direction",
          is_lead: true,
          is_enabled: true,
          phase: 1,
          declared_availability: "configured",
          responsibilities: ["Coordination centrale CEO"],
          assigned_missions_count: 1,
          active_assignments_count: 0,
          pending_incoming_requests: 0,
          unread_messages_count: 0,
          recent_activity: [],
        },
        {
          id: AGENT_MOUSSA_ID,
          slug: "moussa",
          display_name: "Moussa",
          role_title: "CTO · Development Lead",
          department_id: DEPT_ID,
          department_slug: "development",
          department_name: "Développement",
          is_lead: true,
          is_enabled: true,
          phase: 1,
          declared_availability: "configured",
          responsibilities: ["Architecture et qualité logicielle"],
          assigned_missions_count: 1,
          active_assignments_count: 1,
          pending_incoming_requests: 0,
          unread_messages_count: 0,
          recent_activity: [],
        },
      ],
      disabled_specialists_count: 18,
      disabled_specialists_enabled_count: 0,
      note: "18 spécialistes désactivés.",
    });
  }

  if (path === "/api/v1/orchestrations") {
    return json(res, 200, {
      items: [
        {
          id: ORCH_ID,
          mission_id: MISSION_ID,
          organization_id: ORG_ID,
          strategy: "dependency_wave",
          status: "READY",
          wave_count: 1,
          task_count: 1,
          created_at: new Date().toISOString(),
        },
      ],
      total: 1,
      counts_by_status: {
        planned: 0,
        approved: 1,
        running: 0,
        completed: 0,
        blocked: 0,
        failed: 0,
        cancelled: 0,
      },
    });
  }

  if (path === `/api/v1/orchestrations/${ORCH_ID}`) {
    return json(res, 200, {
      id: ORCH_ID,
      mission_id: MISSION_ID,
      organization_id: ORG_ID,
      strategy: "dependency_wave",
      status: "READY",
      wave_count: 1,
      task_count: 1,
      tasks: [
        {
          id: "task-1",
          mission_id: MISSION_ID,
          title: "Audit sécurité automatisé",
          wave: 1,
          status: "READY",
          assigned_agent_slug: "moussa",
          dependency_ids: [],
        },
      ],
    });
  }

  if (path === "/api/v1/assignments") {
    return json(res, 200, { items: [], total: 0 });
  }

  if (path === "/api/v1/governance/requests") {
    return json(res, 200, {
      items: [
        {
          id: GOV_REQ_ID,
          organization_id: ORG_ID,
          mission_id: MISSION_ID,
          request_type: "collaboration_approval",
          status: govStatus,
          reason: "Validation CEO requise avant préparation",
          payload: { scope: "Préparation sécurisée de la mission" },
          created_at: new Date().toISOString(),
        },
      ],
      total: 1,
      counts_by_status: {
        planned: 0,
        approved: 1,
        running: 0,
        completed: 0,
        blocked: 0,
        failed: 0,
        cancelled: 0,
      },
    });
  }

  if (path === `/api/v1/governance/requests/${GOV_REQ_ID}/decision` && method === "POST") {
    if (isViewerMode) {
      return json(res, 403, { detail: "Permission required: governance:approve." });
    }
    const body = await readBody(req);
    govStatus = body.decision === "APPROVE" ? "APPROVED" : "REJECTED";
    return json(res, 200, {
      id: GOV_REQ_ID,
      status: govStatus,
    });
  }

  if (path === `/api/v1/governance/missions/${MISSION_ID}/cancel` && method === "POST") {
    missionStatus = "cancelled";
    return json(res, 200, { mission_id: MISSION_ID, status: "cancelled" });
  }

  if (path === "/api/v1/collaborations") {
    return json(res, 200, { items: [], total: 0 });
  }

  if (path === "/api/v1/messages") {
    return json(res, 200, { items: [], total: 0 });
  }

  if (path === "/api/v1/messages/conversations") {
    return json(res, 200, { items: [], total: 0 });
  }

  if (path === "/api/v1/workflows") {
    return json(res, 200, {
      items: [
        {
          id: WF_ID,
          mission_id: MISSION_ID,
          orchestration_id: ORCH_ID,
          status: "READY",
          current_wave: 1,
          created_at: new Date().toISOString(),
        },
      ],
      total: 1,
      counts_by_status: {
        planned: 0,
        approved: 1,
        running: 0,
        completed: 0,
        blocked: 0,
        failed: 0,
        cancelled: 0,
      },
    });
  }

  if (path === `/api/v1/workflows/${WF_ID}`) {
    return json(res, 200, {
      id: WF_ID,
      mission_id: MISSION_ID,
      orchestration_id: ORCH_ID,
      status: "READY",
      current_wave: 1,
      steps: [],
      transitions: [],
    });
  }

  if (path === "/api/v1/virtual-office/overview") {
    const awaRep = {
      id: AGENT_AWA_ID,
      slug: "awa",
      display_name: "Awa",
      role_title: "Assistante centrale",
      description: "Coordination centrale CEO",
      department_id: DEPT_ID,
      department_slug: "management",
      department_name: "Direction",
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      backend_status: "ready",
      declared_availability: "available",
      visual_state: "AVAILABLE",
      state_reason: "Agent actif prêt (statut backend: ready).",
      assigned_room_id: "awa-office",
      skills: ["planning"],
      permissions: ["mission:coordinate"],
      current_mission_id: null,
      current_mission_title: null,
      current_mission_status: null,
      active_assignments: 0,
      pending_collaborations: 0,
      recent_history: [],
    };
    const moussaRep = {
      id: AGENT_MOUSSA_ID,
      slug: "moussa",
      display_name: "Moussa",
      role_title: "Lead Technique",
      description: "Architecture et qualité logicielle",
      department_id: DEPT_ID,
      department_slug: "development",
      department_name: "Développement",
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      backend_status: "ready",
      declared_availability: "available",
      visual_state: "WAITING",
      state_reason: "Mission en attente d'autorisation d'exécution.",
      assigned_room_id: "dept-development",
      skills: ["code-review"],
      permissions: ["mission:coordinate"],
      current_mission_id: MISSION_ID,
      current_mission_title: "Audit sécurité automatisé",
      current_mission_status: "awaiting_execution_auth",
      active_assignments: 1,
      pending_collaborations: 0,
      recent_history: [],
    };
    return json(res, 200, {
      organization: { id: ORG_ID, name: "NEXORA", slug: "nexora", vision: "Virtual HQ" },
      phase6_execution_locked: true,
      runtime_enabled: false,
      planning_enabled: false,
      skills_script_execution_enabled: false,
      spaces: [
        {
          id: "operations-center",
          name: "Operations Center",
          floor: 0,
          room_type: "operations_center",
          position: { x: -7, y: 0, z: -4 },
          size: { w: 7.5, h: 3.2, d: 6.5 },
          accent_color: "#22d3ee",
          description: "Centre de supervision temps réel",
          sub_spaces: [],
        },
        {
          id: "collaboration-hub",
          name: "Collaboration Hub",
          floor: 0,
          room_type: "collaboration_hub",
          position: { x: 1.5, y: 0, z: -4 },
          size: { w: 7.5, h: 3.2, d: 6.5 },
          accent_color: "#8b7cf6",
          description: "Espace transversal de collaboration",
          sub_spaces: [],
        },
        {
          id: "salle-strategie",
          name: "Salle Stratégie",
          floor: 0,
          room_type: "meeting_room",
          position: { x: -6, y: 0, z: 4.5 },
          size: { w: 4.5, h: 3, d: 4.5 },
          accent_color: "#f59e0b",
          description: "Salle de réunion stratégique",
          sub_spaces: [],
        },
        {
          id: "ceo-office",
          name: "CEO Office",
          floor: 1,
          room_type: "ceo_office",
          position: { x: -5, y: 4, z: -5.5 },
          size: { w: 6.5, h: 3.2, d: 5 },
          accent_color: "#f59e0b",
          description: "Bureau central CEO",
          sub_spaces: [],
        },
        {
          id: "awa-office",
          name: "Awa Office",
          floor: 1,
          room_type: "awa_office",
          department_slug: "management",
          lead_slug: "awa",
          position: { x: 3.5, y: 4, z: -5.5 },
          size: { w: 6.5, h: 3.2, d: 5 },
          accent_color: "#22d3ee",
          description: "Espace central d'Awa",
          sub_spaces: [],
        },
        {
          id: "dept-development",
          name: "Développement",
          floor: 1,
          room_type: "department",
          department_slug: "development",
          lead_slug: "moussa",
          position: { x: -7.5, y: 4, z: 2.5 },
          size: { w: 5.2, h: 3.2, d: 6.2 },
          accent_color: "#38bdf8",
          description: "Département Développement (Moussa)",
          sub_spaces: [],
        },
        {
          id: "rd-laboratory",
          name: "R&D Laboratory",
          floor: 2,
          room_type: "rd_lab",
          position: { x: 0, y: 8, z: 0 },
          size: { w: 16, h: 3.2, d: 10 },
          accent_color: "#c084fc",
          description: "Laboratoire R&D futur",
          sub_spaces: ["Intelligence Artificielle", "Machine Learning"],
        },
      ],
      departments: [
        {
          id: DEPT_ID,
          name: "Développement",
          slug: "development",
          description: "Développement",
          mission: "Architecture & Code",
          color_hex: "#38bdf8",
          is_operational: true,
          lead_agent_id: AGENT_MOUSSA_ID,
          lead_slug: "moussa",
          lead_name: "Moussa",
          room_id: "dept-development",
          agents_total: 6,
          agents_enabled: 1,
          agents_disabled: 5,
          missions_total: 1,
          missions_active: 1,
          deliverables_count: 0,
        },
      ],
      agents: [awaRep, moussaRep],
      meeting_rooms: [
        {
          room_id: "salle-strategie",
          name: "Salle Stratégie",
          floor: 0,
          status: "available",
          participants: [],
        },
      ],
      supervision: {
        missions_total: 1,
        missions_by_status: { approved: 1 },
        missions_awaiting_execution_auth: 1,
        pending_collaborations: 0,
        pending_governance_requests: 1,
        runtime_sessions_active: 0,
        outbox_pending_count: 0,
        outbox_failed_count: 0,
        budget_spent_usd: 0,
        budget_limit_usd: 0,
        enabled_leads: 5,
        disabled_specialists: 18,
      },
      counts_by_visual_state: { AVAILABLE: 1, WAITING: 1 },
      recent_events: [],
      awa_summary: {
        agent_id: AGENT_AWA_ID,
        visual_state: "AVAILABLE",
        proposed_drafts_count: 1,
        pending_governance_requests: 1,
        coordinated_missions_count: 1,
      },
    });
  }

  if (path === `/api/v1/virtual-office/agents/${AGENT_MOUSSA_ID}/messages`) {
    globalThis.__bureauThreads = globalThis.__bureauThreads || {};
    const list = (globalThis.__bureauThreads[AGENT_MOUSSA_ID] =
      globalThis.__bureauThreads[AGENT_MOUSSA_ID] || []);
    if (req.method === "POST") {
      const body = await readBody(req);
      const text = String(body.content || "").trim();
      list.push(
        {
          id: `msg-ceo-${Date.now()}`,
          sender_type: "ceo",
          content: text,
          structured_payload: { channel: "virtual_office", llm_invoked: false },
          created_at: new Date().toISOString(),
        },
        {
          id: `msg-agent-${Date.now() + 1}`,
          sender_type: "agent",
          content:
            "Bien reçu, CEO. Votre message est enregistré dans mon fil de discussion. Mode Discussion actif uniquement.",
          structured_payload: { channel: "virtual_office", llm_invoked: false },
          created_at: new Date().toISOString(),
        },
      );
    }
    return json(res, 200, {
      conversation_id: "conv-moussa-mock",
      agent_id: AGENT_MOUSSA_ID,
      agent_slug: "moussa",
      agent_name: "Moussa",
      is_enabled: true,
      is_executable: false,
      llm_enabled: false,
      runtime_enabled: false,
      mode: "discussion_locked",
      messages: list,
    });
  }

  if (path === `/api/v1/virtual-office/agents/${AGENT_MOUSSA_ID}`) {
    return json(res, 200, {
      agent: {
        id: AGENT_MOUSSA_ID,
        slug: "moussa",
        display_name: "Moussa",
        role_title: "Lead Technique",
        description: "Architecture et qualité logicielle",
        department_id: DEPT_ID,
        department_slug: "development",
        department_name: "Développement",
        phase: 1,
        is_lead: true,
        is_enabled: true,
        is_executable: false,
        backend_status: "ready",
        declared_availability: "available",
        visual_state: "WAITING",
        state_reason: "Mission en attente d'autorisation d'exécution.",
        assigned_room_id: "dept-development",
        skills: ["code-review"],
        permissions: ["mission:coordinate"],
        current_mission_id: MISSION_ID,
        current_mission_title: "Audit sécurité automatisé",
        current_mission_status: "awaiting_execution_auth",
        active_assignments: 1,
        pending_collaborations: 0,
        recent_history: [],
      },
      current_mission: {
        id: MISSION_ID,
        title: "Audit sécurité automatisé",
        objective: "Préparer sans exécution réelle",
        status: "approved",
        priority: "high",
        execution_readiness: "awaiting_execution_auth",
      },
      deliverables: [],
      communications: [],
      collaborations: [],
      history: [],
    });
  }

  if (path === "/api/v1/virtual-office/activity") {
    return json(res, 200, {
      events: [],
      collaborations: [],
      deliverables: [],
      outbox_pending_count: 0,
      outbox_failed_count: 0,
    });
  }

  if (path === "/api/v1/runtime/sessions") {
    return json(res, 200, []);
  }

  if (path.endsWith("/deliverables") && method === "GET") {
    return json(res, 200, []);
  }

  if (path === "/api/v1/events/outbox/metrics") {
    return json(res, 200, {
      pending_count: 0,
      published_count: 12,
      failed_count: 0,
      oldest_pending_age_seconds: 0,
      counters: {},
    });
  }

  if (path === "/api/v1/events/outbox/pending") {
    return json(res, 200, { items: [] });
  }

  if (path === "/api/v1/events/stream") {
    res.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });
    res.write(`event: connected\ndata: {"status":"connected"}\n\n`);
    return res.end();
  }

  return json(res, 200, { items: [], total: 0 });
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`Mock NEXORA API listening on http://127.0.0.1:${PORT}`);
});
