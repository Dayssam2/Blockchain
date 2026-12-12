# -*- coding: utf-8 -*-
"""Affiche la clé privée de chaque acteur en base64, à coller dans la variable
PRIVATE_KEY_B64 du service correspondant (Render > Environment). Ne JAMAIS la publier."""
import base64, os
from config import ACTORS
KEYS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys")
for a in ACTORS:
    with open(os.path.join(KEYS, f"{a}_private.pem"), "rb") as f:
        print(f"\n===== {a} : PRIVATE_KEY_B64 =====\n{base64.b64encode(f.read()).decode()}")
