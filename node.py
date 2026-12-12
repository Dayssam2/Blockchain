# -*- coding: utf-8 -*-
"""Nœud de la DApp clinique.  Usage :  python node.py <acteur>
Acteurs : medecin, patient1, patient2, admin, directeur (voir config.py)"""
import sys, os, time, uuid, threading, datetime, collections, copy

import requests
from flask import Flask, request, jsonify, render_template_string, redirect, url_for, abort

from config import (ACTORS, PATIENTS, HOST, BIND_HOST, SYNC_INTERVAL, NET_TIMEOUT, PEER_URLS,
                    MEDICAL_READERS, BILLING_READERS)
from cryptography.hazmat.primitives import serialization
import base64
from crypto_utils import load_private_key, load_public_key, encrypt_for, decrypt_as, sign
from blockchain import Blockchain, Validator, DIFFICULTY, mine, tx_payload

if len(sys.argv) < 2 and os.environ.get("NODE"):
    sys.argv.append(os.environ["NODE"])
if len(sys.argv) < 2 or sys.argv[1] not in ACTORS:
    print("Usage : python node.py <acteur>   acteurs :", ", ".join(ACTORS))
    sys.exit(1)

ME = sys.argv[1]
MY = ACTORS[ME]
ROLE = MY["role"]
PORT = int(os.environ.get("PORT", MY["port"]))   # Render/Railway imposent $PORT
BASE = os.path.dirname(os.path.abspath(__file__))
KEYS = os.path.join(BASE, "keys")

if os.environ.get("PRIVATE_KEY_B64"):          # en ligne : clé privée fournie en secret
    PRIV = serialization.load_pem_private_key(base64.b64decode(os.environ["PRIVATE_KEY_B64"]), password=None)
elif os.path.exists(os.path.join(KEYS, f"{ME}_private.pem")):
    PRIV = load_private_key(os.path.join(KEYS, f"{ME}_private.pem"))      # clé privée de CE nœud seulement
else:
    print("Clé privée absente : lancez  python setup_keys.py  (ou définissez PRIVATE_KEY_B64)")
    sys.exit(1)
PUBS = {a: load_public_key(os.path.join(KEYS, f"{a}_public.pem")) for a in ACTORS}  # annuaire public
ROLES = {a: v["role"] for a, v in ACTORS.items()}
if PEER_URLS:
    PEERS = {a: u.rstrip("/") for a, u in PEER_URLS.items() if a != ME and a in ACTORS}
else:
    PEERS = {a: f"http://{HOST}:{v['port']}" for a, v in ACTORS.items() if a != ME}

validator = Validator(PUBS, ROLES, PATIENTS)
bc = Blockchain(os.path.join(BASE, "data", f"{ME}_chain.json"), validator)
LOG = collections.deque(maxlen=50)
app = Flask(__name__)


def now():
    return datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def log(msg):
    LOG.appendleft((datetime.datetime.now().strftime("%H:%M:%S"), msg))
    print(f"[{ME}:{PORT}] {msg}", flush=True)


def fmt_ts(ts):
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return str(ts)


# ------------------------------------------------------------------ réseau
def fetch_chain(url):
    try:
        return requests.get(url + "/api/chain", timeout=NET_TIMEOUT).json()["chain"]
    except Exception:
        return None


def sync_with_network(force=False):
    """Consensus : adopter la chaîne VALIDE la plus longue parmi les pairs."""
    best = None
    for name, url in PEERS.items():
        ch = fetch_chain(url)
        if ch is None:
            continue
        ok, _ = validator.validate_chain(ch)
        if ok and (best is None or len(ch) > len(best[1])):
            best = (name, ch)
    if best and bc.replace_chain(best[1], force=force):
        log(f"Chaîne remplacée par celle de '{best[0]}' ({len(best[1])} blocs) — règle de la chaîne valide la plus longue")
        return True
    return False


