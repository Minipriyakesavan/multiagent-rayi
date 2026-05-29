"""
security/federation.py — cross-machine multi-agent collaboration (stub).

Federation allows multiple instances of this orchestration system to
collaborate: one node can forward a SubTask to a peer node and receive
the result, enabling distributed swarms across machines.

Current status: STUB. The interfaces are defined; the implementation
is explicitly left for a future phase. This file shows WHERE and HOW
federation would plug into the system without implementing it yet.

Why define it now even as a stub?
  - It forces us to think about the trust model before implementation.
  - Other modules can reference FederationManager without knowing it is a stub.
  - When Phase 11 implements federation, only this file changes.

Architecture (not yet implemented):
  ┌──────────────┐   signed task   ┌──────────────┐
  │   Node A     │ ─────────────── │   Node B     │
  │ Orchestrator │                 │ Orchestrator │
  └──────────────┘                 └──────────────┘
         │                                │
  Uses:                              Uses:
  - Node B's public key to encrypt   - its private key to decrypt
  - Its own private key to sign      - Node A's public key to verify
  - mTLS for transport security      - mTLS for transport security

Trust model:
  - Nodes exchange public keys out-of-band (manual setup or PKI).
  - All task messages are signed + optionally encrypted.
  - A node rejects any unsigned or unverified message.
  - Permissions propagate: if a user has "user" role on Node A,
    Node A can only forward tasks allowed by the "user" role.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class Peer:
    """Represents a trusted peer node."""

    def __init__(
        self,
        node_id: str,
        endpoint: str,          # e.g. "https://node-b.example.com:3100"
        public_key: bytes,      # DER-encoded public key for signature verification
    ) -> None:
        self.node_id    = node_id
        self.endpoint   = endpoint
        self.public_key = public_key


class FederationManager:
    """
    Manages trust relationships between orchestrator nodes.

    STUB: All methods raise NotImplementedError.
    Implement in a future phase once the stable core is proven.
    """

    def __init__(self) -> None:
        self._peers: dict[str, Peer] = {}
        log.info(
            "FederationManager: initialized (stub — federation not yet active)"
        )

    def register_peer(self, peer: Peer) -> None:
        """
        Add a trusted peer node.
        TODO: verify the public key format, persist to disk.
        """
        self._peers[peer.node_id] = peer
        log.info("FederationManager: registered peer %s at %s", peer.node_id, peer.endpoint)

    async def forward_task(
        self,
        task_dict: dict,
        target_node_id: str,
    ) -> dict:
        """
        Forward a task to a peer node and return its result.
        TODO: sign the task with our private key, send via mTLS HTTP,
              verify the response signature with the peer's public key.
        """
        raise NotImplementedError(
            "Federation not yet implemented. "
            "To forward tasks across nodes, implement Phase 11."
        )

    async def accept_task(
        self,
        signed_payload: bytes,
        sender_node_id: str,
    ) -> dict:
        """
        Accept a signed task forwarded from a peer.
        TODO: verify signature, check sender is in trusted peers list,
              run task through local orchestrator, sign and return result.
        """
        raise NotImplementedError("Federation not yet implemented.")

    def list_peers(self) -> list[dict]:
        return [
            {"node_id": p.node_id, "endpoint": p.endpoint}
            for p in self._peers.values()
        ]

    def peer_count(self) -> int:
        return len(self._peers)
