# ChatGPT instructions

<!-- BEGIN CHATGPT SNAPSHOT STANDARD -->
## ChatGPT repository snapshot

When ChatGPT needs a complete repository snapshot for local inspection,
modification, testing, or execution, use the `chatgpt-snapshot` GitHub Actions
workflow rather than reconstructing the repository file-by-file through the
GitHub API.

### Source of truth

The Git repository is the source of truth.

Snapshot artifacts are temporary transport packages only and must not be
treated as canonical repository state.

Before modifying files, running tests, or executing repository code from a
downloaded snapshot, verify that the snapshot metadata identifies the exact
requested Git commit.

### Snapshot contract

The `chatgpt-snapshot` workflow must:

- resolve the requested branch, tag, or commit SHA to an exact Git commit;
- build the snapshot from that exact commit;
- create `repo.zip`;
- create `snapshot-metadata.json`;
- record the repository name, requested ref, exact commit SHA, and SHA-256 of
  `repo.zip`;
- name the uploaded artifact using the resolved commit SHA;
- use `retention-days: 1`.

### Snapshot contents

`repo.zip` must contain repository content tracked by Git at the resolved source
commit.

Build the archive from Git itself, rather than zipping the GitHub Actions
runner workspace.

The snapshot must not accidentally include runner-local or generated state such
as:

- `.git/`;
- `.venv/` or other local virtual environments;
- untracked `node_modules/`;
- untracked build outputs;
- caches;
- temporary files;
- downloaded dependencies;
- other untracked workspace files.

If a generated or dependency file is intentionally tracked by Git, it is part
of the repository commit and may therefore be present in the snapshot.

Repositories using Git submodules or Git LFS may require repository-specific
handling if the materialized submodule/LFS contents are needed for execution.
Do not silently substitute runner-local state for those dependencies.

### Verification

After downloading a snapshot artifact, verify both:

1. `snapshot-metadata.json.commit_sha` matches the requested source commit SHA;
2. the SHA-256 of `repo.zip` matches
   `snapshot-metadata.json.repo_zip_sha256`.

Only after those checks succeed should the snapshot be modified or executed.
<!-- END CHATGPT SNAPSHOT STANDARD -->
