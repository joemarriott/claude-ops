# Copilot status feed (owner, 2026-12-06)

Goal: Microsoft Copilot reads our status reliably, read-only. Claude workers develop; Copilot coordinates.

## Why not the GitHub API or the Microsoft 365 GitHub connectors

- Copilot's direct calls to `api.github.com` are unauthenticated. GitHub limits those per IP address, and the
  limit is low (the search API lower still), so calls from shared Microsoft addresses fail or expire. (Likely
  cause; not proven.) A private repository returns nothing at all without a token.
- The GitHub Cloud Issues and Pull Requests connectors index whole GitHub organisations. claude-ops belongs to
  the personal account `joemarriott`, not an organisation, so it cannot be served by them even once their
  access problem is fixed. The two connectors stay useful for the HyptNetik and infinitron-com repositories.

## Mechanism (no new system)

1. The existing heartbeat (`ops_machine.py heartbeat`, issue "[status] AI-DEV", rewritten every 15 minutes)
   now starts with a "Snapshot (read this first)" section: decisions waiting with links, and open and draft
   pull requests for all five repositories. A failed read says "unknown", never zero.
2. A Power Automate flow "Copilot status mirror" (every 15 minutes) reads that issue with an authenticated
   HTTP GET and writes its body to a file `status.md` in a SharePoint document library the owner can open.
   It also copies `rules/standing-rules.md` and `decisions/README.md` (changed rarely) into the same folder.
3. Copilot reads those files through Microsoft 365 as the owner. No GitHub call, no rate limit, and it keeps
   working when claude-ops is private.

## Owner step (the only one)

Create a fine-grained GitHub token on the `joemarriott` account: repository `claude-ops` only, permission
"Issues: read" and "Contents: read" (nothing else). Put it only in the flow's HTTP action header, never in
a repository or chat. Claude builds the flow in Power Automate once that exists. Do this before making claude-ops
private; the existing "Decisions waiting check" flow needs the same token in its HTTP step at that point.

## Acceptance

Ask Copilot "status": it quotes the Snapshot section from `status.md` with a time under 20 minutes old.
