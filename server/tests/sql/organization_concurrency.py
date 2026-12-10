"""Run only after organization_foundation.sql in a disposable test database."""
import subprocess
import sys

psql = sys.argv[1:] or ["psql"]
command = psql + ["-X", "-qAt", "-v", "ON_ERROR_STOP=1"]
root = "66666666-6666-4666-8666-666666666666"
admin = "77777777-7777-4777-8777-777777777777"
org = subprocess.check_output(
    command + ["-c", "select id from public.organizations where name='Carteira sintética'"],
    text=True,
).strip()
assert len(org) == 36, "missing isolated fixture"

# Hold a real row lock in session A; the write in session B must fail closed.
locker = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, bufsize=1)
try:
    locker.stdin.write(
        f"begin; select id from public.organizations where id='{org}' for update;\n"
        "\\echo LOCK_READY\n"
    )
    locker.stdin.flush()
    assert locker.stdout.readline().strip() == org
    assert locker.stdout.readline().strip() == "LOCK_READY"
    mutation = (
        "set role service_role; select public.change_organization_member("
        f"'{org}','{root}','{admin}',3,'organization_manager','active');"
    )
    denied = subprocess.run(command + ["-v", "VERBOSITY=verbose", "-c", mutation],
                            capture_output=True, text=True, timeout=10)
    assert denied.returncode != 0 and "55P03" in denied.stderr, denied.stderr
finally:
    if locker.poll() is None:
        locker.stdin.write("rollback;\n\\q\n")
        locker.stdin.flush()
    locker.communicate(timeout=10)

# The failed write did not mutate the version or append audit records.
snapshot = (
    f"select version||':'||role from public.organization_memberships where organization_id='{org}' and user_id='{admin}';"
    f"select count(*) from public.organization_audit_events where organization_id='{org}';"
)
assert subprocess.check_output(command + ["-c", snapshot], text=True).splitlines() == ["3:organization_member", "8"]
subprocess.run(command + ["-c", mutation], check=True, capture_output=True, text=True, timeout=10)
stale = subprocess.run(command + ["-v", "VERBOSITY=verbose", "-c", mutation],
                       capture_output=True, text=True, timeout=10)
assert stale.returncode != 0 and "40001" in stale.stderr, stale.stderr
assert subprocess.check_output(command + ["-c", snapshot], text=True).splitlines() == ["4:organization_manager", "9"]
print("organization concurrent lock and compare-and-swap assertions passed")
