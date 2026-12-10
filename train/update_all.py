"""Satu perintah untuk memperbarui semuanya setelah dataset bertambah.

Pakai (dari folder train/):   python update_all.py --data data_combine.csv
Langkah: cleaning -> EDA -> topik + model bintang + benchmark (public/profile_model.json) -> grafik -> uji paritas Python/JS
Laporan cleaning/EDA ada di train/reports/. Lalu commit + push; Vercel otomatis deploy ulang.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--data", default=os.path.join(HERE, "data_combine.csv"))
a = ap.parse_args()
clean = os.path.join(HERE, "data_clean.csv")


def run(*cmd):
    print("\n$", " ".join(cmd))
    subprocess.run(cmd, cwd=HERE, check=True)


run(sys.executable, "audit_and_clean.py", "--data", a.data, "--out", clean)
run(sys.executable, "eda.py", "--data", clean)
run(sys.executable, "profile_pipeline.py", "--data", clean)
run(sys.executable, "profile_figs.py")
run(sys.executable, "test_parity.py")  # butuh Node.js; hentikan bila hasil Python dan JS berbeda
print("\nSelesai. Model: public/profile_model.json, grafik: public/img/, laporan: train/reports/. Commit + push untuk deploy.")