def broadcast(block):
    res = {}
    for name, url in PEERS.items():
        try:
            r = requests.post(url + "/api/block", json=block, timeout=NET_TIMEOUT + 1).json()
            res[name] = r.get("status") + ("" if r.get("status") == "accepte" else f" ({r.get('message')})")
        except Exception:
            res[name] = "hors ligne"
    return res


def background_sync():
    while True:
        time.sleep(SYNC_INTERVAL)
        try:
            sync_with_network(force=False)
        except Exception as e:
            print("sync error", e)


# ------------------------------------------------------------------ vues
def records():
    out = []
    with bc.lock:
        chain = copy.deepcopy(bc.chain)
    for b in chain[1:]:
        for tx in b.get("transactions", []) if isinstance(b, dict) else []:
            try:
                med = decrypt_as(tx.get("medical", {}), ME, PRIV)
                bil = decrypt_as(tx.get("billing", {}), ME, PRIV)
                ok, why = validator.validate_tx(tx)
                name = (med or bil or {}).get("patient_name")
                out.append(dict(
                    block=b.get("index"), hash=b.get("hash", ""), time=fmt_ts(tx.get("timestamp")),
                    patient=tx.get("patient"), patient_name=name,
                    author=ACTORS.get(tx.get("author"), {}).get("name", tx.get("author")),
                    medical=med, billing=bil, sig_ok=ok, sig_why=why,
                    med_ct=tx.get("medical", {}).get("ciphertext", "")[:60],
                    bil_ct=tx.get("billing", {}).get("ciphertext", "")[:60],
                    med_readers=", ".join(tx.get("medical", {}).get("keys", {}).keys()),
                    bil_readers=", ".join(tx.get("billing", {}).get("keys", {}).keys()),
                ))
            except Exception as e:
                out.append(dict(block=b.get("index"), error=str(e)))
    return out


COLORS = {"medecin": "#1d4ed8", "patient": "#047857", "admin": "#b45309", "directeur": "#6d28d9"}


@app.route("/")
def index():
    valid, errors = bc.validate()
    recs = records()
    total = sum(float(r["billing"]["tarif"]) for r in recs if r.get("billing"))
    with bc.lock:
        blocks = copy.deepcopy(bc.chain)
    return render_template_string(TEMPLATE, me=MY, me_id=ME, role=ROLE, port=PORT, color=COLORS[ROLE],
                                  valid=valid, errors=errors, recs=recs, total=total, blocks=blocks,
                                  length=len(blocks), difficulty=DIFFICULTY, log=list(LOG),
                                  patients=[(p, ACTORS[p]["name"]) for p in PATIENTS],
                                  render_time=now(), fmt_ts=fmt_ts, msg=request.args.get("msg"),
                                  msg_ok=request.args.get("ok", "1") == "1")


# ---- écriture : réservée au médecin
@app.route("/exam", methods=["POST"])
def add_exam():
    if ROLE != "medecin":
        log(f"Refus : le rôle '{ROLE}' n'a pas le droit d'écrire")
        abort(403)
    f = request.form
    patient = f.get("patient", "")
    if patient not in PATIENTS:
        return redirect(url_for("index", msg=f"Refusé : patient '{patient}' inconnu de la clinique", ok=0))
    diag, trait, acte = (f.get(k, "").strip() for k in ("diagnostic", "traitement", "acte"))
    try:
        tarif = float(f.get("tarif", ""))
        assert tarif > 0
    except Exception:
        return redirect(url_for("index", msg="Refusé : tarif invalide", ok=0))
    if not (diag and trait and acte):
        return redirect(url_for("index", msg="Refusé : tous les champs sont obligatoires", ok=0))

    pname = ACTORS[patient]["name"]
    medical = encrypt_for({"patient_name": pname, "diagnostic": diag, "traitement": trait},
                          {a: PUBS[a] for a in MEDICAL_READERS + [patient]})
    billing = encrypt_for({"patient_name": pname, "acte": acte, "tarif": tarif},
                          {a: PUBS[a] for a in BILLING_READERS + [patient]})
    tx = {"id": str(uuid.uuid4()), "type": "EXAMEN", "author": ME, "patient": patient,
          "timestamp": time.time(), "medical": medical, "billing": billing}
    tx["signature"] = sign(PRIV, tx_payload(tx))
    t0 = time.time()
    block = bc.mine_transaction(tx)
    dt = time.time() - t0
    log(f"Examen pour {pname} miné dans le bloc #{block['index']} (nonce={block['nonce']}, {dt:.2f}s, hash={block['hash'][:16]}…)")
    res = broadcast(block)
    log("Diffusion : " + ", ".join(f"{k}={v}" for k, v in res.items()))
    return redirect(url_for("index", msg=f"Examen enregistré dans le bloc #{block['index']} et diffusé"))


