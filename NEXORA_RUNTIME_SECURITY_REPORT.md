# NEXORA — Rapport Sécurité du Runtime

- Binaire unique `/usr/local/libexec/agy/agy` (non-symlink), `--sandbox --no-server --output-format stream-json`, `toolPermission="strict"`, flags dangereux interdits (`_FORBIDDEN_FLAGS`).
- Sanitisation environnement (`build_sanitized_subprocess_env`), masquage URL/secrets (`redact_text`), POSIX `RLIMIT_AS`/`RLIMIT_CPU`/`RLIMIT_NOFILE`, `SandboxProfile` (`cgroups v2`, `seccomp-nexora-runtime.json`, `network=none`).
- Exécution réelle verrouillée (`ANTIGRAVITY_RUNTIME_ENABLED=false`).
