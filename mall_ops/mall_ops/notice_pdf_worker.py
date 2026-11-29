"""Linux process limits for a single private LibreOffice conversion."""
import ctypes
import errno
import os
import resource
import socket
import sys


def restrict_sockets():
    # LibreOffice needs Unix sockets for its own private IPC. An office document
    # must never be able to open an Internet socket, even with an embedded URL.
    lib = ctypes.CDLL("libseccomp.so.2")

    class ArgumentComparison(ctypes.Structure):
        _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_uint),
                    ("value", ctypes.c_uint64), ("mask", ctypes.c_uint64)]

    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int,
                                          ctypes.c_uint, ctypes.POINTER(ArgumentComparison)]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    policy = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not policy:
        raise RuntimeError("PDF worker could not initialize system isolation")
    try:
        not_unix = ArgumentComparison(0, 1, socket.AF_UNIX, 0)  # SCMP_CMP_NE
        deny = 0x00050000 | errno.EACCES  # SCMP_ACT_ERRNO
        for name in (b"socket", b"socketpair"):
            syscall = lib.seccomp_syscall_resolve_name(name)
            if syscall < 0 or lib.seccomp_rule_add_array(policy, deny, syscall, 1, ctypes.byref(not_unix)):
                raise RuntimeError("PDF worker could not restrict network access")
        if lib.seccomp_load(policy):
            raise RuntimeError("PDF worker could not activate network isolation")
    finally:
        lib.seccomp_release(policy)


if __name__ == "__main__":
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (40, 45))
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024**2, 64 * 1024**2))
    restrict_sockets()
    os.execv("/usr/bin/soffice", ["soffice", *sys.argv[1:]])
