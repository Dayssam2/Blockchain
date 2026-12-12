# -*- coding: utf-8 -*-
"""Génère une paire de clés RSA par acteur (à lancer une seule fois).
keys/<acteur>_public.pem  : annuaire public partagé (PKI de la clinique)
keys/<acteur>_private.pem : clé privée, utilisée uniquement par le nœud de l'acteur"""
import os
from config import ACTORS
from crypto_utils import generate_keypair, save_keypair

KEYS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys")
os.makedirs(KEYS, exist_ok=True)
for actor in ACTORS:
    priv_p = os.path.join(KEYS, f"{actor}_private.pem")
    pub_p = os.path.join(KEYS, f"{actor}_public.pem")
    if os.path.exists(priv_p) and os.path.exists(pub_p):
        print(f"[=] {actor}: clés déjà présentes")
        continue
    save_keypair(generate_keypair(), priv_p, pub_p)
    print(f"[+] {actor}: paire RSA-2048 générée")
