from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SCRIPT_EXTENSIONS = {".py", ".sh", ".bash", ".zsh", ".ts", ".js", ".ps1", ".rb", ".pl"}
FORBIDDEN_DIR_MARKERS = {".skill-hunter"}

MAX_SKILL_FILE_COUNT = 500
MAX_SINGLE_FILE_BYTES = 5 * 1024 * 1024  # 5 MiB
MAX_TOTAL_SKILL_BYTES = 50 * 1024 * 1024  # 50 MiB

_OPEN_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)


class SkillSecurityError(ValueError):
    """Raised on path traversal, symlink violation, excluded directory, or unlisted skill."""


class SkillImportError(ValueError):
    """Raised when a skill package or SKILL.md is malformed."""


@dataclass(frozen=True)
class AllowlistEntry:
    slug: str
    group_path: str
    category: str
    domain: str
    relative_path: str


@dataclass(frozen=True)
class ParsedSkillFrontmatter:
    name: str
    description: str
    raw_frontmatter: dict[str, Any]
    body_markdown: str


@dataclass(frozen=True)
class ImportedSkillPackage:
    entry: AllowlistEntry
    canonical_source_path: Path
    quarantine_path: Path
    sha256_digest: str
    file_inventory: list[dict[str, Any]]
    has_scripts: bool
    script_files: list[str]
    frontmatter: ParsedSkillFrontmatter
    sources_json: list[dict[str, Any]]
    raw_skill_md: str


def _is_forbidden_path(
    path: Path,
    *,
    full_path: Path | None = None,
    forbidden_patterns: list[str] | None = None,
) -> bool:
    for part in path.parts:
        if part in FORBIDDEN_DIR_MARKERS:
            return True
        if part.endswith("_ai"):
            return True
    if forbidden_patterns:
        rel_posix = path.as_posix()
        full_posix = full_path.as_posix() if full_path is not None else rel_posix
        for pattern in forbidden_patterns:
            pat = str(pattern).strip()
            if not pat:
                continue
            if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(full_posix, pat):
                return True
            if pat.startswith("**/") and fnmatch.fnmatch(rel_posix, pat[3:]):
                return True
    return False


def _validate_contained_regular_path(
    candidate: Path,
    root: Path,
    *,
    forbidden_patterns: list[str] | None = None,
) -> Path:
    resolved_root = root.resolve()
    try:
        lstat_res = os.lstat(candidate)
    except OSError as exc:
        raise SkillSecurityError("Chemin de skill inaccessible ou introuvable.") from exc
    if stat.S_ISLNK(lstat_res.st_mode):
        raise SkillSecurityError("Symlink interdit détecté dans le package de skill.")
    if not (stat.S_ISREG(lstat_res.st_mode) or stat.S_ISDIR(lstat_res.st_mode)):
        raise SkillSecurityError("Type de fichier spécial interdit (FIFO/device/socket).")

    # Check each segment between root and candidate for intermediate symlinks.
    current = candidate
    while current != resolved_root and current != current.parent:
        if current.is_symlink():
            raise SkillSecurityError("Lien symbolique intermédiaire interdit détecté.")
        current = current.parent

    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(resolved_root):
        raise SkillSecurityError("Évasion de répertoire interdite hors du périmètre autorisé.")
    rel = resolved.relative_to(resolved_root)
    if _is_forbidden_path(rel, full_path=resolved, forbidden_patterns=forbidden_patterns):
        raise SkillSecurityError("Chemin interdit par la politique d'exclusion.")
    return resolved


