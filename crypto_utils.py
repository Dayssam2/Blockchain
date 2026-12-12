# -*- coding: utf-8 -*-
"""Primitives cryptographiques : RSA-2048 (signature PSS, chiffrement OAEP) + AES-256-GCM."""
import base64, json, os
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
PSS = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH)


def b64e(b: bytes) -> str:
    return base64.b64encode(b).decode()


def b64d(s: str) -> bytes:
    return base64.b64decode(s.encode())


def canonical(obj) -> bytes:
    """Sérialisation déterministe (même objet => mêmes octets => même hash/signature)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


# ---------- clés ----------
def generate_keypair():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def save_keypair(priv, priv_path, pub_path):
    with open(priv_path, "wb") as f:
        f.write(priv.private_bytes(serialization.Encoding.PEM,
                                   serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    with open(pub_path, "wb") as f:
        f.write(priv.public_key().public_bytes(serialization.Encoding.PEM,
                                               serialization.PublicFormat.SubjectPublicKeyInfo))


def load_private_key(path):
    with open(path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def load_public_key(path):
    with open(path, "rb") as f:
        return serialization.load_pem_public_key(f.read())


# ---------- confidentialité : chiffrement hybride ----------
def encrypt_for(data: dict, recipients: dict) -> dict:
    """Chiffre `data` avec une clé AES aléatoire, puis enveloppe cette clé
    avec la clé publique RSA de chaque destinataire autorisé."""
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, canonical(data), None)
    return {
        "alg": "AES-256-GCM + RSA-OAEP",
        "nonce": b64e(nonce),
        "ciphertext": b64e(ct),
        "keys": {name: b64e(pub.encrypt(key, OAEP)) for name, pub in recipients.items()},
    }


def decrypt_as(envelope: dict, me: str, priv):
    """Renvoie le contenu en clair si `me` fait partie des destinataires, sinon None."""
    try:
        wrapped = envelope.get("keys", {}).get(me)
        if not wrapped:
            return None
        key = priv.decrypt(b64d(wrapped), OAEP)
        pt = AESGCM(key).decrypt(b64d(envelope["nonce"]), b64d(envelope["ciphertext"]), None)
        return json.loads(pt)
    except Exception:
        return None


# ---------- intégrité / authenticité : signature ----------
def sign(priv, data: bytes) -> str:
    return b64e(priv.sign(data, PSS, hashes.SHA256()))


def verify(pub, data: bytes, sig: str) -> bool:
    try:
        pub.verify(b64d(sig), data, PSS, hashes.SHA256())
        return True
    except Exception:
        return False
