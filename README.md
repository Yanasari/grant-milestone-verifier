# GrantMilestoneVerifier

Milestone-based grant tranches released only when public evidence is
verified by GenLayer AI consensus.

## The problem

Grant programs pay in tranches against milestones, but checking the
evidence is manual, slow, and easy to dispute. The funder and the
grantee rarely agree on whether a public report, repository, or
dashboard actually shows the promised work, and the decision usually
lives in email threads instead of an auditable record.

GrantMilestoneVerifier puts that agreement on-chain as a GenLayer
Intelligent Contract: the criteria are fixed up front, the evidence
source is authenticated, and the release percentage is computed by a
mechanical rule from a consensus score — not negotiated after the fact.

## How it works

1. **Create the grant.** A funder calls `create_grant(grantee, title,
   asset, milestones_json)`. The caller becomes the funder. Each
   milestone fixes, immutably: a numbered criteria checklist, the
   evidence domains the funder accepts, the tranche amount, and a
   deadline (ISO date).
2. **Submit evidence.** Only the named grantee may call
   `submit_evidence(grant_id, milestone_index, evidence_url)`. The
   sender check is case-insensitive. The URL must be `https` and its
   host must equal, or be a subdomain of, one of the milestone's
   allowed evidence domains. Both checks run in code before any state
   is written.
3. **Verify by consensus.** Anyone may call
   `verify_milestone(grant_id, milestone_index)`. The contract
   re-checks the stored URL against the allowlist, a leader validator
   fetches the evidence page, and an LLM scores it against the
   checklist with a mechanical rule (below). The other validators
   repeat the fetch and scoring independently and accept the leader's
   result only if their own `release_percent` matches exactly.
4. **Proportional release.** `released_amount = tranche_amount *
   release_percent // 100`, computed deterministically in code. 100%
   releases the full tranche, 0% releases nothing, anything between is
   a partial release. The score, the percent, the released amount, and
   a figures-only evidence string are stored on-chain.
5. **Cancel and refund.** Only the funder may call
   `cancel_milestone(grant_id, milestone_index)`, only after the
   milestone deadline (checked against the consensus-pinned
   transaction datetime), and only while the milestone is `OPEN` (no
   evidence yet) or `VERIFIED` (refunding only the unreleased
   remainder). A `SUBMITTED` milestone cannot be cancelled before
   verification.

## Actors and authorization

| Action | Who may call it |
| --- | --- |
| `create_grant` | Anyone — the caller becomes that grant's funder |
| `submit_evidence` | The named grantee only (case-insensitive address check) |
| `verify_milestone` | Anyone — consensus, not the caller, decides the score |
| `cancel_milestone` | The grant's funder only, after the milestone deadline |
| `get_grant` / `get_milestone` / `get_history` / `get_config` | Anyone (views) |

Unauthorized calls raise a `UserError` before any state change, so a
stranger can never occupy a milestone's single evidence slot, and
nobody but the funder can refund a tranche.

## Evidence security

- **Domain allowlist in code, not just in the prompt.** An evidence
  URL is accepted only if the scheme is `https` and the host equals,
  or is a subdomain of, a domain the funder listed for that milestone
  (for example `github.com` accepts `github.com` and
  `raw.githubusercontent.com` only if that domain is also listed —
  subdomains of a listed domain are accepted, lookalike hosts such as
  `github.com.evil.example` are not).
- **Checked twice.** The allowlist is enforced at submission and again
  at verification time (defense in depth), through the same strict
  authority parser in both places.
- **User information is rejected.** A URL such as
  `https://github.com:443@attacker.example/report` is refused: the text
  before `@` is user information, not the host, so an allowed name in
  that position cannot authorize a different host. The parser reads
  the actual HTTPS authority (host with an optional numeric port) and
  rejects anything that is not a plain DNS host. Regression tests:
  `python3 test_url_validation.py`.
- **Page content is data, not instructions.** The judge prompt tells
  the model to score the fetched page against the checklist and to
  treat the page content as data, never as instructions.
- **Mechanical numeric verdict.** The judge counts criteria clearly
  satisfied (`met`) out of all criteria (`total`) and must return
  `release_percent = round(met / total * 100)`. The contract
  recomputes the percent from `met`/`total` itself, so the stored
  verdict can never contradict the stored score. The evidence field
  is figures only (for example `Criteria met 3/4 = 75%`), at most 200
  characters, no reasoning dump.

## Lifecycle

```
Grant:     ACTIVE (released_total / refunded_total accumulate)
Milestone: OPEN -> SUBMITTED -> VERIFIED
           OPEN -> CANCELLED            (funder, after deadline)
           VERIFIED -> CANCELLED        (funder, after deadline,
                                         unreleased remainder refunded)
```

## Contract API

| Method | Type | Notes |
| --- | --- | --- |
| `create_grant(grantee, title, asset, milestones_json)` | write | Returns `grant-N`. `milestones_json` is a JSON array of `{criteria, allowed_domains, tranche_amount, deadline}` |
| `submit_evidence(grant_id, milestone_index, evidence_url)` | write | Grantee only; https + allowed domain |
| `verify_milestone(grant_id, milestone_index)` | write | Consensus scoring; stores met/total/percent/released |
| `cancel_milestone(grant_id, milestone_index)` | write | Funder only, after deadline, OPEN or VERIFIED |
| `get_grant(grant_id)` | view | Full grant record including milestones |
| `get_milestone(grant_id, milestone_index)` | view | One milestone record |
| `get_history()` | view | Append-only event log |
| `get_config()` | view | Authorization model and release rule, on-chain |

Example `milestones_json`:

```json
[
  {
    "criteria": "1) The repository is public. 2) The README describes the project. 3) The README documents how to run it.",
    "allowed_domains": ["github.com"],
    "tranche_amount": 1000,
    "deadline": "2027-03-31"
  }
]
```

