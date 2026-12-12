# -*- coding: utf-8 -*-
"""Configuration du réseau de la clinique."""

# >>> METTEZ ICI VOTRE NOM ET PRÉNOM (exigence de l'examen) <<<
STUDENT_NAME = "Dayssam Ben Kadida"

import os

HOST = "127.0.0.1"                               # adresse des pairs en mode local
BIND_HOST = os.environ.get("BIND_HOST", HOST)    # 0.0.0.0 en ligne
SYNC_INTERVAL = int(os.environ.get("SYNC_INTERVAL", 5))
NET_TIMEOUT = float(os.environ.get("NET_TIMEOUT", 2))   # augmenter en ligne (ex : 8)

# Mode en ligne : URLs publiques des pairs, ex :
# PEER_URLS="medecin=https://x-medecin.onrender.com,patient1=https://x-patient1.onrender.com,..."
PEER_URLS = dict(p.split("=", 1) for p in os.environ.get("PEER_URLS", "").split(",") if "=" in p)

# Un nœud = un acteur = un port
ACTORS = {
    "medecin":   {"name": f"Dr. {STUDENT_NAME}", "role": "medecin",   "port": 5001},
    "patient1":  {"name": "Sami",               "role": "patient",   "port": 5002},
    "patient2":  {"name": "Amira",              "role": "patient",   "port": 5003},
    "admin":     {"name": "Administration",     "role": "admin",     "port": 5004},
    "directeur": {"name": "Directeur",          "role": "directeur", "port": 5005},
}

# Patients connus de la clinique (règle : un examen concerne obligatoirement l'un d'eux)
PATIENTS = [a for a, v in ACTORS.items() if v["role"] == "patient"]

# Qui peut déchiffrer quoi (section 2 de l'énoncé)
#   partie médicale    -> médecin + patient concerné
#   partie facturation -> patient concerné + administration + directeur
MEDICAL_READERS = ["medecin"]
BILLING_READERS = ["admin", "directeur"]
