#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
plot_donjon_power.py
====================
Relit un ou plusieurs listings DONJON (ex. CoreUOXCouple.x2m_) et produit
UNE figure par fichier :

  - à gauche : carte 2D en couleur (15x15) du % de puissance du coeur
               dégagée par assemblage (canal) ;
  - à droite : courbe 1D de l'évolution axiale (z) de la puissance (ou du flux).

Sources de données dans le listing
----------------------------------
1. Carte radiale  "CHANNEL POWERS IN RADIAL PLANE (kW)"
   -> imprimée par FLPOW: avec EDIT 2 (dernière occurrence utilisée).
   -> puissance de chaque assemblage intégrée sur toute la hauteur.
2. Distribution 3D  POWER-DISTR (W par maille, 17x17x19) ou FLUX-DISTR
   -> N'EST PAS imprimée par défaut : il faut la "dumper" dans l'input DONJON
      (voir README en fin de fichier). Sans elle, la courbe en z est impossible.

Usage
-----
    python plot_donjon_power.py CoreUOXCouple.x2m_
    python plot_donjon_power.py *.x2m_ --outdir figs
    python plot_donjon_power.py fichier.x2m_ --quantity flux --midplane
    python plot_donjon_power.py fichier.x2m_ --meshz 0,20,40,...,380   (20 valeurs, cm)

Options
-------
  --quantity {power,flux}  grandeur pour la courbe en z (défaut : power)
  --midplane               carte 2D = plan axial médian (nécessite POWER-DISTR)
                           au lieu de la puissance intégrée par assemblage
  --meshz LISTE            frontières axiales en cm (nz+1 valeurs). Sinon : n° de plan.
  --nx/--ny/--nz           dimensions de la grille 3D (défaut 17 17 19)
  --outdir DIR             dossier de sortie des PNG (défaut : à côté du fichier)
  --show                   affiche aussi les figures à l'écran
