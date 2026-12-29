"""방송을 잠근다. 형식: b"MB1" + iv(12) + AES-256-GCM. 앱의 js/vault.js 가 같은 형식을 푼다."""
import os
import secrets
from hashlib import sha256

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b'MB1'
# 폰에서 옮겨 칠 때 헷갈리는 i l o 0 1 은 뺀다
LETTERS = 'abcdefghjkmnpqrstuvwxyz23456789'


def _cipher(passphrase):
    # 암호가 130비트 넘는 무작위라 느린 열쇠 유도가 필요 없다
    return AESGCM(sha256(passphrase.encode()).digest())


def seal(data, passphrase):
    iv = os.urandom(12)
    return MAGIC + iv + _cipher(passphrase).encrypt(iv, data, None)


def unseal(blob, passphrase):
    if blob[:3] != MAGIC:
        raise ValueError('잠근 파일이 아니다')
    return _cipher(passphrase).decrypt(blob[3:15], blob[15:], None)


def new_passphrase():
    return '-'.join(''.join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(7))
