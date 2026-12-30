# HackFusion 4.0 extension checks

The [implementation brief](implementation/REQUIREMENTS.md) contains the requested
acceptance criteria. The [current status matrix](implementation/STATUS.md) records
implementation and verification by requirement. The [task backlog](implementation/TASKS.md)
tracks remaining work and the [handoff](implementation/HANDOFF.md) names the next task.

Run `python scripts/demo_runtime_policy.py` from the repository root using the
backend development environment. It uses disposable PostgreSQL and the bundled
[organizer instructions and fixtures](../datasets/policy_updates/README.txt).
Run `backend/.venv/bin/python scripts/demo_hackfusion_extensions.py` for all seven
extensions in one story. It needs no keys: throwaway PostgreSQL, synthetic data, mock
providers and a simulated clock. It stops with an error at the first failed check.
