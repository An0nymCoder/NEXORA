from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SCRIPT_EXTENSIONS = {".py", ".sh", ".bash", ".zsh", ".ts", ".js", ".ps1", ".rb", ".pl"}
FORBIDDEN_DIR_MARKERS = {".skill-hunter"}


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


def _is_forbidden_path(path: Path) -> bool:
    for part in path.parts:
        if part in FORBIDDEN_DIR_MARKERS:
            return True
        if part.endswith("_ai"):
            return True
    return False


def _validate_contained_regular_path(candidate: Path, root: Path) -> Path:
    resolved_root = root.resolve()
    if candidate.is_symlink():
        raise SkillSecurityError(f"Symlink interdit détecté : '{candidate}'")
    # Check each segment between root and candidate for intermediate symlinks
    current = candidate
    while current != resolved_root and current != current.parent:
        if current.is_symlink():
            raise SkillSecurityError(f"Lien symbolique intermédiaire interdit : '{current}'")
        current = current.parent
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(resolved_root):
        raise SkillSecurityError(
            f"Évasion de répertoire interdite : '{candidate}' hors de '{resolved_root}'."
        )
    if _is_forbidden_path(resolved.relative_to(resolved_root)):
        raise SkillSecurityError(f"Chemin interdit par la politique d'exclusion : '{candidate}'")
    return resolved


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


def load_allowlist_entries(
    *,
    external_root: Path,
    allowlist_path: Path,
    manifest_path: Path | None = None,
) -> list[AllowlistEntry]:
    """Load the exact 77 authorized _agy skills from allowlist.json + .agents/skills.json."""
    if not allowlist_path.exists():
        raise SkillImportError(f"Allowlist introuvable : '{allowlist_path}'")
    allowlist_data = json.loads(allowlist_path.read_text(encoding="utf-8"))

    groups_by_path: dict[str, dict[str, Any]] = {
        str(g["external_path"]): g for g in allowlist_data.get("allowed_external_groups", [])
    }

    manifest = manifest_path or (external_root / ".agents" / "skills.json")
    if not manifest.exists():
        raise SkillImportError(f"Manifeste source introuvable : '{manifest}'")
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))

    entries: list[AllowlistEntry] = []
    seen_slugs: set[str] = set()
    for group in manifest_data.get("entries", []):
        group_path = str(group.get("path") or "")
        if group_path not in groups_by_path:
            raise SkillSecurityError(
                f"Groupe '{group_path}' absent de skills/registry/allowlist.json."
            )
        group_meta = groups_by_path[group_path]
        domain = str(group_meta["nexora_department"])
        category = Path(group_path).name
        compat_filter = str(group_meta.get("compat_filter") or "_agy")

        for slug in group.get("include_only", []):
            slug_str = str(slug).strip()
            if not slug_str or "/" in slug_str or "\\" in slug_str or ".." in slug_str:
                raise SkillSecurityError(f"Slug de skill invalide : '{slug_str}'")
            if not slug_str.endswith(compat_filter) or slug_str.endswith("_ai"):
                raise SkillSecurityError(
                    f"Skill '{slug_str}' non conforme au filtre '{compat_filter}'."
                )
            if slug_str in seen_slugs:
                raise SkillImportError(f"Doublon dans le manifeste pour '{slug_str}'.")
            seen_slugs.add(slug_str)
            rel_path = f"{group_path}/{slug_str}"
            entries.append(
                AllowlistEntry(
                    slug=slug_str,
                    group_path=group_path,
                    category=category,
                    domain=domain,
                    relative_path=rel_path,
                )
            )
    return entries


def compute_directory_sha256(
    directory: Path,
    *,
    root_boundary: Path,
) -> tuple[str, list[dict[str, Any]], bool, list[str]]:
    """Deterministically hash all regular files in a skill directory after security checks."""
    resolved_dir = _validate_contained_regular_path(directory, root_boundary)
    if not resolved_dir.is_dir():
        raise SkillImportError(f"Chemin de skill non répertoire : '{resolved_dir}'")

    hasher = hashlib.sha256()
    inventory: list[dict[str, Any]] = []
    script_files: list[str] = []

    all_paths: list[Path] = []
    for walk_root, dirnames, filenames in os.walk(resolved_dir, followlinks=False):
        walk_path = Path(walk_root)
        # Reject symlinked subdirectories immediately
        for dname in dirnames:
            dpath = walk_path / dname
            if dpath.is_symlink() or _is_forbidden_path(dpath.relative_to(root_boundary.resolve())):
                raise SkillSecurityError(f"Sous-répertoire interdit ou symlink : '{dpath}'")
        for fname in filenames:
            fpath = walk_path / fname
            _validate_contained_regular_path(fpath, root_boundary)
            all_paths.append(fpath)

    for fpath in sorted(all_paths, key=lambda p: str(p.relative_to(resolved_dir))):
        rel = str(fpath.relative_to(resolved_dir)).replace("\\", "/")
        raw_bytes = fpath.read_bytes()
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        is_script = fpath.suffix.lower() in SCRIPT_EXTENSIONS
        if is_script:
            script_files.append(rel)
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(file_hash.encode("ascii"))
        hasher.update(b"\n")
        inventory.append(
            {
                "relative_path": rel,
                "size_bytes": len(raw_bytes),
                "sha256": file_hash,
                "is_script": is_script,
            }
        )

    return hasher.hexdigest(), inventory, bool(script_files), script_files


