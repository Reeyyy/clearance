+++
title = "Production access runbook"
audience = ["engineering"]
owner = "Engineering"
updated = 2026-08-18
+++

## Signing in

Sign in to production through the access portal with your hardware security key. Choose the role you were granted: tw-prod-readonly or tw-prod-admin.

## Admin sessions

An admin session lasts one hour, then you must sign in again. Every command in an admin session is recorded. Post in #prod-changes before you make a change and when you finish.

## Customer data

Never export customer payment data from production, even to debug. Use the masked copy in staging instead.
