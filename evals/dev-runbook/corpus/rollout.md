# Parcel API Dev rollout

## Readiness checks

After deploying Parcel API to Dev, wait for three consecutive successful readiness checks, 30
seconds apart, before announcing that the rollout is ready. A successful check returns HTTP 200
from `/readiness`. The first successful check is not enough.

## Rollback ownership

If readiness still fails after five minutes, the release lead decides whether to roll back.
Record the decision and the failed check timestamps in the rollout ticket. The on-call engineer
gathers the evidence but does not approve the rollback.
