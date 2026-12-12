# -*- coding: utf-8 -*-
"""Blockchain : blocs chaînés par hash SHA-256, preuve de travail (difficulté 4),
validation complète (hash, PoW, chaînage, signatures, règles métier)."""
import hashlib, json, os, threading, time
from crypto_utils import canonical, verify

DIFFICULTY = 4
PREFIX = "0" * DIFFICULTY
GENESIS_TIMESTAMP = 1767225600.0  # 01/01/2026 00:00 UTC (identique sur tous les nœuds)
TX_FIELDS = ("id", "type", "author", "patient", "timestamp", "medical", "billing", "signature")


def tx_root(transactions) -> str:
    return hashlib.sha256(canonical(transactions)).hexdigest()


def header_hash(index, timestamp, previous_hash, root, nonce) -> str:
    return hashlib.sha256(f"{index}|{timestamp}|{previous_hash}|{root}|{nonce}".encode()).hexdigest()


def compute_hash(block) -> str:
    return header_hash(block["index"], block["timestamp"], block["previous_hash"],
                       tx_root(block["transactions"]), block["nonce"])


def mine(block) -> dict:
    """Preuve de travail : chercher un nonce tel que hash commence par '0000'."""
    root = tx_root(block["transactions"])
    nonce = 0
    while True:
        h = header_hash(block["index"], block["timestamp"], block["previous_hash"], root, nonce)
        if h.startswith(PREFIX):
            break
        nonce += 1
    block["nonce"], block["hash"] = nonce, h
    return block


GENESIS = mine({"index": 0, "timestamp": GENESIS_TIMESTAMP, "previous_hash": "0" * 64,
                "transactions": [], "nonce": 0})


def tx_payload(tx) -> bytes:
    """Ce qui est signé : toute la transaction sauf la signature elle-même."""
    return canonical({k: v for k, v in tx.items() if k != "signature"})


class Validator:
    def __init__(self, pubkeys, roles, patients):
        self.pubkeys, self.roles, self.patients = pubkeys, roles, patients

    def validate_tx(self, tx):
        if not isinstance(tx, dict) or any(f not in tx for f in TX_FIELDS):
            return False, "transaction mal formée"
        if tx["type"] != "EXAMEN":
            return False, "type de transaction inconnu"
        if self.roles.get(tx["author"]) != "medecin":
            return False, f"'{tx['author']}' n'a pas le droit d'écrire"
        if tx["patient"] not in self.patients:
            return False, f"patient inconnu de la clinique ('{tx['patient']}')"
        pub = self.pubkeys.get(tx["author"])
        if pub is None or not verify(pub, tx_payload(tx), tx["signature"]):
            return False, "signature invalide (donnée falsifiée ou faux auteur)"
        return True, "ok"

    def validate_block(self, block, prev, seen_ids):
        errs = []
        try:
            if block["index"] != prev["index"] + 1:
                errs.append("index incorrect")
            if block["previous_hash"] != prev["hash"]:
                errs.append("chaînage rompu (previous_hash ≠ hash du bloc précédent)")
            if compute_hash(block) != block["hash"]:
                errs.append("hash recalculé ≠ hash stocké (contenu du bloc modifié)")
            if not str(block["hash"]).startswith(PREFIX):
                errs.append("preuve de travail invalide")
            for tx in block["transactions"]:
                ok, why = self.validate_tx(tx)
                if not ok:
                    errs.append(f"transaction {str(tx.get('id', '?'))[:8]} : {why}")
                if tx.get("id") in seen_ids:
                    errs.append("transaction dupliquée")
                seen_ids.add(tx.get("id"))
        except (KeyError, TypeError, AttributeError) as e:
            errs.append(f"bloc mal formé ({e})")
        return errs

    def validate_chain(self, chain):
        if not isinstance(chain, list) or not chain:
            return False, ["chaîne vide"]
        errors = []
        if chain[0] != GENESIS:
            errors.append("Bloc #0 : bloc genèse différent")
        seen = set()
        for i in range(1, len(chain)):
            for e in self.validate_block(chain[i], chain[i - 1], seen):
                errors.append(f"Bloc #{i} : {e}")
        return not errors, errors


class Blockchain:
    def __init__(self, path, validator):
        self.path, self.v = path, validator
        self.lock = threading.RLock()
        self.chain = [GENESIS]
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.chain = json.load(f)
            except Exception:
                self.chain = [GENESIS]

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.chain, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def validate(self):
        with self.lock:
            return self.v.validate_chain(self.chain)

    def ids(self):
        return {tx.get("id") for b in self.chain[1:] for tx in b.get("transactions", [])}

    def mine_transaction(self, tx):
        ok, why = self.v.validate_tx(tx)
        if not ok:
            raise ValueError(why)
        with self.lock:
            block = {"index": len(self.chain), "timestamp": time.time(),
                     "previous_hash": self.chain[-1]["hash"], "transactions": [tx], "nonce": 0}
            mine(block)
            self.chain.append(block)
            self.save()
            return block

    def receive_block(self, block):
        """Renvoie ('accepte'|'en_retard'|'refuse', message)."""
        with self.lock:
            idx = block.get("index", -1) if isinstance(block, dict) else -1
            if isinstance(idx, int) and idx > len(self.chain):
                return "en_retard", "bloc en avance : synchronisation nécessaire"
            if idx != len(self.chain):
                return "refuse", "index déjà occupé (bloc obsolète ou concurrent)"
            errs = self.v.validate_block(block, self.chain[-1], self.ids())
            if errs:
                return "refuse", " ; ".join(errs)
            self.chain.append(block)
            self.save()
            return "accepte", "ok"

    def replace_chain(self, new_chain, force=False):
        ok, _ = self.v.validate_chain(new_chain)
        if not ok:
            return False
        with self.lock:
            if len(new_chain) > len(self.chain) or (force and new_chain != self.chain):
                self.chain = new_chain
                self.save()
                return True
        return False
