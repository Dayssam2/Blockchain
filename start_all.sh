#!/bin/bash
cd "$(dirname "$0")"
python3 setup_keys.py
for a in medecin patient1 patient2 admin directeur; do
  python3 node.py $a > "log_$a.txt" 2>&1 &
  echo "$a lancé (PID $!)"
done
