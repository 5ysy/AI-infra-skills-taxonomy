---
name: access-policy-reviewer
description: Use when AI infrastructure access policies, RBAC, IAM bindings, service accounts, or compliance controls are in scope for security work.
---

# Access Policy Reviewer

## Overview

Reviews access control policies across AI infrastructure to identify over-permissioned
accounts, policy gaps, and compliance violations. Applies the principle of least privilege
systematically and produces actionable remediation plans with prioritized findings.

AI infrastructure presents unique access control challenges: GPU resource isolation,
model artifact protection (proprietary IP), training data boundaries, and service account
proliferation in ML pipeline orchestration.

## When to Use

**Use this skill when:**

- Conducting a periodic security or compliance audit of AI infrastructure
- Verifying permissions after new team onboarding or org restructuring
- Performing post-incident access review after a security event
- Running a pre-launch security review before production deployment
- Investigating suspicious access patterns or unauthorized resource usage
- Preparing for SOC2, HIPAA, or internal compliance certification
- Reviewing access after infrastructure changes (new namespaces, clusters)

**Do NOT use this skill for:**

- Runtime security monitoring or alerting (use runtime security tools)
- Intrusion detection or active threat response (use incident response workflows)
- Network penetration testing (use dedicated pentest methodologies)
- Application-level authorization logic review (use application security review)

## Inputs

Gather the following before starting the review. Missing inputs should be flagged as
gaps in the audit scope, not silently skipped.

### 1. RBAC Configurations

- **Kubernetes:** ClusterRoles, Roles, ClusterRoleBindings, RoleBindings
- **Cloud IAM:** AWS IAM policies/roles, GCP IAM bindings, Azure RBAC assignments
- **Custom RBAC:** Any application-level role systems (MLflow, Kubeflow, etc.)

```bash
# Kubernetes collection commands
kubectl get clusterroles -o yaml
kubectl get clusterrolebindings -o yaml
kubectl get roles --all-namespaces -o yaml
kubectl get rolebindings --all-namespaces -o yaml
```

### 2. Service Account Inventory

- All service accounts with their bindings and namespace assignments
- Token automount status for each service account
- Last usage timestamps where available

```bash
kubectl get serviceaccounts --all-namespaces -o yaml
# Check for automounted tokens
kubectl get pods --all-namespaces -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}: automount={.spec.automountServiceAccountToken}{"\n"}{end}'
```

### 3. Namespace and Tenant Structure

- Namespace inventory with labels and annotations
- ResourceQuota and LimitRange per namespace
- Tenant isolation model documentation

### 4. Network Policies

- Kubernetes NetworkPolicy resources
- Service mesh configuration (Istio AuthorizationPolicy, mTLS settings)
- Ingress/egress rules and defaults

### 5. Data Access Boundaries

- Training data storage access (S3 buckets, GCS, PVCs)
- Model artifact repositories and their access controls
- Secrets and credentials inventory (external secret stores, K8s secrets)
- Feature store access policies

### 6. Compliance Requirements

- Applicable frameworks: SOC2, HIPAA, PCI-DSS, internal policy
- Previous audit findings and remediation status

## The Process (Phased Workflow)

### Phase 1 — Inventory and Mapping

**Goal:** Build a complete picture of who can access what.

**Steps:**

1. **Enumerate all identities:**
   - Users (human accounts with cluster access)
   - Service accounts (automated workload identities)
   - Groups (LDAP, OIDC, or cloud IAM groups)
   - External identities (CI/CD systems, partner access)

2. **Map permissions to resources:**
   - For each identity, resolve the effective permission set
   - Account for role aggregation and inheritance chains
   - Document ClusterRole → ClusterRoleBinding → Subject mappings
   - Document Role → RoleBinding → Subject mappings per namespace

3. **Trace inheritance chains:**
   - Group memberships that grant implicit permissions
   - Aggregated ClusterRoles (labels-based aggregation in K8s)
   - Cloud IAM role inheritance through org/folder/project hierarchy

4. **Identify stale accounts:**
   - Service accounts with no pods referencing them
   - Users with no recent API server audit log entries (>90 days)
   - RoleBindings referencing deleted subjects

