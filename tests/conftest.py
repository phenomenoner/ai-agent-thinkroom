"""Local filesystem fixtures. Change access only on pytest-owned scratch objects."""

from __future__ import annotations

import os
import stat
from contextlib import contextmanager

import pytest


@pytest.fixture
def non_private(tmp_path):
    @contextmanager
    def change(path, access=1):
        assert path == tmp_path or tmp_path in path.parents
        if os.name != "nt":
            old = stat.S_IMODE(path.stat().st_mode)
            path.chmod(0o755 if path.is_dir() else 0o644)
            try:
                yield
            finally:
                path.chmod(old)
            return
        import win32security as sec

        def dacl():
            return sec.GetNamedSecurityInfo(
                str(path), sec.SE_FILE_OBJECT, sec.DACL_SECURITY_INFORMATION
            )

        before = dacl()
        protected = before.GetSecurityDescriptorControl()[0] & sec.SE_DACL_PROTECTED

        def apply(acl, protect):
            flag = (
                sec.PROTECTED_DACL_SECURITY_INFORMATION
                if protect
                else sec.UNPROTECTED_DACL_SECURITY_INFORMATION
            )
            sec.SetNamedSecurityInfo(
                str(path),
                sec.SE_FILE_OBJECT,
                sec.DACL_SECURITY_INFORMATION | flag,
                None,
                None,
                acl,
                None,
            )

        # A real, unrecognised access rule, with no grant to another account.
        modified = dacl().GetSecurityDescriptorDacl()
        modified.AddAccessAllowedAce(
            sec.ACL_REVISION, access, sec.CreateWellKnownSid(sec.WinNullSid, None)
        )
        apply(modified, True)
        try:
            yield
        finally:
            apply(before.GetSecurityDescriptorDacl(), protected)

    return change
