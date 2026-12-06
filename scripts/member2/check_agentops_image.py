"""Check baseline packaging while the AgenticOps trace path is mounted."""

from pathlib import Path

from services.agentops.src.app import SNAPSHOT
from services.agentops.src.observability import snapshot

trace_mount = Path("/app/data")
if not trace_mount.is_mount():
    raise RuntimeError(f"Expected a volume mounted at {trace_mount}")
if SNAPSHOT.is_relative_to(trace_mount):
    raise RuntimeError(f"The packaged KB baseline is inside the trace mount: {SNAPSHOT}")
payload, _ = snapshot(SNAPSHOT)
if payload["coverage"]["cards"] < 1:
    raise RuntimeError("The packaged KB baseline is empty")
print(f"Packaged KB baseline is readable with the trace volume mounted: {SNAPSHOT}")
