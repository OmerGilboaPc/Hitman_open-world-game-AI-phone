"""Minimal ctypes binding to the OpenImageDenoise library bundled with the bpy wheel."""
import ctypes
import os

import numpy as np

_lib = None


def _load():
    global _lib
    if _lib is not None:
        return _lib
    import importlib.util
    spec = importlib.util.find_spec("bpy")
    libdir = os.path.join(os.path.dirname(spec.origin), "lib")
    ctypes.CDLL(os.path.join(libdir, "libtbb.so.12"), mode=ctypes.RTLD_GLOBAL)
    _lib = ctypes.CDLL(os.path.join(libdir, "libOpenImageDenoise.so.2"), mode=ctypes.RTLD_GLOBAL)
    _lib.oidnNewDevice.restype = ctypes.c_void_p
    _lib.oidnNewDevice.argtypes = [ctypes.c_int]
    _lib.oidnCommitDevice.argtypes = [ctypes.c_void_p]
    _lib.oidnNewFilter.restype = ctypes.c_void_p
    _lib.oidnNewFilter.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    _lib.oidnSetSharedFilterImage.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int,
                                              ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t,
                                              ctypes.c_size_t]
    _lib.oidnSetFilterBool.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
    _lib.oidnCommitFilter.argtypes = [ctypes.c_void_p]
    _lib.oidnExecuteFilter.argtypes = [ctypes.c_void_p]
    _lib.oidnGetDeviceError.restype = ctypes.c_int
    _lib.oidnGetDeviceError.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]
    return _lib


def denoise(color: np.ndarray, hdr: bool = True) -> np.ndarray:
    """color: HxWx3 float32 (linear). Returns denoised copy."""
    lib = _load()
    color = np.ascontiguousarray(color[..., :3], dtype=np.float32)
    out = np.zeros_like(color)
    h, w = color.shape[:2]
    dev = lib.oidnNewDevice(0)
    lib.oidnCommitDevice(dev)
    flt = lib.oidnNewFilter(dev, b"RT")
    FLOAT3 = 3
    lib.oidnSetSharedFilterImage(flt, b"color", color.ctypes.data, FLOAT3, w, h, 0, 0, 0)
    lib.oidnSetSharedFilterImage(flt, b"output", out.ctypes.data, FLOAT3, w, h, 0, 0, 0)
    lib.oidnSetFilterBool(flt, b"hdr", hdr)
    lib.oidnCommitFilter(flt)
    lib.oidnExecuteFilter(flt)
    msg = ctypes.c_char_p()
    if lib.oidnGetDeviceError(dev, ctypes.byref(msg)) != 0:
        raise RuntimeError("OIDN error: %s" % msg.value)
    return out
