# Deployment documentation

For the production-oriented Docker Compose workflow, explicit database
migration procedure, reverse proxy settings, and health checks, see the
[deployment guide](deployment-readiness.md).

For PostgreSQL backup validation and isolated restore instructions, see the
[backup and recovery guide](backup-recovery.md).

The Next.js frontend uses a same-origin API rewrite. Set `BACKEND_API_URL` to
the backend origin at frontend build time when building outside Docker. Direct
FastAPI clients need exact configured CORS origins. See
[security deployment notes](security-deployment.md) before trusting proxy
forwarding headers.
