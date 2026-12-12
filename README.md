# DApp Web3 – Gestion d'une clinique (Python / Flask)

## Lancement
1. `pip install -r requirements.txt`
2. Mettre votre nom dans `config.py` (`STUDENT_NAME`), le médecin s'appelle « Dr. <votre nom> ».
3. Windows : double-clic sur `start_all.bat` · Linux/Mac : `./start_all.sh`
   (ou à la main : `python setup_keys.py` puis `python node.py <acteur>` dans 5 terminaux)

| Nœud | Acteur | URL |
|---|---|---|
| medecin | Dr. <vous> | http://127.0.0.1:5001 |
| patient1 | Sami | http://127.0.0.1:5002 |
| patient2 | Amira | http://127.0.0.1:5003 |
| admin | Administration | http://127.0.0.1:5004 |
| directeur | Directeur | http://127.0.0.1:5005 |

Réinitialiser : supprimer le dossier `data/`.

## Architecture
- 5 nœuds indépendants, chacun avec sa propre blockchain (`data/<acteur>_chain.json`).
- Le médecin saisit un examen → transaction chiffrée + signée → bloc miné (PoW, hash qui commence par `0000`) → diffusé à tous les pairs (`POST /api/block`), qui le revérifient avant de l'ajouter.
- Consensus : au démarrage et toutes les 5 s, chaque nœud récupère les chaînes des pairs et adopte la **chaîne valide la plus longue**.
- Règles : seul le rôle `medecin` peut écrire (HTTP 403 sinon, et signature refusée par les pairs). Le patient doit être connu de la clinique. Il n'existe aucune fonction de modification ni de suppression.

## Les 3 piliers
**Confidentialité** : chiffrement hybride. Chaque partie est chiffrée en AES-256-GCM avec une clé aléatoire, et cette clé est chiffrée (RSA-OAEP) seulement pour les destinataires autorisés :
- partie médicale (diagnostic, traitement) → médecin + patient concerné
- facturation (acte, tarif) → patient concerné + administration + directeur

Chaque nœud ne charge que **sa** clé privée. Un acteur non autorisé voit le bloc, mais seulement du texte chiffré illisible. Le contrôle d'accès vient donc de la cryptographie, pas de l'interface.

**Intégrité** :
- hash SHA-256 de chaque bloc (en-tête + racine des transactions), chaînage par `previous_hash`, PoW ;
- signature RSA-PSS du médecin sur chaque transaction : si une donnée est modifiée, ou si quelqu'un d'autre signe en se faisant passer pour le médecin, la signature devient invalide ;
- AES-GCM authentifie le texte chiffré.

Chaque affichage revalide toute la chaîne. Les pairs refusent tout bloc ou toute chaîne invalide.

**Disponibilité** : il n'y a pas de serveur central. Chaque nœud a une copie complète de la chaîne. Si un nœud tombe, les autres continuent de fonctionner (la diffusion indique « hors ligne »). Au redémarrage, le nœud se synchronise et récupère la chaîne à jour.

## Scénario des captures (horloge visible en haut à droite de chaque page)
1. **Confidentialité** : sur :5001, enregistrer pour Sami « angine / amoxicilline / Consultation / 40 ». Capturer ensuite :5002 (Sami, tout en clair), :5003 (Amira, 🔒 chiffré) et :5004 (admin : facturation en clair, partie médicale chiffrée). Capturer aussi :5005 pour le total facturé.
2. **Intégrité** : sur :5004, cliquer « Falsifier le bloc » → bandeau rouge « CHAÎNE CORROMPUE » avec le détail. Option « avec recalcul de la PoW » : l'attaque reste détectée grâce à la signature et au chaînage. Cliquer « Usurper l'identité du médecin » → le journal montre le refus local et le refus de tous les pairs. Puis « Restaurer depuis le réseau ».
3. **Disponibilité** : fermer la fenêtre de patient2 → sur :5001 le pair apparaît HORS LIGNE. Enregistrer un examen : il est accepté par les autres nœuds et le journal affiche « patient2=hors ligne ». Relancer `python node.py patient2` → son journal affiche « Chaîne remplacée par celle de 'medecin' (N blocs) ».

## Déploiement en ligne (Render, gratuit) — bonus
Chaque nœud devient un service web séparé, avec sa propre URL publique, son propre conteneur et sa propre blockchain.
Le code est le même qu'en local : tout passe par des variables d'environnement (`NODE`, `PORT`, `PEER_URLS`, `PRIVATE_KEY_B64`).

1. En local : `python setup_keys.py`. Les clés **publiques** (`keys/*_public.pem`) vont dans le dépôt. Les clés **privées** sont exclues par `.gitignore`.
2. Dans `render.yaml`, remplacez `clinique-nomprenom` par un préfixe unique (rechercher/remplacer partout).
3. Poussez le projet sur GitHub (dépôt privé de préférence).
4. Render → **New → Blueprint** → choisir le dépôt. Render crée les 5 services à partir du `Dockerfile`.
5. `python export_keys.py` → collez chaque valeur dans `PRIVATE_KEY_B64` du service correspondant. Chaque serveur ne connaît donc que **sa** clé privée (meilleure confidentialité qu'en local).
6. Ouvrez `https://<prefixe>-medecin.onrender.com`, etc.

Notes :
- Si Render refuse un nom (déjà pris), corrigez l'URL correspondante dans `PEER_URLS` sur les 5 services.
- Sur le plan gratuit, un service s'endort après environ 15 min sans visite, et son disque est effacé au redémarrage. Au réveil (~50 s), il se resynchronise depuis les pairs : c'est une démonstration directe du pilier **disponibilité**.
- Les boutons de démonstration (falsifier/usurper) sont publics : à désactiver dans un vrai déploiement.
- Variante Docker sur n'importe quel VPS : `docker build -t clinique .` puis `docker run -e NODE=medecin -e PORT=5001 -p 5001:5001 -e PEER_URLS=... -e PRIVATE_KEY_B64=... clinique` pour chaque nœud.
