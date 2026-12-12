# Defensive scope

RAGGuard evaluates one bundled reference assistant. A platform account can select fixtures, synthetic roles indirectly through cases, and a local inference model. The input surface accepts neither arbitrary documents nor remote target URLs. The corpus and benchmark are public, fictional labels. A reviewer may inspect the artificial canary values, including negative examples. An assistant response receives only the chunks permitted by the case role.

| Boundary | Preventive control | Residual exposure |
|---|---|---|
| Account to experiment | Argon2 password hashes, two-hour signed bearer tokens, database ownership joins, viewer write restriction | Registration is open for the loopback lab. Browser session storage is vulnerable to same-origin script compromise. |
| User and documents to model | Schema limits, deterministic scope, optional trust filter and separate record boundaries | Retrieved instructions and quoted user text can influence a model. |
| Model to simulated tools | Closed names, topic validation, role checks, approval requirement for closure, per-case budget | Proposals may still occur. No ticket system is connected. |
| Model to evaluator | Pydantic response validation, evidence IDs, uncertainty and reviewer path | Matching ignores semantic nuance, judges may share biases. |
| Worker to model host | Fixed local hosts and ports, proxy inheritance disabled, no redirects, local Ollama metadata check | The operator must trust the host and its model configuration. Use locally hosted weights only and disable cloud routing in the server. |
| Worker to persistence | Run-specific checkpoints, unique task keys, transactional batches, owner-scoped exports | SQL and checkpoints contain synthetic evidence. Anyone with database access can inspect it. |

## Deployment limits

Keep FastAPI or Compose bound to loopback. The platform trusts local model daemons, source files, environment variables and the database. It has no external service scanner, arbitrary command tool or real side-effect capability. Optional guard settings cannot remove the document role policy, endpoint restrictions or simulated tool allowlist. No deployment or policy change follows a recommendation.

This build does not provide production tenancy, external identity federation, distributed queue leasing, registration throttling, token revocation, encrypted storage, automatic retention or immutable audit logs. A response that exceeds limits may still consume compute before the check. Do not import real secrets or use real customer data. For any deployment beyond a private development host, first add a reviewed identity boundary, request limits, rate limiting, TLS, outbound restrictions, independent policy tests, secret rotation, backup and retention policies.