**Output:** Identity inventory table:

| Identity | Type | Namespace | Roles | Last Active | Status |
|----------|------|-----------|-------|-------------|--------|
| data-scientist-a | User | ml-training | job-creator, pod-reader | 2025-01-15 | Active |
| pipeline-sa | ServiceAccount | ml-pipeline | cluster-admin | 2025-01-20 | Over-permissioned |
| former-intern | User | default | namespace-admin | 2024-06-01 | Stale |

### Phase 2 — Least Privilege Analysis

**Goal:** Identify every permission that exceeds what is actually needed.

**Steps:**

1. **Compare granted vs. observed usage:**
   - Cross-reference RBAC grants with audit log API calls
   - Identify permissions granted but never exercised
   - Flag accounts that only read but have write permissions

2. **Detect over-permissioned accounts:**
   - `cluster-admin` bound to non-admin users
   - Wildcard verbs (`*`) or wildcard resources (`*`) in roles
   - `pod/exec` and `pod/attach` granted beyond operations teams
   - Secret read access broader than the account's namespace scope

3. **Identify wildcard and broad permissions:**
   ```yaml
   # FINDING: Overly broad — grants all verbs on all resources
   rules:
   - apiGroups: ["*"]
     resources: ["*"]
     verbs: ["*"]
   ```
   Every wildcard must be justified or replaced with explicit grants.

4. **Check privilege escalation paths:**
   - Can the identity create or modify Roles/ClusterRoles? (can self-grant)
   - Can the identity create RoleBindings? (can bind existing powerful roles)
   - Can the identity modify service accounts or their tokens?
   - Can the identity exec into privileged pods? (container escape → node access)
   - Can the identity create pods with hostPath, hostPID, hostNetwork?

   Escalation chain: `create pods → mount hostPath / → read node filesystem → kubelet creds → cluster-admin`

5. **Review pod security context permissions:**
   - Pods running as root without justification
   - Pods with privileged security context
   - Missing PodSecurity admission (Baseline/Restricted)
   - Capabilities beyond the minimum set

**Output:** Findings list with severity for each over-permission discovered.

### Phase 3 — Isolation Verification

**Goal:** Confirm that boundaries between teams, workloads, and data are enforced.

**Steps:**

1. **Namespace isolation:**
   - Verify that team A's identities cannot access team B's namespace resources
   - Check for cross-namespace RoleBindings that break isolation
   - Validate that ClusterRoles used in namespace-scoped bindings don't leak

2. **Network policy coverage:**
   - Confirm a default-deny ingress/egress policy per namespace
   - Verify allowed traffic paths match documented architecture
   - Check for namespaces with zero NetworkPolicy resources (fully open)

3. **Secret isolation:**
   - Model weights and API keys scoped to owning namespace only
   - External secret operator configured with namespace-scoped stores
   - No cross-namespace secret access unless explicitly justified

4. **GPU access isolation:**
   - ResourceQuota enforces GPU limits per namespace/team
   - No shared GPU access across trust boundaries without policy
   - GPU scheduling plugins (e.g., MIG, time-slicing) configured with isolation

5. **Service mesh verification (if present):**
   - mTLS enforced (STRICT mode, not PERMISSIVE)
   - AuthorizationPolicy denies by default
   - Service-to-service communication matches documented architecture

**Output:** Isolation matrix showing boundary status:

| Boundary | Mechanism | Status | Gaps |
|----------|-----------|--------|------|
| team-a ↔ team-b | RBAC + NetworkPolicy | Partial | Missing egress deny-all |
| training ↔ serving | Namespace + NetworkPolicy | Complete | None |
| secrets scope | RBAC | Gap | SA reads across namespaces |

### Phase 4 — Compliance Gap Analysis

**Goal:** Map the actual access posture against applicable compliance requirements.

**Steps:**

