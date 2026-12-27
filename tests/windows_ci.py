"""Exercise owner-only storage on the disposable GitHub-hosted Windows runner.

An elevated runner can assign new files to the Administrators group by default.
The released application correctly rejects group-owned notebooks. Select the
test process's own account for new objects and verify ownership in a child.
No account, privilege, existing file ACL or machine policy is changed.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    if (
        sys.platform != "win32"
        or os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise RuntimeError("Only for GitHub-hosted Windows tests")
    import win32api
    import win32con
    import win32security as security

    if sys.argv[1:2] == ["pytest"]:
        command = [sys.executable, "-m", "pytest", *sys.argv[2:]]
    elif sys.argv[1:] == ["verify"]:
        exe = Path(os.environ["RUNNER_TEMP"]) / "thinkroom-runtime/Scripts/thinkroom.exe"
        command = [str(exe)]
    else:
        raise ValueError("Choose pytest or verify")

    token = security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY | win32con.TOKEN_ADJUST_DEFAULT
    )
    changed = False
    try:
        user = security.GetTokenInformation(token, security.TokenUser)[0]
        original = security.GetTokenInformation(token, security.TokenOwner)
        if original != user:
            if original != security.CreateWellKnownSid(security.WinBuiltinAdministratorsSid, None):
                raise RuntimeError("Unexpected runner default owner")
            print("Runner defaults to group ownership. Using the test user's SID.", flush=True)
            security.SetTokenInformation(token, security.TokenOwner, user)
            changed = True
        subprocess.run([sys.executable, "-I", "-c", PROBE], check=True)
        if sys.argv[1] == "pytest":
            return subprocess.run(command).returncode
        for check in ("package", "agent", "process"):
            subprocess.run([*command, "verify", check], check=True)
        return 0
    finally:
        try:
            if changed:
                security.SetTokenInformation(token, security.TokenOwner, original)
        finally:
            token.Close()


PROBE = """
import tempfile, win32api, win32con, win32security as sec
from pathlib import Path
token = sec.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
user = sec.GetTokenInformation(token, sec.TokenUser)[0]
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder, 'sample')
    file.write_bytes(b'')
    for path in (folder, str(file)):
        info = sec.GetNamedSecurityInfo(path, sec.SE_FILE_OBJECT, sec.OWNER_SECURITY_INFORMATION)
        if info.GetSecurityDescriptorOwner() != user:
            raise RuntimeError('Child must create user-owned files and directories')
print('Child created a user-owned directory and file.')
"""

if __name__ == "__main__":
    raise SystemExit(main())