def discover_allowlisted_skills(
    *,
    external_root: Path,
    allowlist_path: Path,
) -> list[
    tuple[AllowlistEntry, Path, str, list[dict[str, Any]], bool, list[str], ParsedSkillFrontmatter]
]:
    """Scan only allowlisted external skills in read-only mode."""
    entries = load_allowlist_entries(external_root=external_root, allowlist_path=allowlist_path)
    discovered = []
    for entry in entries:
        candidate_dir = external_root / entry.relative_path
        resolved_dir = _validate_contained_regular_path(candidate_dir, external_root)
        skill_md_path = _validate_contained_regular_path(resolved_dir / "SKILL.md", external_root)
        try:
            raw_md = skill_md_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise SkillImportError(f"SKILL.md non UTF-8 pour '{entry.slug}': {exc}") from exc
        parsed = parse_skill_markdown(raw_md, expected_slug=entry.slug)
        digest, inventory, has_scripts, script_files = compute_directory_sha256(
            resolved_dir, root_boundary=external_root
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
) -> ImportedSkillPackage:
    """Copy an allowlisted skill package as inert non-executable files into quarantine."""
    resolved_root = external_root.resolve()
    resolved_quarantine_root = quarantine_root.resolve()
    resolved_quarantine_root.mkdir(parents=True, exist_ok=True)

    source_dir = _validate_contained_regular_path(
        resolved_root / entry.relative_path,
        resolved_root,
    )
    skill_md_path = _validate_contained_regular_path(source_dir / "SKILL.md", resolved_root)
    try:
        raw_md = skill_md_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SkillImportError(f"SKILL.md invalide (UTF-8 requis) pour '{entry.slug}'") from exc

    frontmatter = parse_skill_markdown(raw_md, expected_slug=entry.slug)
    digest, inventory, has_scripts, script_files = compute_directory_sha256(
        source_dir, root_boundary=resolved_root
    )

    sources_json: list[dict[str, Any]] = []
    sources_path = source_dir / "SOURCES.json"
    if sources_path.exists():
        _validate_contained_regular_path(sources_path, resolved_root)
        try:
            loaded_sources = json.loads(sources_path.read_text(encoding="utf-8"))
            if isinstance(loaded_sources, list):
                sources_json = [item for item in loaded_sources if isinstance(item, dict)]
        except json.JSONDecodeError as exc:
            raise SkillImportError(f"SOURCES.json invalide pour '{entry.slug}': {exc}") from exc

    target_dir = (resolved_quarantine_root / entry.slug).resolve(strict=False)
    if not target_dir.is_relative_to(resolved_quarantine_root):
        raise SkillSecurityError("Chemin cible de quarantaine invalide.")

    if target_dir.exists():
        if target_dir.is_symlink():
            raise SkillSecurityError("Le répertoire de quarantaine cible est un lien symbolique.")
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    for item in inventory:
        rel = item["relative_path"]
        src_file = source_dir / rel
        dst_file = (target_dir / rel).resolve(strict=False)
        if not dst_file.is_relative_to(target_dir):
            raise SkillSecurityError(f"Évasion détectée lors de la copie : '{rel}'")
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_file, dst_file)
        # Never preserve execute bit in quarantine
        os.chmod(dst_file, 0o644)

    return ImportedSkillPackage(
        entry=entry,
        canonical_source_path=source_dir,
        quarantine_path=target_dir,
        sha256_digest=digest,
        file_inventory=inventory,
        has_scripts=has_scripts,
        script_files=script_files,
        frontmatter=frontmatter,
        sources_json=sources_json,
        raw_skill_md=raw_md,
    )
