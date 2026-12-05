# Esports Quant visual transfer

Source archive: `Esports-Quant-0.3.5.zip`.

Only visual references were used:
- `frontend/out/_next/static/chunks/189hvt_jkzj3q.css`: neutral light/dark theme tokens and enter/exit/pulse/ping motion primitives.
- `esports_quant/dashboard.html`: compact shell, sidebar navigation, workspace surface, card borders, typography, focus and button interaction patterns.

Transferred into Twitch AI Clipper:
- neutral light surface palette and system typography;
- compact sidebar, navigation and topbar treatment;
- restrained cards, thin borders, rounded corners and low-elevation shadows;
- neutral button/input states and accessible focus rings;
- subtle page-enter, card-hover, status-pulse and ping motion;
- `prefers-reduced-motion` support.

Explicitly not transferred:
- trading/esports data models, scoring, market logic, event processing, API routes, persistence, workflows, labels or product terminology.
- No source business logic from Esports Quant was copied or imported.
