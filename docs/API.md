# REST API

Base URL `http://127.0.0.1:8421` (the app picks a free port if 8421 is busy; see Studio → REST API). Interactive list at `/docs`, OpenAPI 3 schema at `/openapi.json`.

* Bodies are JSON (`Content-Type: application/json` is required on requests with a body).
* With `--api-key`, send `X-API-Key: <key>` on every `/api/...` request.
* Errors: `{"ok": false, "error": {"code": "validation_error", "message": "…"}}` with status 400 / 401 / 403 / 404 / 405 / 409 (confirmation required) / 415 / 422 (unsupported on this hardware).
* `{id}` accepts `default`, `primary`, `internal`, an index, a vendor id (`acer`, `dell`, …) or a `monitor_id`.

## Common calls

```bash
curl localhost:8421/api/v1/monitors
curl localhost:8421/api/v1/monitors/default/controls
curl -X POST -H "Content-Type: application/json" -d '{"value": 70}' localhost:8421/api/v1/monitors/default/brightness
curl -X POST -H "Content-Type: application/json" -d '{"value": 1}'  localhost:8421/api/v1/monitors/acer/controls/overdrive
curl -X POST -H "Content-Type: application/json" -d '{"monitor_id": "all"}' "localhost:8421/api/v1/profiles/Night/apply"
curl -X POST -H "Content-Type: application/json" -d '{"input_source": "hdmi2"}' localhost:8421/api/v1/monitors/default/kvm
curl -X POST -H "Content-Type: application/json" -d '{"width": 2560, "height": 1440, "refresh_rate": 165, "safety_timeout": 10}' localhost:8421/api/v1/monitors/default/mode
curl -X POST -H "Content-Type: application/json" -d '{"token": "…"}' localhost:8421/api/v1/safety/confirm
```

Route groups: System · Monitors · Controls · VCP · Brightness · HDR · Display · Color · Input · Safety · Vendors · Gaming · GPU · Profiles · Automation · Integrations · Diagnostics. Every route is listed with its body fields on `/docs`.

### Migrating from Acer Display Studio

| Old | New |
|---|---|
| `/api/v1/monitors/{id}/overdrive` | `/api/v1/monitors/{id}/controls/overdrive` (guarded sequence is automatic) |
| `/api/v1/monitors/{id}/hidden-features/{f}` | `/api/v1/monitors/{id}/controls/{key}` |
| `/api/v1/monitors/{id}/hdr-sdr-brightness` | `/api/v1/monitors/{id}/sdr-brightness` |
| `/api/v1/monitors/{id}/kvm-macro` | `/api/v1/monitors/{id}/kvm` |
| `/api/v1/monitors/{id}/reset-defaults` | `/api/v1/monitors/{id}/reset` |
| `/api/v1/aim-point` | `/api/v1/crosshair` |
| `/api/v1/automation/osd-events` | `/api/v1/events` |
| `/api/v1/gpu/monitors/{id}/vibrance`, `/hue` | `/api/v1/monitors/{id}/gpu-color` |

Profiles exported from Acer Display Studio import directly (their raw Acer registers are locked to Acer monitors).
