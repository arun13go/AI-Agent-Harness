# Parcel API incident triage

## Request failures

For elevated HTTP 5xx responses, open the Dev service overview and compare the error rate with
the preceding 15 minutes. Capture the first failing request's correlation ID in the incident
ticket. Do not copy request bodies into the ticket.

## Delayed parcel updates

If parcel status updates are delayed but readiness is healthy, check the age of the oldest
worker queue message. If it exceeds ten minutes, page the fulfillment worker team. Do not treat
a healthy API endpoint as proof that the worker is keeping up.