# ---- API pair-à-pair
@app.route("/api/block", methods=["POST"])
def api_block():
    block = request.get_json(silent=True)
    status, msg = bc.receive_block(block)
    if status == "accepte":
        log(f"Bloc #{block['index']} reçu, vérifié (hash, PoW, signature) et ajouté")
    elif status == "en_retard":
        log("Bloc en avance reçu → synchronisation")
        sync_with_network()
    else:
        log(f"Bloc REFUSÉ : {msg}")
    return jsonify(status=status, message=msg)


@app.route("/api/chain")
def api_chain():
    with bc.lock:
        return jsonify(node=ME, length=len(bc.chain), chain=bc.chain)


@app.route("/api/status")
def api_status():
    valid, _ = bc.validate()
    return jsonify(node=ME, port=PORT, length=len(bc.chain), valid=valid, last_hash=bc.chain[-1].get("hash"))


@app.route("/api/peers")
def api_peers():
    out = []
    for name, url in PEERS.items():
        try:
            s = requests.get(url + "/api/status", timeout=min(NET_TIMEOUT, 3)).json()
            out.append(dict(name=ACTORS[name]["name"], port=url, online=True,
                            length=s["length"], valid=s["valid"]))
        except Exception:
            out.append(dict(name=ACTORS[name]["name"], port=url, online=False))
    return jsonify(out)


# ---- démonstrations de sécurité
@app.route("/tamper", methods=["POST"])
def tamper():
    """Simule un attaquant qui modifie directement un bloc stocké sur CE nœud."""
    i = int(request.form.get("block", 1))
    remine = request.form.get("remine") == "1"
    with bc.lock:
        if not 1 <= i < len(bc.chain):
            return redirect(url_for("index", msg="Bloc inexistant", ok=0))
        b = bc.chain[i]
        if b["transactions"]:
            tx = b["transactions"][0]
            old = tx["patient"]
            tx["patient"] = next((p for p in PATIENTS if p != old), old)
            what = f"patient '{old}' → '{tx['patient']}'"
        else:
            b["timestamp"] += 1
            what = "timestamp"
        if remine:
            mine(b)
            what += " + PoW recalculée par l'attaquant"
        bc.save()
    log(f"ATTAQUE simulée sur le bloc #{i} : {what}")
    return redirect(url_for("index", msg=f"Bloc #{i} modifié ({what})", ok=0))


@app.route("/repair", methods=["POST"])
def repair():
    if sync_with_network(force=True):
        return redirect(url_for("index", msg="Chaîne restaurée depuis le réseau"))
    return redirect(url_for("index", msg="Aucune chaîne valide différente trouvée chez les pairs", ok=0))


@app.route("/forge", methods=["POST"])
def forge():
    """Un acteur non médecin tente d'écrire un examen en se faisant passer pour le médecin."""
    if ROLE == "medecin":
        abort(400)
    p = PATIENTS[0]
    tx = {"id": str(uuid.uuid4()), "type": "EXAMEN", "author": "medecin", "patient": p,
          "timestamp": time.time(),
          "medical": encrypt_for({"patient_name": ACTORS[p]["name"], "diagnostic": "FAUX", "traitement": "FAUX"},
                                 {a: PUBS[a] for a in MEDICAL_READERS + [p]}),
          "billing": encrypt_for({"patient_name": ACTORS[p]["name"], "acte": "Chirurgie (fausse)", "tarif": 9999},
                                 {a: PUBS[a] for a in BILLING_READERS + [p]})}
    tx["signature"] = sign(PRIV, tx_payload(tx))   # signé avec la clé de l'usurpateur !
    with bc.lock:
        block = mine({"index": len(bc.chain), "timestamp": time.time(),
                      "previous_hash": bc.chain[-1]["hash"], "transactions": [tx], "nonce": 0})
    local = bc.receive_block(copy.deepcopy(block))
    res = broadcast(block)
    log(f"Tentative d'usurpation (auteur='medecin', signé par '{ME}') → local : {local[0]} ({local[1]})")
    log("Réponses des pairs : " + ", ".join(f"{k}={v}" for k, v in res.items()))
    return redirect(url_for("index", msg="Faux examen refusé par le réseau (voir journal)", ok=0))


