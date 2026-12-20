"""One canonical x86 ABI. Consumer exports must match before specialization."""
from hashlib import sha256

X86_SHA256 = 'd3d253c9e72576c9d587f5237012456570e2508dd660b947c0489beb1eaf203d'

def x86_header(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != X86_SHA256:
        raise ValueError(f'x86 ABI header mismatch: {path}')
    return data