1. **Map controls to requirements:**

   **SOC2 Trust Services Criteria:**
   | Control | Requirement | Evidence Source |
   |---------|-------------|-----------------|
   | CC6.1 | Logical access security | RBAC configs, IAM policies |
   | CC6.2 | Credentials management | Service account token rotation |
   | CC6.3 | Role-based access | Role definitions, binding inventory |
   | CC6.6 | External access restrictions | Network policies, ingress config |
   | CC7.2 | System monitoring | Audit log configuration |

   **HIPAA Security Rule (if applicable):**
   | Control | Requirement | Evidence Source |
   |---------|-------------|-----------------|
   | 164.312(a) | Access controls | RBAC, MFA status |
   | 164.312(b) | Audit controls | Audit log coverage |
   | 164.312(c) | Integrity controls | Admission controllers, image signing |
   | 164.312(d) | Authentication | Identity provider config, MFA |

2. **Identify gaps:**
   - Required controls that have no implementation
   - Implemented controls that lack sufficient evidence
   - Controls that are partially implemented (document what's missing)

3. **Generate audit evidence:**
   - Collect configuration exports as evidence artifacts
   - Document the review date, scope, and methodology
   - Note any areas excluded from the review and justification

**Output:** Compliance status matrix with evidence references and gap descriptions.

### Phase 5 — Remediation Plan

**Goal:** Produce a prioritized, actionable plan to close identified gaps.

**Severity classification:**

| Severity | Criteria | SLA |
|----------|----------|-----|
| Critical | Privilege escalation paths, cluster-admin on non-admin accounts | 24-48 hours |
| High | Over-permissioned service accounts, wildcard permissions, missing isolation | 1-2 weeks |
| Medium | Missing audit logging, incomplete network policies, stale accounts | 1 month |
| Low | Minor policy gaps, documentation issues, non-standard naming | Next sprint |

**Steps:**

1. **Prioritize findings by risk:**
   - Critical: Anything enabling privilege escalation or full cluster compromise
   - High: Over-permissions that could lead to data exfiltration or cross-tenant access
   - Medium: Monitoring and audit gaps that reduce detection capability
   - Low: Hygiene issues and best-practice deviations

2. **Produce specific remediation steps per finding:**
   Each finding entry must include:
   - Exact resources to modify (role name, binding name, namespace)
   - The specific change required (remove verb, scope to namespace, delete binding)
   - Validation command to confirm the fix
   - Rollback procedure if the change breaks workloads

3. **Estimate effort:**
   - Low: Config change, < 1 hour, no workload impact
   - Medium: Role restructuring, 1-4 hours, requires testing
   - High: Architecture change, 1+ days, requires coordination

4. **Assign ownership:**
   - Platform team: RBAC changes, network policies
   - Application team: Service account scoping, pod security
   - Security team: Compliance evidence, audit configuration
   - Management: Policy approval, exception sign-off

## Output Format

The final report follows this structure:

### Executive Summary

```
Review Date:     YYYY-MM-DD
Scope:           [clusters, namespaces, cloud accounts reviewed]
Total Identities: N users, N service accounts, N groups
Findings:        N critical, N high, N medium, N low
Compliance:      [frameworks assessed and overall status]
```

### Findings Table

| ID | Severity | Category | Description | Affected | Remediation |
|----|----------|----------|-------------|----------|-------------|
| F-001 | Critical | Privilege Escalation | Users can create ClusterRoleBindings | user-a, user-b | Remove `create` verb on `clusterrolebindings` |
| F-002 | High | Over-Permission | Data scientists have cluster-admin | 8 accounts | Create namespace-scoped `ml-job-runner` role |
| F-003 | Medium | Stale Account | Inactive SAs with active bindings | 5 SAs | Delete SAs and associated bindings |

### Compliance Status Matrix

| Requirement | Status | Evidence | Gap |
|-------------|--------|----------|-----|
| CC6.1 Logical Access | Partial | RBAC export, IAM snapshot | 3 over-permissioned accounts |
| CC6.3 Role-Based | Pass | Role definitions documented | — |
| 164.312(a) Access Controls | Fail | — | No MFA on cluster access |

### Remediation Plan

| Finding | Action | Owner | Effort | Deadline |
|---------|--------|-------|--------|----------|
| F-001 | Create scoped role, rebind, remove old ClusterRoleBinding | Platform | Medium | 48h |
| F-002 | Define `ml-job-runner` role, migrate bindings, verify | Platform + ML | Medium | 2 weeks |
| F-003 | Delete SAs: `old-pipeline-sa`, `test-sa-3`, ... | Platform | Low | 1 week |

## Examples

### Example: Training Cluster Access Review

**Context:** A shared Kubernetes cluster runs ML training workloads for three teams.

**Phase 1 result — Inventory:**
- 45 human users across 3 teams
- 12 service accounts for ML pipelines
- 5 cluster-scoped roles, 8 namespace-scoped roles

**Phase 2 result — Key findings:**

**F-001 (Critical):** 8 data scientists have `cluster-admin` via a legacy ClusterRoleBinding.
They only need namespace-scoped access to create Jobs, read Pods, and view logs.

```yaml
# Current state (BAD)
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: data-scientists-admin
subjects:
- kind: Group
  name: data-scientists
roleRef:
  kind: ClusterRole
  name: cluster-admin

# Remediated state (GOOD)
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: ml-job-runner
  namespace: ml-training
rules:
- apiGroups: ["batch"]
  resources: ["jobs"]
  verbs: ["create", "get", "list", "watch", "delete"]
- apiGroups: [""]
  resources: ["pods", "pods/log"]
  verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: data-scientists-job-runner
  namespace: ml-training
subjects:
- kind: Group
  name: data-scientists
roleRef:
  kind: Role
  name: ml-job-runner
```

**F-002 (High):** ML pipeline SA `pipeline-runner` has secret read across all namespaces.
Needs only `ml-pipeline` namespace. Remediation: namespace-scoped Role with `resourceNames`.

**F-003 (Medium):** Three service accounts unreferenced by pods for 120+ days with active
write-permission RoleBindings.

**Phase 3 result — Isolation check:**
- Namespace isolation: PASS for team boundaries
- Network policies: PARTIAL — `ml-training` namespace has no default-deny
- GPU ResourceQuota: PASS — each team limited to allocated GPU count

**Remediation summary:**
1. Remove `data-scientists-admin` ClusterRoleBinding, apply `ml-job-runner` Role+Binding (48h)
2. Scope `pipeline-runner` SA to namespace, restrict to named secrets (1 week)
3. Delete stale SAs and their bindings (1 week)
4. Add default-deny NetworkPolicy to `ml-training` namespace (1 week)
5. Verify all changes with `kubectl auth can-i` checks (included in each step)

```bash
# Verification after remediation
kubectl auth can-i create jobs -n ml-training --as=user:data-scientist-a  # should: yes
kubectl auth can-i get secrets -n kube-system --as=user:data-scientist-a  # should: no
kubectl auth can-i '*' '*' --as=system:serviceaccount:ml-pipeline:pipeline-runner  # should: no
```

## Key Principles

- **Least privilege is the default** — every permission above the minimum must have a
  documented justification. "We might need it later" is not a justification.

- **Privilege escalation paths are critical findings** — always trace indirect paths to
  admin access. An account that can create Roles and RoleBindings can grant itself anything.

- **Stale accounts are attack surface** — disable or delete accounts with no recent activity.
  Dormant service accounts with active tokens are a common compromise vector.

- **Network isolation is as important as RBAC** — RBAC prevents API-level access but
  network policies prevent data-plane communication. Defense in depth requires both.

- **Compliance is evidence-based** — a control without evidence is a gap. If you cannot
  export the configuration and demonstrate the control, it does not satisfy the requirement.

- **Service account tokens are credentials** — disable automounting unless explicitly needed.
  Use projected service account tokens with audience and expiry where possible.

- **Review is not one-time** — access policies drift. Schedule recurring reviews.

## Domain Knowledge

### Kubernetes RBAC Hierarchy

```
ClusterRole (cluster-wide permissions)
  └─ ClusterRoleBinding (grants ClusterRole to subjects cluster-wide)
  └─ RoleBinding (grants ClusterRole scoped to a single namespace)

Role (namespace-scoped permissions)
  └─ RoleBinding (grants Role to subjects in that namespace)
```

A ClusterRole bound via a RoleBinding is scoped to the RoleBinding's namespace. This is
a common and useful pattern for reusable role definitions.

### Common Over-Permission Patterns

| Pattern | Risk | Fix |
|---------|------|-----|
| `cluster-admin` on non-admin users | Full cluster compromise | Namespace-scoped roles |
| `pods/exec` everywhere | Container escape, data theft | Restrict to ops team, specific namespaces |
| `secrets` read across namespaces | Credential theft, cross-tenant access | Namespace-scoped, `resourceNames` where possible |
| Wildcard verbs `["*"]` | Grants future API verbs automatically | Enumerate explicit verbs |
| `create` on `roles` + `rolebindings` | Self-grant any permission | Restrict to platform admins only |

### Service Account Security

- **Token automounting:** Disabled by default on ServiceAccount or Pod spec
  ```yaml
  automountServiceAccountToken: false
  ```
- **Projected tokens:** Preferred over legacy static tokens — include audience and expiry
- **Workload identity:** Use cloud-native workload identity (GKE Workload Identity, EKS IRSA,
  AKS Workload Identity) instead of static cloud credentials in secrets

### GPU Access Control

- Primary mechanism: `ResourceQuota` with `nvidia.com/gpu` limits per namespace
- MIG (Multi-Instance GPU) partitions for finer isolation on A100/H100
- Time-slicing provides concurrency but not memory isolation — document the risk
- NVIDIA GPU Operator `ClusterPolicy` controls device plugin and driver behavior

### Pod Security Standards

| Level | Description | Use Case |
|-------|-------------|----------|
| Privileged | No restrictions | System components only |
| Baseline | Prevents known escalations | General workloads |
| Restricted | Hardened, minimal capabilities | Sensitive workloads, multi-tenant |

Enforce via PodSecurity admission controller (built-in since K8s 1.25) or OPA/Gatekeeper.

### Policy Enforcement Beyond RBAC

- **OPA/Gatekeeper:** Custom policies for image registries, required labels, prohibited
  host mounts, required resource limits, network policy existence per namespace
- **Service Mesh (Istio):** PeerAuthentication (STRICT mTLS), AuthorizationPolicy
  (service-to-service L7 ACL), RequestAuthentication (JWT). Default deny at mesh level.

### Audit Logging

K8s API server audit levels: None, Metadata, Request, RequestResponse. Ensure coverage of:
- RBAC modification events (create/update/delete on roles and bindings)
- Secret access, pod exec/attach events, authentication failures

### Compliance Quick Reference

**SOC2:** CC6.1 (logical access), CC6.2 (credential management), CC6.3 (role-based access),
CC6.6 (external access restrictions), CC7.2 (monitoring)

**HIPAA:** 164.312(a) (access controls), 164.312(b) (audit controls),
164.312(c) (integrity), 164.312(d) (authentication)

## Related Skills

- Use `ai-infra-oncall-copilot` when an access issue is part of an active incident and severity or communication is unclear.
- Use `serving-incident-triage` when policy changes break customer-facing inference availability.
- Use `scheduler-diagnoser` when RBAC, quota, namespace, or policy changes cause jobs to remain pending.
- Use `gpu-cost-attributor` when suspicious access or poor tagging affects spend attribution and tenant accountability.
- Use dedicated incident response or security tooling when there is active compromise, intrusion, or live threat containment.

## Common Mistakes

- Reviewing role names instead of effective permissions after bindings, groups, inheritance, and aggregation are resolved.
- Treating `cluster-admin`, wildcard verbs, and cross-namespace secret access as acceptable without written justification.
- Ignoring privilege escalation paths through role binding, pod creation, hostPath, service account tokens, or `pods/exec`.
- Producing compliance status without exportable evidence and scope boundaries.
- Removing permissions without a validation command and rollback plan for affected workloads.
- Reporting gaps without severity, owner, deadline, and confidence.

## Quality Checklist

- [ ] Effective permissions are mapped from identities to resources, including inheritance and group membership.
- [ ] Findings include severity, affected identities/resources, evidence, confidence, and blast radius.
- [ ] Least-privilege recommendations include exact RBAC/IAM changes and validation commands.
- [ ] Compliance mapping cites evidence source or explicitly marks the control as a gap.
- [ ] Remediation plan includes owner, effort, deadline, rollback, and exception handling.
- [ ] Missing logs, stale inventory, or excluded systems are documented as audit scope limitations.
