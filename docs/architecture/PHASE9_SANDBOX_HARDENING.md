# NEXORA — Phase 9 : Durcissement du Sandboxing (`Runtime`)

**Date :** 2026-12-22  
**Statut :** Profil applicatif et configurations conteneur/seccomp prêts ; aucune exécution réelle lancée (`ANTIGRAVITY_RUNTIME_ENABLED=false`).

---

## 1. Capacités hôte observées (lecture seule)

- `cgroup2fs` actif sur l'hôte (`/sys/fs/cgroup/cgroup.controllers`).
- Binaires disponibles : `/usr/bin/docker`, `/usr/bin/systemd-run`, `/usr/bin/unshare`.
- Aucune modification système (`AppArmor`, `sysctl`, `OAuth`) appliquée.

---

## 2. Durcissement implémenté en Phase 9

- **[sandbox_profile.py](file:///home/an0nymcoder/Documents/NEXORA/apps/api/app/modules/runtime/sandbox_profile.py)** :
  - `SandboxProfile` dérive les limites cgroups v2 (`memory.max`, `cpu.max` 50 %, `pids.max`), `network_mode="none"`, `read_only_root=True`, `no_new_privileges=True`, `drop_all_capabilities=True`.
  - `build_docker_sandbox_args()` génère la ligne de commande conteneurisée isolée (pour revue/future intégration, non exécutée en Phase 9).
- **[seccomp-nexora-runtime.json](file:///home/an0nymcoder/Documents/NEXORA/infrastructure/docker/seccomp-nexora-runtime.json)** : bloque `ptrace`, `mount`, `umount`, `umount2`, `unshare`, `setns`, `bpf`, `kexec_load`, `kexec_file_load`, `init_module`, `finit_module`, `chroot`, `pivot_root`, `reboot`, `perf_event_open`, `userfaultfd`, `keyctl`, `swapon`, `swapoff`.
- **[runtime-sandbox.Dockerfile](file:///home/an0nymcoder/Documents/NEXORA/infrastructure/docker/runtime-sandbox.Dockerfile)** : image non-root (`uid=10001`, `/workspace/work`).
- **[lifecycle.py](file:///home/an0nymcoder/Documents/NEXORA/apps/api/app/modules/runtime/lifecycle.py)** : `apply_posix_resource_limits()` borne désormais `RLIMIT_AS`, `RLIMIT_CPU` et `RLIMIT_NOFILE` (256).

---

## 3. Matrice de sécurité du Runtime

| Vecteur / Contrôle | Mécanisme | Preuve | Statut |
|---|---|---|---|
| Binaire autorisé unique | `validate_binary_path` (`/usr/local/libexec/agy/agy`, non-symlink) | `test_phase7_1_subprocess_env_sanitization_and_workspace_containment` | **VALIDÉ** |
| Évasion de workspace | `validate_workspace_path` | `test_phase7_1_subprocess_env_sanitization_and_workspace_containment` | **VALIDÉ** |
| Fuite de secrets | `build_sanitized_subprocess_env` + `redact_text` | `test_phase7_1_subprocess_env_sanitization_and_workspace_containment` | **VALIDÉ** |
| Limites CPU / RAM / FD | `RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_NOFILE`, `ProcessSupervisor` | `test_phase9_1_sandbox_profile_seccomp_and_posix_limits` | **VALIDÉ** |
| Cgroups v2 / Seccomp / Réseau `none` | `SandboxProfile`, `seccomp-nexora-runtime.json`, `runtime-sandbox.Dockerfile` | `test_phase9_1_sandbox_profile_seccomp_and_posix_limits` | **VALIDÉ AVEC RÉSERVES** (profil prêt, non déployé en daemon) |
| Arrêt forcé (`PGID`) | `os.killpg` + `terminate_agent(force=True)` | `test_phase6_1_to_6_4_engine.py` | **VALIDÉ** |
