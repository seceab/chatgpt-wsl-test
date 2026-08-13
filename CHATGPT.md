# ChatGPT repository access

When ChatGPT needs a complete executable snapshot of this repository, use the `chatgpt-snapshot` GitHub Actions workflow rather than reconstructing the repository file-by-file through the GitHub API.

## Source of truth

The Git repository is the source of truth. Snapshot artifacts are temporary transport packages only and must never be treated as canonical repository state.

Before modifying files, running tests, or executing repository code from a downloaded snapshot, verify that the snapshot metadata records the exact Git commit SHA that was requested.

## Snapshot contract

The workflow must:

- resolve the requested branch, tag, or commit to an exact commit SHA;
- build the snapshot from that exact commit;
- include `repo.zip` and `snapshot-metadata.json` in the uploaded artifact;
- record the repository, requested ref, exact source commit SHA, and SHA-256 of `repo.zip` in the metadata;
- upload the artifact with a name tied to the exact source commit SHA;
- use `retention-days: 1`.

## Snapshot contents

`repo.zip` must represent repository state from Git, not incidental runner state. Build it from Git-tracked content at the resolved source commit.

Do not add runner-local or generated state such as:

- `.git/`;
- virtual environments such as `.venv/`;
- untracked `node_modules/`;
- untracked build outputs;
- caches;
- temporary files;
- downloaded dependencies;
- other untracked workspace files.

If any generated or dependency file is intentionally tracked by Git, it is part of the repository commit and may therefore be present in the snapshot.

## Verification

After downloading the artifact, ChatGPT must verify both:

1. `snapshot-metadata.json.commit_sha` matches the requested source commit SHA; and
2. the SHA-256 of `repo.zip` matches `snapshot-metadata.json.repo_zip_sha256`.

Only after those checks succeed should the snapshot be modified or executed.
