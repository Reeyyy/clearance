+++
title = "Access requests"
audience = ["everyone"]
owner = "IT"
updated = 2026-09-14
+++

## Principles

Tidewell grants the least access needed to do the job. Access is requested, approved by a named group and recorded. Nobody approves their own request, even if they belong to the approving group.

## How to request access

Ask Clearance or use the IT portal. Say which system and level you need and why. The request goes to the approvers for that system:

- **GitHub and AWS:** an engineering lead.
- **Grafana, Figma and PeopleHub:** IT.

Nothing changes until an approver says yes. You can see the status of your requests in Clearance.

## Production AWS access

Production access is limited to engineering roles.

- **Read-only** is standard for engineers once they have completed onboarding. It lets you view resources, logs and metrics.
- **Admin** is for engineers on the on-call rota or working on a live incident. It must be approved by an engineering lead and lasts at most 7 days. Engineers must also hold a hardware security key.

Product, design, HR and other non-engineering roles cannot be granted production AWS access at any level.

## Access for product roles

Product managers can request read access to code repositories and the viewer role on the production Grafana dashboards, which show the same production health and payments metrics without access to the infrastructure.

## Reviews

IT reviews every access grant each quarter. Access that has not been used for 90 days is removed.