def read_regular_file_nofollow(path: Path, *, max_bytes: int = MAX_SINGLE_FILE_BYTES) -> bytes:
    """Open a regular non-symlink file safely with O_NOFOLLOW and enforce a hard byte cap."""
    try:
        lst = os.lstat(path)
    except OSError as exc:
        raise SkillSecurityError("Fichier de skill inaccessible.") from exc
    if stat.S_ISLNK(lst.st_mode) or not stat.S_ISREG(lst.st_mode):
        raise SkillSecurityError("Seuls les fichiers réguliers non-symlinks sont autorisés.")
    if lst.st_size > max_bytes:
        raise SkillImportError("Fichier de skill dépassant la taille maximale autorisée.")

    fd = os.open(str(path), _OPEN_NOFOLLOW_FLAGS)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise SkillSecurityError("Descripteur non régulier détecté lors de la lecture.")
        chunks: list[bytes] = []
        total = 0
        with os.fdopen(fd, "rb", closefd=False) as handle:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise SkillImportError(
                        "Fichier de skill dépassant la taille maximale autorisée."
                    )
                chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def copy_and_hash_regular_file_nofollow(
    src_path: Path,
    dst_path: Path,
    *,
    max_bytes: int = MAX_SINGLE_FILE_BYTES,
    file_mode: int = 0o644,
) -> tuple[str, int]:
    """Stream-copy a regular file opened with O_NOFOLLOW while computing SHA-256 (no TOCTOU)."""
    try:
        lst = os.lstat(src_path)
    except OSError as exc:
        raise SkillSecurityError("Fichier source de skill inaccessible.") from exc
    if stat.S_ISLNK(lst.st_mode) or not stat.S_ISREG(lst.st_mode):
        raise SkillSecurityError("Seuls les fichiers réguliers non-symlinks peuvent être copiés.")
    if lst.st_size > max_bytes:
        raise SkillImportError("Fichier de skill dépassant la taille maximale autorisée.")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    if dst_path.is_symlink():
        raise SkillSecurityError("Destination de copie symbolique interdite.")

    hasher = hashlib.sha256()
    total = 0
    fd = os.open(str(src_path), _OPEN_NOFOLLOW_FLAGS)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise SkillSecurityError("Fichier source non régulier détecté à l'ouverture.")
        with (
            os.fdopen(fd, "rb", closefd=False) as src_handle,
            dst_path.open("wb") as dst_handle,
        ):
            while True:
                chunk = src_handle.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise SkillImportError(
                        "Fichier de skill dépassant la taille maximale autorisée."
                    )
                hasher.update(chunk)
                dst_handle.write(chunk)
    except Exception:
        if dst_path.exists():
            dst_path.unlink(missing_ok=True)
        raise
    finally:
        os.close(fd)

    os.chmod(dst_path, file_mode)
    return hasher.hexdigest(), total