"""

import argparse
import os
import re
import sys

import numpy as np
import matplotlib

FLOAT_RE = re.compile(r"[-+]?\d+\.?\d*(?:[Ee][-+]?\d+)?")


# --------------------------------------------------------------------------
# Lecture de la carte radiale des puissances par canal (kW)
# --------------------------------------------------------------------------
def read_channel_map(lines):
    """Retourne (rows_labels, col_labels, array[nrow, ncol] en kW) de la DERNIERE carte."""
    starts = [i for i, l in enumerate(lines) if "CHANNEL POWERS IN RADIAL PLANE" in l]
    if not starts:
        return None
    i = starts[-1] + 1
    cells = {}  # (row_letter, col_number) -> valeur
    row_order, col_order = [], []
    header = None
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("--o--") or "MAXIMUM BUNDLE POWER" in s:
            break
        tok = s.split()
        if tok and all(t == "--" or t.isdigit() for t in tok) and any(t.isdigit() for t in tok):
            header = tok  # ligne d'en-tête de colonnes
        elif tok and header and re.fullmatch(r"[A-Za-z]", tok[0]) and len(tok) - 1 == len(header):
            letter = tok[0].upper()
            if letter not in row_order:
                row_order.append(letter)
            for h, v in zip(header, tok[1:]):
                if h == "--":
                    continue  # colonne factice
                c = int(h)
                if c not in col_order:
                    col_order.append(c)
                cells[(letter, c)] = float(v)
        i += 1
    if not cells:
        return None
    col_order.sort()
    arr = np.array([[cells.get((r, c), 0.0) for c in col_order] for r in row_order])
    return row_order, col_order, arr


# --------------------------------------------------------------------------
# Lecture d'un bloc dumpé (ex. POWER-DISTR) : nom seul sur une ligne, puis valeurs
# --------------------------------------------------------------------------
def read_dumped_block(lines, name):
    idx = [i for i, l in enumerate(lines) if l.strip() == name]
    if not idx:
        return None
    i = idx[-1] + 1
    vals = []
    while i < len(lines):
        s = lines[i].strip()
        if not s or s.startswith("->") or s.startswith("<|"):
            if vals:
                break
            i += 1
            continue
        parts = s.split()
        if all(FLOAT_RE.fullmatch(p) for p in parts):
            vals.extend(float(p) for p in parts)
        else:
            break
        i += 1
    return np.array(vals) if vals else None


def read_scalar(lines, pattern):
    for l in reversed(lines):
        m = re.search(pattern, l)
        if m:
            return float(m.group(1))
    return None


# --------------------------------------------------------------------------
# Tracé
# --------------------------------------------------------------------------
def plot_file(path, args):
    with open(path, "r", errors="replace") as f:
        lines = f.read().splitlines()

    chan = read_channel_map(lines)
    ntot = args.nx * args.ny * args.nz
    key3d = "POWER-DISTR" if args.quantity == "power" else "FLUX-DISTR"
    d3 = read_dumped_block(lines, key3d)
    if d3 is not None:
        if d3.size >= ntot and d3.size % ntot == 0:
            d3 = d3[:ntot]  # FLUX-DISTR : groupe 1 en premier
            d3 = d3.reshape(args.nz, args.ny, args.nx)  # x varie le plus vite
        else:
            print(f"[{path}] {key3d} : {d3.size} valeurs, attendu {ntot} -> ignoré")
            d3 = None
    p3d = read_dumped_block(lines, "POWER-DISTR")
    if p3d is not None and p3d.size == ntot:
        p3d = p3d.reshape(args.nz, args.ny, args.nx)
    else:
        p3d = None

    ptot_w = read_scalar(lines, r"COMPUTED TOTAL POWER\s*:\s*([-+0-9.Ee]+)")
    keff = read_scalar(lines, r"K-EFF\w*\s*[=:]\s*([-+0-9.Ee]+)")

    if chan is None and p3d is None:
        print(f"[{path}] aucune carte de puissance trouvée "
              f"(FLPOW: ... EDIT 2 ou dump de POWER-DISTR manquant) -> ignoré")
        return

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6.2),
                                   gridspec_kw={"width_ratios": [1.15, 1]})

    # ---------------- Carte 2D ----------------
    if args.midplane and d3 is not None:
        k = args.nz // 2
        rows = [chr(ord("A") + i) for i in range(args.ny)]
        cols = list(range(1, args.nx + 1))
        if args.quantity == "power":
            data = 100.0 * d3[k] / d3.sum()  # % de la puissance du coeur dans la maille
            title2d = f"Plan médian (K={k + 1}) : % de la puissance du coeur par maille"
        else:
            data = 100.0 * d3[k] / d3[k].max()  # % du flux max du plan médian
            title2d = f"Plan médian (K={k + 1}) : flux groupe 1 (% du max du plan)"
    elif chan is not None:
        rows, cols, kw = chan
        data = 100.0 * kw / kw.sum()
        title2d = "% de la puissance du coeur par assemblage"
    else:  # pas de carte canal : on intègre POWER-DISTR sur z
        plane = p3d.sum(axis=0)
        data = 100.0 * plane / plane.sum()
        rows = [chr(ord("A") + i) for i in range(args.ny)]
        cols = list(range(1, args.nx + 1))
        title2d = "% de la puissance du coeur par assemblage"

    masked = np.ma.masked_where(data <= 0.0, data)
    cmap = matplotlib.colormaps["jet"].copy()
    cmap.set_bad("white")
    im = ax1.imshow(masked, cmap=cmap, origin="upper", aspect="equal")
    ax1.set_xticks(range(len(cols)))
    ax1.set_xticklabels(cols)
    ax1.set_yticks(range(len(rows)))
    ax1.set_yticklabels(rows)
    ax1.set_title(title2d)
    vmax = masked.max()
    for (r, c), v in np.ndenumerate(data):
        if v > 0:
            ax1.text(c, r, f"{v:.2f}", ha="center", va="center", fontsize=6.5,
                     color="white" if v < 0.45 * vmax else "black")
    cb = fig.colorbar(im, ax=ax1, fraction=0.046, pad=0.03)
    flux_map = args.midplane and args.quantity == "flux"
    cb.set_label("% du max du plan" if flux_map else "% de la puissance totale")
    if not flux_map:
        n_assy = int((data > 0).sum())
        ax1.set_xlabel(f"{n_assy} mailles/assemblages  |  moyenne = {100.0 / n_assy:.3f} %  |  "
                       f"max/moy = {vmax * n_assy / 100.0:.3f}")

    # ---------------- Courbe 1D en z ----------------
    if d3 is not None:
        prof = d3.sum(axis=(1, 2))
        if args.quantity == "power":
            y = 100.0 * prof / prof.sum()
            ylabel = "% de la puissance du coeur par plan"
            ttl = "Puissance axiale (somme sur le plan radial)"
        else:
            y = prof / prof.max()
            ylabel = "Flux (groupe 1) intégré sur le plan / max"
            ttl = "Flux axial"
        if args.meshz:
            zb = np.array(args.meshz)
            if zb.size != args.nz + 1:
                sys.exit(f"--meshz : {args.nz + 1} valeurs attendues, {zb.size} reçues")
            z = 0.5 * (zb[1:] + zb[:-1])
            xlabel = "z (cm)"
        else:
            z = np.arange(1, args.nz + 1)
            xlabel = "n° de plan axial K"
        ax2.plot(z, y, "o-", color="tab:red", lw=2)
        ax2.set_xlabel(xlabel)
        ax2.set_ylabel(ylabel)
        ax2.set_title(ttl)
        ax2.grid(alpha=0.3)
        n_act = int((prof > 0).sum())
        ax2.set_xlabel(xlabel + f"\nmax/moy (plans actifs) = "
                       f"{prof.max() / prof[prof > 0].mean():.3f}   ({n_act} plans > 0)")
    else:
        ax2.axis("off")
        ax2.text(0.5, 0.5,
                 f"Profil axial indisponible :\n{key3d} non présent dans le listing.\n\n"
                 "Ajouter dans l'input DONJON, après le dernier FLPOW: :\n"
                 "    Power := UTL: Power :: DUMP ;",
                 ha="center", va="center", fontsize=11,
                 bbox=dict(boxstyle="round", fc="#fff3cd", ec="#e0b000"))

    sub = os.path.basename(path)
    if ptot_w:
        sub += f"  —  P = {ptot_w / 1e6:.0f} MW"
    fig.suptitle(sub, fontsize=13, fontweight="bold")
    fig.tight_layout()

    outdir = args.outdir or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, os.path.splitext(os.path.basename(path))[0].rstrip("_") +
                       "_power.png")
    fig.savefig(out, dpi=150)
    print(f"[{path}] -> {out}")
    if args.show:
        plt.show() 
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--quantity", choices=["power", "flux"], default="power")
    ap.add_argument("--midplane", action="store_true")
    ap.add_argument("--meshz", type=lambda s: [float(v) for v in s.split(",")], default=None)
    ap.add_argument("--nx", type=int, default=17)
    ap.add_argument("--ny", type=int, default=17)
    ap.add_argument("--nz", type=int, default=19)
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--show", action="store_true", default="store_true")
    args = ap.parse_args()

    global plt
    if not args.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for p in args.files:
        plot_file(p, args)


if __name__ == "__main__":
    main()
