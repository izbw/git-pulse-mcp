"""Pytest fixtures creating deterministic temporary Git repositories."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


def _git(repo: Path, *args: str, author_name: str = "Alice", author_email: str = "alice@example.com") -> None:
    env = {
        "GIT_AUTHOR_NAME": author_name,
        "GIT_AUTHOR_EMAIL": author_email,
        "GIT_COMMITTER_NAME": author_name,
        "GIT_COMMITTER_EMAIL": author_email,
    }
    full_env = {**os.environ, **env}
    res = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=full_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr or res.stdout}")


def _commit_files(
    repo: Path,
    files: dict[str, str],
    message: str,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
) -> None:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", ".", author_name=author_name, author_email=author_email)
    _git(repo, "commit", "-m", message, author_name=author_name, author_email=author_email)


@pytest.fixture
def empty_repo(tmp_path: Path) -> Path:
    """Create an initialized Git repository with zero commits."""
    repo = tmp_path / "empty_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Alice")
    _git(repo, "config", "user.email", "alice@example.com")
    return repo


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    """Create a realistic Git repository covering hotspots, coupling, lockfile noise, hygiene, and bus factor."""
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Alice")
    _git(repo, "config", "user.email", "alice@example.com")

    # 1. Initial core, coupled files, and noisy lockfile (Alice)
    _commit_files(
        repo,
        {
            "README.md": "# Sample Repo\n",
            "pnpm-lock.yaml": "\n".join(f"pkg-{i}: 1.0.{i}" for i in range(120)) + "\n",
            "src/core.py": "\n".join(f"line_{i} = {i}" for i in range(40)) + "\n",
            "src/api.py": "def get_user():\n    return {}\n",
            "src/schema.py": "USER_FIELDS = ['id']\n",
        },
        "feat(core): initialize core, api and schema",
        author_name="Alice",
        author_email="alice@example.com",
    )

    # 2-4. Repeated co-changes of api.py + schema.py + core.py + lockfile (Bob & Alice)
    _commit_files(
        repo,
        {
            "pnpm-lock.yaml": "\n".join(f"pkg-{i}: 1.1.{i}" for i in range(160)) + "\n",
            "src/core.py": "\n".join(f"line_{i} = {i * 2}" for i in range(55)) + "\n",
            "src/api.py": "def get_user():\n    return {'id': 1}\n",
            "src/schema.py": "USER_FIELDS = ['id', 'name']\n",
        },
        "feat(api): add user name field",
        author_name="Bob",
        author_email="bob@example.com",
    )
    _commit_files(
        repo,
        {
            "pnpm-lock.yaml": "\n".join(f"pkg-{i}: 1.2.{i}" for i in range(200)) + "\n",
            "src/core.py": "\n".join(f"line_{i} = {i * 3}" for i in range(70)) + "\n",
            "src/api.py": "def get_user():\n    return {'id': 1, 'email': 'a@b.c'}\n",
            "src/schema.py": "USER_FIELDS = ['id', 'name', 'email']\n",
        },
        "fix(api): return email in user payload",
        author_name="Bob",
        author_email="bob@example.com",
    )
    _commit_files(
        repo,
        {
            "pnpm-lock.yaml": "\n".join(f"pkg-{i}: 1.3.{i}" for i in range(240)) + "\n",
            "src/core.py": "\n".join(f"line_{i} = {i * 4}" for i in range(85)) + "\n",
            "src/api.py": "def get_user():\n    return {'id': 1, 'role': 'admin'}\n",
            "src/schema.py": "USER_FIELDS = ['id', 'name', 'email', 'role']\n",
        },
        "wip",
        author_name="Alice",
        author_email="alice@example.com",
    )

    # 5-8. Single-author payments module (4 commits all by Charlie -> high bus factor risk)
    for idx in range(1, 5):
        _commit_files(
            repo,
            {
                "payments/gateway.py": f"VERSION = {idx}\ndef charge(amount):\n    return amount * {idx}\n",
                "src/core.py": "\n".join(f"line_{i} = {i + idx}" for i in range(90 + idx)) + "\n",
            },
            "update" if idx == 2 else f"feat(payments): iteration {idx}",
            author_name="Charlie",
            author_email="charlie@example.com",
        )

    # 9. Bulk commit touching 25 files (must be skipped by logical coupling filter)
    bulk_files = {f"generated/file_{i:02d}.txt": f"generated content {i}\n" for i in range(25)}
    _commit_files(
        repo,
        bulk_files,
        "chore: generate 25 fixture files",
        author_name="Alice",
        author_email="alice@example.com",
    )

    return repo