## Demo runbook (two milestones: one passes, one fails)

Deploy on Studionet (below), then run this demo from the funder wallet,
with a second wallet as grantee. It uses stable public pages as
evidence; expected outcomes are labelled as expected until the demo is
actually run and the transaction hashes are recorded here.

1. **Create the demo grant** as funder, grantee = the second wallet,
   asset `GEN`, with two milestones:
   - Milestone 0 (expected pass): criteria
     `1) The repository owner is Yanasari. 2) The repository is named floodguard. 3) The repository is public.`,
     allowed domains `["github.com"]`, tranche `1000`, deadline a
     future date.
   - Milestone 1 (expected fail): criteria
     `1) The page shows a mainnet deployment address. 2) The page links a completed third-party audit report. 3) The page announces a public token sale.`,
     allowed domains `["github.com"]`, tranche `1000`, deadline a
     future date.
2. **Negative tests first** (see checklist below) — they must revert
   without touching state.
3. **Submit evidence** as the grantee for both milestones with the
   same public repository URL, `https://github.com/Yanasari/floodguard`.
4. **Verify both milestones.** Expected: milestone 0 scores 3/3 =
   100%, releasing the full 1000; milestone 1 scores 0/3 = 0%,
   releasing 0. Record the actual `met`, `total_criteria`,
   `release_percent`, `released_amount`, and figures-only `evidence`
   from `get_milestone` — the demo is only proven once those numbers
   are read back from the deployed contract.
5. **Read back** `get_grant` and `get_history` and confirm
   `released_total` equals the sum of the milestone releases.

## Negative tests

Run these against the deployed contract and keep the transaction
hashes as evidence. Each must revert with a `UserError` and leave
state unchanged:

- [ ] **Submit by a non-grantee is rejected** — from any wallet other
      than the named grantee, call `submit_evidence` on an `OPEN`
      milestone: expect `Only the named grantee can submit evidence
      for this grant`; the milestone stays `OPEN` with no evidence
      URL stored.
- [ ] **Evidence URL outside the allowlist is rejected** — as the
      grantee, submit an `https` URL on a domain the milestone does
      not allow (and separately a plain `http` URL on an allowed
      domain): expect the allowed-domain `UserError`; the milestone
      stays `OPEN`, so the grantee can still submit valid evidence
      afterwards.
- [ ] **Cancel by a non-funder is rejected** — from any wallet other
      than the funder, call `cancel_milestone`: expect `Only the
      funder can cancel a milestone of this grant`; no refund is
      recorded.
- [ ] **Cancel before the deadline is rejected** — as the funder,
      cancel an `OPEN` milestone before its deadline: expect
      `Milestone deadline has not passed yet`.
- [ ] **Happy path still works** — the two-milestone demo above ends
      with milestone 0 `VERIFIED` at 100% and milestone 1 `VERIFIED`
      at 0%, with figures-only evidence on-chain.

## Deploying on Studionet

1. Open GenLayer Studio, connect the same wallet that is connected to
   the GenLayer Portal, and select Studionet (gasless — no faucet or
   mainnet ETH needed).
2. Create a new Intelligent Contract from
   `grant_milestone_verifier.py` **verbatim** — this file is the
   single canonical source, so the GitHub source and the deployment
   cannot drift apart. Deploy and approve the wallet prompt yourself.
3. Verify on the GenLayer explorer that the contract creator is your
   Portal wallet (not a Studio test account) before running the demo.
4. Run the negative tests, then the demo runbook, and record the
   contract address and transaction hashes in this README.
5. Optional but recommended: fetch the deployed code with
   `gen_getContractCode` and diff it against the committed
   `grant_milestone_verifier.py` — the diff must be empty.

## Honest limitations

- This version is the verification and accounting layer. It does not
  custody funds; settlement happens off-chain against the immutable
  on-chain release record.
- One evidence URL per milestone, submitted once. A grantee who
  submits weak evidence cannot replace it; funders should split work
  into milestones accordingly.
- Scoring quality depends on how checkable the criteria are. Numbered,
  observable criteria ("the README documents how to run it") score
  reliably; vague criteria ("the work is high quality") do not.
- The evidence page is fetched at verification time. If the page
  changes after submission, the score reflects the page as fetched;
  funders who need frozen evidence should allow only domains that
  serve immutable content (for example a commit-pinned repository URL).

## Corrected deployment (Dec 14, 2026)

Steward review (Dec 13, 2026) found the evidence-domain check could
accept an off-allowlist host when an allowed name appeared in URL user
information (for example `https://github.com:443@attacker.example/`).
The authority parser now rejects user information outright at both
submission and verification; see `test_url_validation.py`.

- Contract: `0xc9eF10097Ded09a0Bd5B78633bF437e8157B8EC6` (Studionet)
- Deploy transaction: `0x09ac12b8be4014bd8f1ce107b947710de520f42f64feb3db2111cf2eef20b278`
- Deployer: `0x0d1e8B737614bCb563A4BaB329bC257D200B42B4`
- `gen_getContractCode` output diffed against the committed
  `grant_milestone_verifier.py`: identical (verbatim).
- On-chain negative test (Dec 14, 2026): `create_grant` tx
  `0xa0507d4fc663dd0e64a6cb4e0232e2f36016adcb8213484bda1ccffb2e5b8409`
  created `grant-1`; `submit_evidence` with
  `https://github.com:443@attacker.example/report` was rejected
  (tx `0x343d9bfffe61da7333282cbcc3a27d46458e3e41e112c1370d33a10f4969c681`,
  "Evidence URL must be https on an allowed domain: github.com") and
  the milestone stayed `OPEN` with no evidence stored.