TEMPLATE = r"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>{{ me.name }} — nœud :{{ port }}</title>
<style>
*{box-sizing:border-box}body{font-family:"Segoe UI",system-ui,Arial,sans-serif;margin:0;background:#eef1f7;color:#1f2937}
header{background:{{ color }};color:#fff;padding:14px 26px;display:flex;justify-content:space-between;align-items:center;gap:20px}
header h1{margin:0;font-size:23px}.sub{opacity:.9;font-size:13px;margin-top:3px}
#clock{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums;text-align:right}
#clock small{display:block;font-size:12px;font-weight:400;opacity:.85}
main{padding:18px 26px;max-width:1350px;margin:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}
.card{background:#fff;border-radius:10px;padding:14px 18px;box-shadow:0 1px 3px rgba(0,0,0,.08);margin-bottom:14px}
.card h2{font-size:16px;margin:0 0 10px}
.ok{color:#047857;font-weight:600}.bad{color:#b91c1c;font-weight:600}
.alert{background:#fee2e2;border:2px solid #b91c1c;color:#7f1d1d;border-radius:10px;padding:12px 18px;margin-bottom:14px}
.good{background:#d1fae5;border:2px solid #047857;color:#064e3b;border-radius:10px;padding:10px 18px;margin-bottom:14px}
.flash{padding:10px 16px;border-radius:8px;margin-bottom:14px;font-weight:600}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{border-bottom:1px solid #e5e7eb;padding:7px 8px;text-align:left;vertical-align:top}
th{background:#f8fafc}
.lock{color:#6b7280;font-family:Consolas,monospace;font-size:11px;word-break:break-all}
.mono{font-family:Consolas,monospace;font-size:11px;word-break:break-all}
input,select{padding:7px;border:1px solid #cbd5e1;border-radius:6px;width:100%;margin:3px 0 8px}
button{background:{{ color }};color:#fff;border:0;border-radius:6px;padding:8px 14px;cursor:pointer;font-weight:600}
button.red{background:#b91c1c}button.gray{background:#475569}
.row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600}
.on{background:#d1fae5;color:#065f46}.off{background:#fee2e2;color:#991b1b}
.total{font-size:30px;font-weight:800;color:{{ color }}}
.logline{font-family:Consolas,monospace;font-size:12px;border-bottom:1px dashed #e5e7eb;padding:3px 0}
</style></head><body>
<header>
 <div><h1>🏥 Clinique DApp — {{ me.name }}</h1>
  <div class="sub">Rôle : <b>{{ role|upper }}</b> · Nœud <b>{{ me_id }}</b> · {{ request.host_url }} · PoW difficulté {{ difficulty }}</div></div>
 <div id="clock">--<small>Page générée le {{ render_time }}</small></div>
</header>
<main>
{% if msg %}<div class="flash" style="background:{{ '#d1fae5' if msg_ok else '#fee2e2' }}">{{ msg }}</div>{% endif %}

{% if valid %}
 <div class="good">✅ <b>Intégrité vérifiée</b> — {{ length }} blocs : hash, preuve de travail, chaînage et signatures valides.</div>
{% else %}
 <div class="alert"><b>🚨 CHAÎNE CORROMPUE DÉTECTÉE sur ce nœud</b> — les données suivantes ne sont plus fiables :
  <ul>{% for e in errors %}<li>{{ e }}</li>{% endfor %}</ul>
  Les pairs refusent cette chaîne. <form method="post" action="/repair" style="display:inline"><button>🔄 Restaurer depuis le réseau (consensus)</button></form></div>
{% endif %}

<div class="grid">
 <div class="card"><h2>⛓️ Ma blockchain</h2>
  Longueur : <b>{{ length }}</b> blocs<br>Dernier hash : <span class="mono">{{ blocks[-1].hash }}</span><br>
  Statut : {% if valid %}<span class="ok">valide</span>{% else %}<span class="bad">invalide</span>{% endif %}</div>
 <div class="card"><h2>🌐 Réseau (pairs)</h2><div id="peers">chargement…</div></div>
 <div class="card"><h2>🔑 Mes droits</h2>
  {% if role=='medecin' %}Écriture : <span class="ok">OUI</span><br>Lecture : partie médicale (diagnostic, traitement)
  {% elif role=='patient' %}Écriture : <span class="bad">NON</span><br>Lecture : uniquement MON dossier (médical + facturation)
  {% elif role=='admin' %}Écriture : <span class="bad">NON</span><br>Lecture : facturation (acte, tarif) — pas le médical
  {% else %}Écriture : <span class="bad">NON</span><br>Lecture : facturation + total facturé — pas le médical{% endif %}
  <br><small>Garanti par chiffrement : seule la clé privée de ce nœud est chargée.</small></div>
</div>

{% if role=='medecin' %}
<div class="card"><h2>🩺 Enregistrer un examen clinique</h2>
<form method="post" action="/exam">
 <div class="row"><div>Patient<select name="patient">{% for p,n in patients %}<option value="{{p}}">{{n}} ({{p}})</option>{% endfor %}</select></div>
 <div>Acte<input name="acte" value="Consultation"></div></div>
 <div class="row"><div>Diagnostic<input name="diagnostic" placeholder="ex : angine"></div>
 <div>Traitement<input name="traitement" placeholder="ex : amoxicilline"></div></div>
 <div class="row"><div>Tarif (DT)<input name="tarif" type="number" step="0.001" value="40"></div>
 <div style="display:flex;align-items:end"><button style="width:100%;margin-bottom:8px">Chiffrer, signer, miner (PoW) et diffuser</button></div></div>
</form><small>Un examen enregistré ne peut être ni modifié ni supprimé : aucune fonction de modification/suppression n'existe et toute altération est détectée.</small></div>
{% endif %}

{% if role=='directeur' %}
<div class="card"><h2>💰 Total facturé par la clinique</h2><div class="total">{{ "%.3f"|format(total) }} DT</div>
<small>{{ recs|selectattr('billing')|list|length }} acte(s) facturé(s)</small></div>
{% endif %}

<div class="card"><h2>📋 Examens enregistrés sur la blockchain (vue de {{ me.name }})</h2>
<table><tr><th>Bloc</th><th>Date</th><th>Patient</th><th>Partie médicale</th><th>Facturation</th><th>Signature</th></tr>
{% for r in recs %}{% if r.error %}<tr><td>#{{r.block}}</td><td colspan=5 class="bad">bloc illisible : {{r.error}}</td></tr>{% else %}
<tr><td>#{{ r.block }}</td><td>{{ r.time }}</td>
 <td>{% if r.patient_name %}<b>{{ r.patient_name }}</b><br>{% endif %}<span class="mono">{{ r.patient }}</span></td>
 <td>{% if r.medical %}<b>Diagnostic :</b> {{ r.medical.diagnostic }}<br><b>Traitement :</b> {{ r.medical.traitement }}
     {% else %}🔒 <i>Accès refusé — chiffré</i><div class="lock">{{ r.med_ct }}…</div><small>lisible par : {{ r.med_readers }}</small>{% endif %}</td>
 <td>{% if r.billing %}<b>Acte :</b> {{ r.billing.acte }}<br><b>Tarif :</b> {{ r.billing.tarif }} DT
     {% else %}🔒 <i>Accès refusé — chiffré</i><div class="lock">{{ r.bil_ct }}…</div><small>lisible par : {{ r.bil_readers }}</small>{% endif %}</td>
 <td>{% if r.sig_ok %}<span class="ok">✔ {{ r.author }}</span>{% else %}<span class="bad">✘ {{ r.sig_why }}</span>{% endif %}</td></tr>
{% endif %}{% else %}<tr><td colspan=6><i>Aucun examen pour l'instant.</i></td></tr>{% endfor %}
</table></div>

<div class="grid">
<div class="card"><h2>🛡️ Démonstrations de sécurité</h2>
 <form method="post" action="/tamper">
  <b>Intégrité :</b> modifier directement un bloc stocké sur CE nœud
  <div class="row"><select name="block" {% if length<2 %}disabled{% endif %}>{% for b in blocks[1:] %}<option value="{{b.index}}">Bloc #{{b.index}}</option>{% endfor %}</select>
  <select name="remine"><option value="0">sans recalcul</option><option value="1">avec recalcul de la PoW</option></select></div>
  <button class="red" {% if length<2 %}disabled{% endif %}>⚠️ Falsifier le bloc</button>
 </form><br>
 {% if role!='medecin' %}<form method="post" action="/forge"><b>Faux auteur :</b> injecter un examen en se faisant passer pour le médecin<br>
  <button class="red">🎭 Usurper l'identité du médecin</button></form><br>{% endif %}
 <form method="post" action="/repair" style="display:inline"><button class="gray">🔄 Synchroniser / restaurer depuis le réseau</button></form>
 <a href="/"><button class="gray" type="button">🔍 Revérifier la chaîne</button></a>
</div>
<div class="card"><h2>📝 Journal du nœud</h2>
 {% for t,m in log %}<div class="logline">[{{t}}] {{m}}</div>{% else %}<i>vide</i>{% endfor %}</div>
</div>

<div class="card"><h2>🔎 Explorateur de blocs</h2>
<table><tr><th>#</th><th>Horodatage</th><th>Nonce</th><th>Hash précédent</th><th>Hash</th><th>Tx</th></tr>
{% for b in blocks|reverse %}<tr><td>{{b.index}}</td><td>{{ fmt_ts(b.timestamp) }}</td><td>{{b.nonce}}</td>
<td class="mono">{{ b.previous_hash[:24] }}…</td><td class="mono">{{ b.hash[:24] }}…</td><td>{{ b.transactions|length }}</td></tr>{% endfor %}
</table></div>
</main>
<script>
function tick(){const d=new Date();document.getElementById('clock').firstChild.textContent=
 d.toLocaleDateString('fr-FR',{weekday:'long',day:'2-digit',month:'2-digit',year:'numeric'})+' — '+d.toLocaleTimeString('fr-FR');}
setInterval(tick,1000);tick();
const RL={{ length|tojson }}, RV={{ valid|tojson }};
async function poll(){
 try{const s=await (await fetch('/api/status')).json(); if(s.length!==RL||s.valid!==RV){location.href='/';return;}}catch(e){}
 try{const p=await (await fetch('/api/peers')).json();
  document.getElementById('peers').innerHTML=p.map(x=>`<div>${x.name} <small class=mono>${x.port}</small> — `+(x.online?
   `<span class="badge on">EN LIGNE</span> ${x.length} blocs ${x.valid?'✔':'<span class="bad">✘ corrompu</span>'}`:
   `<span class="badge off">HORS LIGNE</span>`)+`</div>`).join('');}catch(e){}
}
setInterval(poll,3000);poll();
</script></body></html>"""


if __name__ == "__main__":
    log(f"Démarrage du nœud '{ME}' ({MY['name']}) sur le port {PORT} — chaîne locale : {len(bc.chain)} blocs")
    if sync_with_network():
        log("Chaîne récupérée auprès du réseau au démarrage")
    threading.Thread(target=background_sync, daemon=True).start()
    app.run(host=BIND_HOST, port=PORT, debug=False, threaded=True)
