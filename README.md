# DivyaSeva (ದಿವ್ಯಸೇವಾ) — Divine Devotional Services Platform

[![Django](https://img.shields.io/badge/Django-6.1-green.svg)](https://www.djangoproject.com/)
[![Python](https://img.shields.io/badge/Python-3.13.15-blue.svg)](https://www.python.org/)
[![Database](https://img.shields.io/badge/PostgreSQL-Mandatory%20(Commercial)-blue.svg)](https://www.postgresql.org/)
[![Payments](https://img.shields.io/badge/Razorpay-Standard%20Checkout%20%26%20Webhooks-blueviolet.svg)](https://razorpay.com/)
[![Location](https://img.shields.io/badge/Service%20Cities-Mysuru%20%7C%20Bengaluru-gold.svg)](#)

---

## 1. Project Overview

**DivyaSeva** is a professional commercial devotional services platform founded and operated as an authentic enterprise by the business founder (client's uncle). It connects devotees with authentic temple-based religious sevas and experienced Vedic priests for home poojas.

The platform operates across two distinct business workflows:
1. **Division A — Temple Sevas:** Temple-based offerings (Archana, Abhishekam, Homam, Special Festival Sevas) performed at verified partner temples.
2. **Division B — Home Poojas:** Priest-led religious ceremonies (Griha Pravesha, Satyanarayana Pooja, Ganapati Homa) conducted at devotees' private residences or venues.

Initial service locations: **Mysuru** and **Bengaluru**, Karnataka, India.

---

## 2. Master Documentation Index

All technical, commercial, and architectural documentation has been formalized under Phase 0, Phase 1 & Phase 2:

| Document | Purpose & Contents |
| :--- | :--- |
| **[[PROJECT_ASSESSMENT.md](file:///c:/NEW%20DIVYASEVA/PROJECT_ASSESSMENT.md)]** | Audit of the original repository, bug discoveries, and technical debt analysis. |
| **[[SRS.md](file:///c:/NEW%20DIVYASEVA/SRS.md)]** | Software Requirements Specification, user roles (Devotee, Admin, Priest), Division A & B lifecycles, and Razorpay/WhatsApp requirements. |
| **[[DATABASE_DESIGN.md](file:///c:/NEW%20DIVYASEVA/DATABASE_DESIGN.md)]** | Normalized 3NF database schema, table specifications, field definitions, indexes, constraints, and Mermaid ER diagram. |
| **[[POSTGRESQL_STRATEGY.md](file:///c:/NEW%20DIVYASEVA/POSTGRESQL_STRATEGY.md)]** | Commercial PostgreSQL architecture, concurrency & row-level locking (`FOR UPDATE`), referential integrity, automated backup (`pg_dump`) and disaster recovery (`pg_restore`) procedures. |
| **[[ARCHITECTURE.md](file:///c:/NEW%20DIVYASEVA/ARCHITECTURE.md)]** | Layered system architecture, DFD Levels 0 & 1, threat modeling, and Git security remediation plan. |
| **[[API_DOCUMENTATION.md](file:///c:/NEW%20DIVYASEVA/API_DOCUMENTATION.md)]** | REST/AJAX endpoint contracts, payload schemas, Razorpay order/verification flows, and webhook specs. |

---

## 3. Technology Stack

- **Backend:** Python 3.13.15, Django 6.1
- **Database:** PostgreSQL (Production) / SQLite (Local development)
- **Frontend:** Semantic HTML5, Modular CSS3, Vanilla JavaScript, Django Templates
- **Payment Processing:** Razorpay Standard Checkout with server-side HMAC-SHA256 signature and webhook verification
- **Notifications:** Meta WhatsApp Business Cloud API (Target: `+91 95907 14597`) & Transactional Email
- **Server / Deployment:** Gunicorn on Render / Linux VPS

---

## 4. Phase-by-Phase Development Roadmap

- [x] **PHASE 0 — Audit & Discovery:** Complete audit of existing files, discovery of preserved repo in Recycle Bin, analysis of 14 unapplied migrations, and bug reporting.
- [x] **PHASE 1 — Requirements & Architecture:** Formalization of SRS, normalized database design, system architecture, API specification, and security designs.
- [ ] **PHASE 2 — Development Foundation:** Restore preserved files to active workspace, establish clean modular apps, configure environment variable isolation (`.env`), set up SQLite fallback and `Asia/Kolkata` timezone, build master `base.html` layout.
- [ ] **PHASE 3 — Database & Core Backend:** Implement normalized models (`City`, `Temple`, `Priest`, `TempleSeva`, `HomePooja`, `Booking`, `Payment`, `SacredEvent`), execute initial clean migrations, configure Django Admin.
- [ ] **PHASE 4 — Frontend & Public Experience:** Build responsive homepage, temple catalog, pooja catalog, sacred calendar, about/contact/policy pages using the South Indian devotional aesthetic.
- [ ] **PHASE 5 — Customer Accounts & Booking Engine:** Devotee authentication, independent Division A and Division B booking wizards, family sankalpa forms, server-side price calculation, and sequential `DSV-YYYY-XXXXXX` reference ID generation.
- [ ] **PHASE 6 — Admin & Priest Operational Portal:** Admin dispatch board, priest schedule acceptance/decline flow, fulfilment tracking (`Assigned -> Scheduled -> In Progress -> Completed`).
- [ ] **PHASE 7 — Payment Gateway Integration:** Razorpay order creation, client checkout modal, server-side signature verification, and idempotent webhook handling.
- [ ] **PHASE 8 — WhatsApp & Devotee Notifications:** Immediate automated WhatsApp alert to `+91 95907 14597` upon verified payment, customer confirmation messages, and manual fallback logging.
- [ ] **PHASE 9 — Security & Quality Assurance:** Comprehensive automated unit tests, CSRF/authorization security verification, penetration testing, and audit logging.
- [ ] **PHASE 10 — Production Deployment:** PostgreSQL production database setup, SSL/HTTPS configuration, static file optimization, and live smoke tests.
- [ ] **PHASE 11 — Handover & Final Documentation:** Administrator and priest operation manuals, maintenance guides, and project completion sign-off.
