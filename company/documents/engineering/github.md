+++
title = "GitHub at Tidewell"
audience = ["engineering"]
owner = "Engineering"
updated = 2026-04-20
+++

## Organisation

All code lives in the tidewell organisation on GitHub. Access to repositories is given through teams, never to individuals.

## Pull requests

Every change goes through a pull request. payments-service needs two approving reviews, one from a code owner. Other repositories need one review.

## Secrets

Never commit secrets. A scanner blocks pushes that contain keys or tokens. If a secret is pushed anyway, tell #security at once and rotate it.
