# Cloud switchboard container

The container definition for the remote switchboard server (`fleetkit.switchboard.remote_server`).
Port, volume, user, build context and health check are stated in the `Dockerfile`; this file holds only what it cannot say.

**Image build and roll are owner-gated and not part of this change.** The image starts only once the server module
`fleetkit/switchboard/remote_server.py` exists; do not build it before then.

- `FLEET_SWITCHBOARD_TOKENS`: comma-separated `name:sha256hex` pairs, one per client; the server stores only hashes.
  Make a pair with:
  `python3 -c "import hashlib,secrets;t=secrets.token_urlsafe(32);print('token:',t);print('entry: me:'+hashlib.sha256(t.encode()).hexdigest())"`
  Give the client the token (`FLEET_SWITCHBOARD_TOKEN`) and the server the entry. Supply the variable from a secret, never from the image.
- Mount a persistent volume at `/data` (it holds `state.db`) or the state is lost with the container.
