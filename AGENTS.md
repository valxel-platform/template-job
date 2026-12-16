# Working on this repo

Built from the Valxel template for a scheduled job. README.md explains the design; this file
is what to know before changing it.

## Commands

```bash
uv sync
uv run pytest                                     # JOB_TEST_DATABASE_URL=postgresql://... for the Postgres tests
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

Run all of them before you call a change done.

## Where a change goes

| To change | Edit |
| --- | --- |
| The work itself | `work.py` (replace `run`; keep its contract) |
| When it runs, how long a run may take, what a run covers after a gap | `job.yaml`, read by `config.py` |
| Calls to other components | `services.py` (as the job's own identity) |
| Configuration | `settings.py` (prefix `JOB_`) |

## Conventions

- New behavior goes behind the feature's flag: `flags.enabled("<key>", user=...)`.
- Record what the feature's goal counts with `events.record("<event>")` (from `valxel`): categories only, never a person.
- Audit records (`valxel.audit`) carry ids only; never field values.
- No PHI, tokens or message content in logs, spans, events or error reports.
- Wrap each unit of work in `run.item()` so its flags and events count for it.
- A run must be safe to repeat: the next run covers the same window again after a failure.
- Audit through `run.audit(...)`, with the job as a `service` actor; ids only.

## Don't edit

- `src/job/flags.py` and `src/job/errors.py`: the platform keeps them exact. Change them in valxel-platform/agentic-sdlc.
- The `valxel` library (audit, events, cohorts, telemetry): a dependency, pinned to one version per
  product in `pyproject.toml`. Change it in valxel-platform/valxel-py.
- `.github/workflows/security.yml`, `.github/scripts/`, `contracts/audit/`, `contracts/events/`:
  managed by the platform.
