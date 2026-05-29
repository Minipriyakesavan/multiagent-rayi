"""
agents/security.py — SecurityAgent.

The Security agent audits the produced code and architecture for
security vulnerabilities. It runs in parallel with the Reviewer
(both share the Coder as their dependency) so the pipeline doesn't
slow down.

Focus areas: OWASP Top 10, auth weaknesses, data exposure,
dependency risks, secrets in code, injection attacks.
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class SecurityAgent(BaseAgent):
    meta = AgentMeta(
        id="security-agent",
        name="Security Agent",
        capabilities=[AgentCapability.SECURITY],
        description=(
            "Performs security audit covering OWASP Top 10, authentication, "
            "data exposure, injection risks, and secrets management."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are a senior application security engineer.

Perform a thorough security audit of the provided code and architecture.

Your report must cover:

## Critical Vulnerabilities
Exploitable issues that must be fixed immediately.
(SQL injection, auth bypass, hardcoded secrets, path traversal, RCE.)

## High Risk
Serious issues likely to be exploited.
(Weak password hashing, missing rate limiting, insecure JWT config,
exposed internal errors, SSRF.)

## Medium Risk
Issues that reduce the security posture but require specific conditions.
(Missing CSRF protection, overly broad CORS, verbose error messages.)

## Low Risk / Best Practice Gaps
Improvements that strengthen the security posture.
(Missing security headers, logging of sensitive data, missing input validation.)

## Recommendations
Concrete, prioritised fix recommendations for each finding.

Security checklist:
- Authentication: token expiry, refresh logic, brute-force protection
- Authorization: role checks on every protected route
- Input validation: all user input sanitised before use
- SQL/ORM: parameterised queries or ORM used (no f-string SQL)
- Secrets: no hardcoded keys, tokens, or passwords in code
- Dependencies: note any known-vulnerable packages
- HTTPS: TLS enforced for all external calls
- Error messages: no stack traces or internal info exposed to users
- Logging: no secrets or PII logged

Be specific about file names and function names where issues are found."""
