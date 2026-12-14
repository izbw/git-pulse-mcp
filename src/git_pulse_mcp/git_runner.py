"""Safe Git CLI runner and commit history parser."""

from __future__ import annotations

import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path


class GitRepoError(RuntimeError):
    """Raised when a path is invalid, not a Git repository, or Git execution fails."""


@dataclass(slots=True)
class FileStat:
    """Line-level change statistics for a single file within a commit."""

    path: str
    added: int
    deleted: int
    is_binary: bool = False


@dataclass(slots=True)
class CommitRecord:
    """Parsed metadata and changed files for a single Git commit."""

    sha: str
    author_name: str
    author_email: str
    timestamp: int
    subject: str
    is_merge: bool
    files: list[FileStat] = field(default_factory=list)


_COMMIT_MARKER = "---COMMIT---"
_FIELD_SEP = "\x1f"


def run_git(repo_path: str | Path, args: list[str], timeout: int = 30) -> str:
    """Run a Git command safely in ``repo_path`` and return stdout."""
    path = Path(repo_path)
    if not path.exists() or not path.is_dir():
        raise GitRepoError(f"Repository path does not exist or is not a directory: {repo_path}")

    cmd = ["git", "-c", "core.quotepath=false", *args]
    try:
        result = subprocess.run(
            cmd,
            cwd=path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise GitRepoError("Git executable was not found in PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitRepoError(f"Git command timed out after {timeout}s: {' '.join(args)}") from exc

    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
        raise GitRepoError(f"Git command failed ({' '.join(args)}): {stderr}")

    return result.stdout


def validate_repo(repo_path: str | Path) -> Path:
    """Verify ``repo_path`` is inside a Git working tree and return its root Path."""
    top_level = run_git(repo_path, ["rev-parse", "--show-toplevel"]).strip()
    if not top_level:
        raise GitRepoError(f"Not a valid Git repository: {repo_path}")
    return Path(top_level).resolve()


def _is_unborn_head_error(exc: GitRepoError) -> bool:
    """Detect Git errors caused by a repository with zero commits yet."""
    msg = str(exc).lower()
    return (
        "does not have any commits yet" in msg
        or "ambiguous argument 'head'" in msg
        or "needed a single revision" in msg
        or "bad default revision 'head'" in msg
    )


def get_current_branch(repo_path: Path) -> str:
    """Return the current branch name, falling back to 'HEAD' for detached/unborn repos."""
    try:
        branch = run_git(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
        return branch or "HEAD"
    except GitRepoError as exc:
        if _is_unborn_head_error(exc):
            return "HEAD"
        raise


def get_total_commit_count(repo_path: Path) -> int:
    """Return total commit count on HEAD, returning 0 for an empty repository."""
    try:
        out = run_git(repo_path, ["rev-list", "--count", "HEAD"]).strip()
        return int(out) if out else 0
    except GitRepoError as exc:
        if _is_unborn_head_error(exc):
            return 0
        raise


def get_working_tree_changed_files(repo_path: Path) -> list[str]:
    """Return sorted deduplicated repo-relative POSIX paths of modified/untracked files."""
    changed: set[str] = set()
    commands = [
        ["diff", "--name-only"],
        ["diff", "--cached", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    ]
    for args in commands:
        try:
            out = run_git(repo_path, args)
        except GitRepoError as exc:
            if _is_unborn_head_error(exc):
                continue
            raise
        for raw_line in out.splitlines():
            path = raw_line.strip().replace("\\", "/")
            if path:
                changed.add(path)
    return sorted(changed)


def get_commit_history(
    repo_path: Path,
    days: int | None = None,
    max_commits: int | None = None,
    since_ref: str | None = None,
) -> list[CommitRecord]:
    """Fetch and parse commit history with per-file numstat data."""
    args = [
        "log",
        "--no-renames",
        "--numstat",
        f"--format={_COMMIT_MARKER}%n%H%x1f%an%x1f%ae%x1f%at%x1f%P%x1f%s",
    ]
    if since_ref:
        args.append(f"{since_ref}..HEAD")
    if days is not None and days > 0:
        args.append(f"--since={days} days ago")
    if max_commits is not None and max_commits > 0:
        args.extend(["-n", str(max_commits)])

    try:
        output = run_git(repo_path, args)
    except GitRepoError as exc:
        if _is_unborn_head_error(exc):
            return []
        raise

    return _parse_git_log(output)


def _parse_git_log(output: str) -> list[CommitRecord]:
    """Parse ``git log --numstat`` output into CommitRecord instances."""
    commits: list[CommitRecord] = []
    current: CommitRecord | None = None
    expect_header = False

    for raw_line in output.splitlines():
        line = raw_line.rstrip("\r")
        if line == _COMMIT_MARKER:
            if current is not None:
                commits.append(current)
                current = None
            expect_header = True
            continue

        if expect_header:
            expect_header = False
            parts = line.split(_FIELD_SEP, 5)
            if len(parts) != 6:
                continue
            sha, author_name, author_email, ts_str, parents, subject = parts
            try:
                timestamp = int(ts_str)
            except ValueError:
                timestamp = 0
            current = CommitRecord(
                sha=sha,
                author_name=author_name,
                author_email=author_email,
                timestamp=timestamp,
                subject=subject,
                is_merge=len(parents.split()) > 1,
            )
            continue

        if current is None or not line.strip():
            continue

        stat_parts = line.split("\t", 2)
        if len(stat_parts) != 3:
            continue
        added_raw, deleted_raw, file_path = stat_parts
        if added_raw == "-" or deleted_raw == "-":
            current.files.append(FileStat(path=file_path, added=0, deleted=0, is_binary=True))
        else:
            try:
                added = int(added_raw)
                deleted = int(deleted_raw)
            except ValueError:
                continue
            current.files.append(FileStat(path=file_path, added=added, deleted=deleted, is_binary=False))

    if current is not None:
        commits.append(current)

    return commits


def get_tracked_files(repo_path: Path) -> list[str]:
    """Return POSIX-normalized paths of all files tracked by Git in ``repo_path``."""
    output = run_git(repo_path, ["ls-files"])
    paths: list[str] = []
    for raw_line in output.splitlines():
        rel_path = raw_line.strip().replace("\\", "/")
        if rel_path:
            paths.append(rel_path)
    return paths


def get_tracked_files_line_counts(
    repo_path: Path,
    paths: Iterable[str] | None = None,
) -> dict[str, int]:
    """Return current line counts for specified (or all tracked) text files in ``repo_path``."""
    target_paths = list(dict.fromkeys(paths)) if paths is not None else get_tracked_files(repo_path)
    line_counts: dict[str, int] = {}

    for rel_path in target_paths:
        rel_path = rel_path.strip().replace("\\", "/")
        if not rel_path:
            continue
        full_path = repo_path / rel_path
        if not full_path.is_file():
            continue
        try:
            with full_path.open("rb") as fh:
                chunk = fh.read(8192)
                if b"\x00" in chunk:
                    continue
                count = chunk.count(b"\n")
                last_byte = chunk[-1:] if chunk else b""
                while True:
                    more = fh.read(65536)
                    if not more:
                        break
                    if b"\x00" in more:
                        count = -1
                        break
                    count += more.count(b"\n")
                    last_byte = more[-1:]
                if count == -1:
                    continue
                if last_byte and last_byte != b"\n":
                    count += 1
                line_counts[rel_path] = count
        except OSError:
            continue

    return line_counts