def _aggregate_inventory_digest(inventory: list[dict[str, Any]]) -> str:
    hasher = hashlib.sha256()
    for item in sorted(inventory, key=lambda i: str(i["relative_path"])):
        hasher.update(str(item["relative_path"]).encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(str(item["sha256"]).encode("ascii"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def parse_skill_markdown(
    raw_text: str, *, expected_slug: str | None = None
) -> ParsedSkillFrontmatter:
    """Parse SKILL.md frontmatter strictly without executing anything."""
    stripped = raw_text.lstrip("\ufeff")
    if not stripped.strip():
        raise SkillImportError("SKILL.md est vide.")
    lines = stripped.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillImportError("SKILL.md doit commencer par un frontmatter YAML '---'.")

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise SkillImportError("Frontmatter YAML de SKILL.md non fermé par '---'.")

    yaml_text = "\n".join(lines[1:end_idx])
    try:
        loaded = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise SkillImportError(f"Frontmatter YAML invalide dans SKILL.md : {exc}") from exc

    if not isinstance(loaded, dict):
        raise SkillImportError("Le frontmatter YAML de SKILL.md doit être un objet clé/valeur.")

    name = str(loaded.get("name") or "").strip()
    description = str(loaded.get("description") or "").strip()
    if not name or not description:
        raise SkillImportError(
            "Le frontmatter SKILL.md doit déclarer 'name' et 'description' non vides."
        )
    if len(name) > 180:
        raise SkillImportError("Champ 'name' trop long dans SKILL.md.")

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return ParsedSkillFrontmatter(
        name=name,
        description=description,
        raw_frontmatter=loaded,
        body_markdown=body,
    )


def _load_allowlist_policy(allowlist_path: Path) -> tuple[dict[str, Any], list[str], list[str]]:
    if not allowlist_path.exists():
        raise SkillImportError("Fichier allowlist introuvable.")
    allowlist_data = json.loads(allowlist_path.read_text(encoding="utf-8"))
    if not isinstance(allowlist_data, dict):
        raise SkillImportError("Format allowlist.json invalide.")
    policy = allowlist_data.get("import_policy")
    if not isinstance(policy, dict):
        policy = {}
    forbidden_paths = [str(p) for p in policy.get("forbidden_paths", []) if str(p).strip()]
    allowed_manifests = [
        str(Path(p).resolve(strict=False))
        for p in policy.get("allowed_source_manifests", [])
        if str(p).strip()
    ]
    return allowlist_data, forbidden_paths, allowed_manifests


def load_allowlist_entries(
    *,
    external_root: Path,
    allowlist_path: Path,
    manifest_path: Path | None = None,
) -> list[AllowlistEntry]:
    """Load and validate authorized _agy skills from allowlist.json + source manifest."""
    allowlist_data, forbidden_paths, allowed_manifests = _load_allowlist_policy(allowlist_path)
    groups_by_path: dict[str, dict[str, Any]] = {
        str(g["external_path"]): g for g in allowlist_data.get("allowed_external_groups", [])
    }

    manifest = manifest_path or (external_root / ".agents" / "skills.json")
    if not manifest.exists():
        raise SkillImportError("Manifeste source de skills introuvable.")
    resolved_manifest = manifest.resolve(strict=True)
    if allowed_manifests and str(resolved_manifest) not in allowed_manifests:
        raise SkillSecurityError("Manifeste source non autorisé par allowlist.json.")

    manifest_data = json.loads(resolved_manifest.read_text(encoding="utf-8"))
    resolved_external_root = external_root.resolve()

    entries: list[AllowlistEntry] = []
    seen_slugs: set[str] = set()
    seen_groups: set[str] = set()
    for group in manifest_data.get("entries", []):
        group_path = str(group.get("path") or "")
        if group_path not in groups_by_path:
            raise SkillSecurityError(
                f"Groupe '{group_path}' absent de skills/registry/allowlist.json."
            )
        seen_groups.add(group_path)
        group_meta = groups_by_path[group_path]
        domain = str(group_meta["nexora_department"])
        category = Path(group_path).name
        compat_filter = str(group_meta.get("compat_filter") or "_agy")
        excluded_slugs = {str(s).strip() for s in group_meta.get("excluded", []) if str(s).strip()}
        expected_count = group_meta.get("expected_count")

        group_entries_count = 0
        for slug in group.get("include_only", []):
            slug_str = str(slug).strip()
            if not slug_str or "/" in slug_str or "\\" in slug_str or ".." in slug_str:
                raise SkillSecurityError(f"Slug de skill invalide : '{slug_str}'")
            if slug_str in excluded_slugs:
                raise SkillSecurityError(
                    f"Skill '{slug_str}' explicitement exclu par allowlist.json."
                )
            if not slug_str.endswith(compat_filter) or slug_str.endswith("_ai"):
                raise SkillSecurityError(
                    f"Skill '{slug_str}' non conforme au filtre '{compat_filter}'."
                )
            rel_path = f"{group_path}/{slug_str}"
            if _is_forbidden_path(
                Path(rel_path),
                full_path=resolved_external_root / rel_path,
                forbidden_patterns=forbidden_paths,
            ):
                raise SkillSecurityError(
                    f"Skill '{slug_str}' interdit par forbidden_paths."
                )
            if slug_str in seen_slugs:
                raise SkillImportError(f"Doublon dans le manifeste pour '{slug_str}'.")
            seen_slugs.add(slug_str)
            group_entries_count += 1
            entries.append(
                AllowlistEntry(
                    slug=slug_str,
                    group_path=group_path,
                    category=category,
                    domain=domain,
                    relative_path=rel_path,
                )
            )

        if expected_count is not None and group_entries_count != int(expected_count):
            raise SkillImportError(
                f"Nombre de skills incohérent pour '{group_path}' : "
                f"attendu={int(expected_count)}, observé={group_entries_count}."
            )

    missing_groups = set(groups_by_path.keys()) - seen_groups
    if missing_groups:
        raise SkillImportError(
            f"Groupe(s) attendu(s) absent(s) du manifeste : {sorted(missing_groups)}."
        )

    return entries


def _collect_regular_files(
    resolved_dir: Path,
    *,
    root_boundary: Path,
    forbidden_patterns: list[str] | None = None,
) -> list[Path]:
    all_paths: list[Path] = []
    total_bytes = 0
    resolved_root = root_boundary.resolve()
    for walk_root, dirnames, filenames in os.walk(resolved_dir, followlinks=False):
        walk_path = Path(walk_root)
        for dname in dirnames:
            dpath = walk_path / dname
            dlst = os.lstat(dpath)
            if stat.S_ISLNK(dlst.st_mode) or not stat.S_ISDIR(dlst.st_mode):
                raise SkillSecurityError("Sous-répertoire interdit ou symlink détecté.")
            rel_d = dpath.relative_to(resolved_root)
            if _is_forbidden_path(
                rel_d, full_path=dpath, forbidden_patterns=forbidden_patterns
            ):
                raise SkillSecurityError("Sous-répertoire interdit par la politique d'exclusion.")
        for fname in filenames:
            fpath = walk_path / fname
            _validate_contained_regular_path(
                fpath,
                root_boundary,
                forbidden_patterns=forbidden_patterns,
            )
            fst = os.lstat(fpath)
            if not stat.S_ISREG(fst.st_mode):
                raise SkillSecurityError("Fichier non régulier interdit détecté.")
            if fst.st_size > MAX_SINGLE_FILE_BYTES:
                raise SkillImportError(
                    f"Fichier '{fname}' dépasse la limite de {MAX_SINGLE_FILE_BYTES} octets."
                )
            total_bytes += fst.st_size
            if total_bytes > MAX_TOTAL_SKILL_BYTES:
                raise SkillImportError(
                    "Le package dépasse la taille totale maximale "
                    f"({MAX_TOTAL_SKILL_BYTES} octets)."
                )
            all_paths.append(fpath)
            if len(all_paths) > MAX_SKILL_FILE_COUNT:
                raise SkillImportError(
                    f"Le package dépasse la limite de {MAX_SKILL_FILE_COUNT} fichiers."
                )
    return sorted(all_paths, key=lambda p: str(p.relative_to(resolved_dir)))


def compute_directory_sha256(
    directory: Path,
    *,
    root_boundary: Path,
    forbidden_patterns: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]], bool, list[str]]:
    """Deterministically hash all regular files in a skill directory with strict caps."""
    resolved_dir = _validate_contained_regular_path(
        directory, root_boundary, forbidden_patterns=forbidden_patterns
    )
    if not resolved_dir.is_dir():
        raise SkillImportError("Chemin de skill non répertoire.")

    all_paths = _collect_regular_files(
        resolved_dir,
        root_boundary=root_boundary,
        forbidden_patterns=forbidden_patterns,
    )
    inventory: list[dict[str, Any]] = []
    script_files: list[str] = []
    total_bytes = 0

    for fpath in all_paths:
        rel = str(fpath.relative_to(resolved_dir)).replace("\\", "/")
        raw_bytes = read_regular_file_nofollow(fpath, max_bytes=MAX_SINGLE_FILE_BYTES)
        total_bytes += len(raw_bytes)
        if total_bytes > MAX_TOTAL_SKILL_BYTES:
            raise SkillImportError("Taille totale maximale du skill dépassée.")
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        is_script = fpath.suffix.lower() in SCRIPT_EXTENSIONS
        if is_script:
            script_files.append(rel)
        inventory.append(
            {
                "relative_path": rel,
                "size_bytes": len(raw_bytes),
                "sha256": file_hash,
                "is_script": is_script,
            }
        )

    return _aggregate_inventory_digest(inventory), inventory, bool(script_files), script_files


def discover_allowlisted_skills(
    *,
    external_root: Path,
    allowlist_path: Path,
) -> list[
    tuple[AllowlistEntry, Path, str, list[dict[str, Any]], bool, list[str], ParsedSkillFrontmatter]
]:
    """Scan only allowlisted external skills in read-only mode."""
    _data, forbidden_paths, _manifests = _load_allowlist_policy(allowlist_path)
    entries = load_allowlist_entries(external_root=external_root, allowlist_path=allowlist_path)
    discovered = []
    for entry in entries:
        candidate_dir = external_root / entry.relative_path
        resolved_dir = _validate_contained_regular_path(
            candidate_dir, external_root, forbidden_patterns=forbidden_paths
        )
        skill_md_path = _validate_contained_regular_path(
            resolved_dir / "SKILL.md", external_root, forbidden_patterns=forbidden_paths
        )
        try:
            raw_md = read_regular_file_nofollow(skill_md_path).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SkillImportError(f"SKILL.md non UTF-8 pour '{entry.slug}'.") from exc
        parsed = parse_skill_markdown(raw_md, expected_slug=entry.slug)
        digest, inventory, has_scripts, script_files = compute_directory_sha256(
            resolved_dir,
            root_boundary=external_root,
            forbidden_patterns=forbidden_paths,
        )
        discovered.append(
            (entry, resolved_dir, digest, inventory, has_scripts, script_files, parsed)
        )
    return discovered


def import_skill_to_quarantine(
    *,
    entry: AllowlistEntry,
    external_root: Path,
    quarantine_root: Path,
    forbidden_patterns: list[str] | None = None,
) -> ImportedSkillPackage:
    """Copy an allowlisted skill package as inert non-executable files while hashing (no TOCTOU)."""
    resolved_root = external_root.resolve()
    resolved_quarantine_root = quarantine_root.resolve()
    resolved_quarantine_root.mkdir(parents=True, exist_ok=True)

    source_dir = _validate_contained_regular_path(
        resolved_root / entry.relative_path,
        resolved_root,
        forbidden_patterns=forbidden_patterns,
    )
    if not source_dir.is_dir():
        raise SkillImportError(f"Répertoire source introuvable pour '{entry.slug}'.")

    all_paths = _collect_regular_files(
        source_dir,
        root_boundary=resolved_root,
        forbidden_patterns=forbidden_patterns,
    )

    target_dir = (resolved_quarantine_root / entry.slug).resolve(strict=False)
    if not target_dir.is_relative_to(resolved_quarantine_root):
        raise SkillSecurityError("Chemin cible de quarantaine invalide.")
    if target_dir.exists() and target_dir.is_symlink():
        raise SkillSecurityError("Le répertoire de quarantaine cible est un lien symbolique.")

    staging_dir = (resolved_quarantine_root / f".tmp-{entry.slug}-{os.getpid()}").resolve(
        strict=False
    )
    if not staging_dir.is_relative_to(resolved_quarantine_root):
        raise SkillSecurityError("Chemin temporaire de quarantaine invalide.")
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    inventory: list[dict[str, Any]] = []
    script_files: list[str] = []
    total_bytes = 0
    try:
        for src_file in all_paths:
            rel = str(src_file.relative_to(source_dir)).replace("\\", "/")
            dst_file = (staging_dir / rel).resolve(strict=False)
            if not dst_file.is_relative_to(staging_dir):
                raise SkillSecurityError("Évasion détectée lors de la copie en quarantaine.")
            file_hash, file_size = copy_and_hash_regular_file_nofollow(
                src_file,
                dst_file,
                max_bytes=MAX_SINGLE_FILE_BYTES,
                file_mode=0o644,
            )
            total_bytes += file_size
            if total_bytes > MAX_TOTAL_SKILL_BYTES:
                raise SkillImportError("Taille totale maximale dépassée lors de l'import.")
            is_script = src_file.suffix.lower() in SCRIPT_EXTENSIONS
            if is_script:
                script_files.append(rel)
            inventory.append(
                {
                    "relative_path": rel,
                    "size_bytes": file_size,
                    "sha256": file_hash,
                    "is_script": is_script,
                }
            )

        staged_skill_md = staging_dir / "SKILL.md"
        if not staged_skill_md.exists():
            raise SkillImportError(f"SKILL.md manquant pour '{entry.slug}'.")
        try:
            raw_md = read_regular_file_nofollow(staged_skill_md).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SkillImportError(
                f"SKILL.md invalide (UTF-8 requis) pour '{entry.slug}'."
            ) from exc

        frontmatter = parse_skill_markdown(raw_md, expected_slug=entry.slug)

        sources_json: list[dict[str, Any]] = []
        staged_sources = staging_dir / "SOURCES.json"
        if staged_sources.exists():
            try:
                loaded_sources = json.loads(
                    read_regular_file_nofollow(staged_sources).decode("utf-8")
                )
                if isinstance(loaded_sources, list):
                    sources_json = [item for item in loaded_sources if isinstance(item, dict)]
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise SkillImportError(f"SOURCES.json invalide pour '{entry.slug}'.") from exc

        digest = _aggregate_inventory_digest(inventory)

        if target_dir.exists():
            shutil.rmtree(target_dir)
        os.replace(staging_dir, target_dir)
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise

    return ImportedSkillPackage(
        entry=entry,
        canonical_source_path=source_dir,
        quarantine_path=target_dir,
        sha256_digest=digest,
        file_inventory=inventory,
        has_scripts=bool(script_files),
        script_files=script_files,
        frontmatter=frontmatter,
        sources_json=sources_json,
        raw_skill_md=raw_md,
    )
