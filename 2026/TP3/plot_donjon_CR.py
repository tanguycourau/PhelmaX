#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
plot_donjon_power.py
====================
Relit un ou plusieurs listings DONJON (ex. CoreUOXCouple.x2m_) et produit
UNE figure par fichier :

  - à gauche : carte 2D en couleur du % de puissance du coeur par assemblage ;
  - à droite : courbe 1D en z de la puissance (ou du flux) de TOUT le coeur ;
  - si --assembly est donné : en plus, des courbes en z pour CET assemblage
    (puissance, flux, température combustible T-FUEL, densité modérateur D-COOL).

Données lues dans le listing (dernière occurrence de chacune)
-------------------------------------------------------------
  CHANNEL POWERS IN RADIAL PLANE (kW)  imprimé par FLPOW: ... EDIT 2   (facultatif)
  POWER-DISTR (W, nz*ny*nx)            dump de l'objet Power  : Power := UTL: Power :: DUMP ;
  FLUX-DISTR  (ng*nz*ny*nx)            idem
  T-FUEL, D-COOL (nplans*nassemblages) dump de Fmap : Fmap := UTL: Fmap :: STEP UP 'PARAM' DUMP ;
                                       (rangés plan par plan : indice = plan*nassemblages + assemblage)

Exemples
--------
  python plot_donjon_power.py fichier.x2m_
  python plot_donjon_power.py *.x2m_ --outdir figs
  python plot_donjon_power.py fichier.x2m_ --assembly H8
  python plot_donjon_power.py fichier.x2m_ --assembly H8 --vars tfuel,dcool
  python plot_donjon_power.py fichier.x2m_ --xy 8,8 --meshz 0,20,...,380 --csv

Désignation d'un assemblage (grille 15x15 du coeur, comme dans le listing FLPOW)
  --assembly H8   lettre = ligne (A en haut ... O en bas), nombre = colonne (1 à 15)
  --xy 8,8        x = colonne (1 à 15), y = ligne (1 = A, 15 = O)

Options
-------
  --quantity {power,flux}  courbe en z de tout le coeur (défaut : power)
  --vars LISTE             courbes de l'assemblage parmi power,flux,tfuel,dcool
                           (défaut : toutes)
  --midplane               carte 2D = plan axial médian au lieu de la puissance intégrée
  --meshz LISTE            frontières axiales en cm (nz+1 valeurs) ; sinon n° de plan K
  --norm {percent,mean}    carte 2D : % de la puissance du coeur (somme = 100, défaut)
                           ou facteur de puissance P/P_moyenne (moyenne = 1)
  --splitx N               facteur de découpage radial (SPLITX) du calcul de flux :
                           les mailles sont resommées par assemblage (défaut 1)
  --nx/--ny                dimensions radiales sans découpage (défaut 17 17)
  --nz N                   nombre total de plans axiaux ; par défaut déduit de la
                           taille de POWER-DISTR (donc valable avec SPLITZ > 1)
  --csv                    écrit aussi les profils de l'assemblage dans un fichier CSV
  --outdir DIR             dossier de sortie (défaut : à côté du fichier)
  --show                   affiche aussi les figures
"""

import argparse
import csv
import os
import re
import sys

import numpy as np
import matplotlib

FLOAT_RE = re.compile(r"[-+]?\d+\.?\d*(?:[Ee][-+]?\d+)?")
VAR_INFO = {
    "power": "Puissance",
    "flux": "Flux",
    "tfuel": "T-FUEL",
    "dcool": "D-COOL",
}


# --------------------------------------------------------------------------
# Lecture du listing
# --------------------------------------------------------------------------
def read_channel_map(lines):
    """Dernière carte « CHANNEL POWERS IN RADIAL PLANE » -> (lignes, colonnes, kW) ou None."""
    starts = [i for i, l in enumerate(lines) if "CHANNEL POWERS IN RADIAL PLANE" in l]
    if not starts:
        return None
    i = starts[-1] + 1
    cells, row_order, col_order, header = {}, [], [], None
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("--o--") or "MAXIMUM BUNDLE POWER" in s:
            break
        tok = s.split()
        if tok and all(t == "--" or t.isdigit() for t in tok) and any(t.isdigit() for t in tok):
            header = tok
        elif tok and header and re.fullmatch(r"[A-Za-z]", tok[0]) and len(tok) - 1 == len(header):
            letter = tok[0].upper()
            if letter not in row_order:
                row_order.append(letter)
            for h, v in zip(header, tok[1:]):
                if h == "--":
                    continue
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


def _collect_floats(lines, i):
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


def read_dumped_block(lines, name):
    """Bloc dumpé (UTL: ... DUMP) : nom seul sur une ligne puis valeurs. Dernier trouvé."""
    idx = [i for i, l in enumerate(lines) if l.strip() == name]
    return _collect_floats(lines, idx[-1] + 1) if idx else None


def read_param(lines, name):
    """Paramètre du Fmap dumpé (STEP UP 'PARAM' DUMP) : dernière occurrence de P-VALUE."""
    idx = [i for i, l in enumerate(lines)
           if l.strip() == "P-NAME" and i + 2 < len(lines) and lines[i + 2].strip() == name]
    if not idx:
        return None
    for j in range(idx[-1], min(idx[-1] + 40, len(lines))):
        if lines[j].strip() == "P-VALUE":
            return _collect_floats(lines, j + 1)
    return None


def read_scalar(lines, pattern):
    for l in reversed(lines):
        m = re.search(pattern, l)
        if m:
            return float(m.group(1))
    return None


# --------------------------------------------------------------------------
# Désignation de l'assemblage
# --------------------------------------------------------------------------
def parse_assembly(args):
    """Retourne (ligne0, colonne0, étiquette) en indices 0-based de la grille 15x15, ou None."""
    if args.assembly:
        m = re.fullmatch(r"\s*([A-Za-z])\s*0*(\d{1,2})\s*", args.assembly)
        if not m:
            sys.exit("--assembly : format attendu 'H8' (lettre = ligne, nombre = colonne)")
        r = ord(m.group(1).upper()) - ord("A")
        c = int(m.group(2)) - 1
    elif args.xy:
        try:
            x, y = [int(v) for v in args.xy.split(",")]
        except ValueError:
            sys.exit("--xy : format attendu 'x,y' (ex. 8,8)")
        r, c = y - 1, x - 1
    else:
        return None
    n = args.nx - 2
    if not (0 <= r < n and 0 <= c < n):
        sys.exit(f"Assemblage hors de la grille {n}x{n}")
    return r, c, f"{chr(ord('A') + r)}{c + 1}"


# --------------------------------------------------------------------------
# Figure
# --------------------------------------------------------------------------
def plot_file(path, args, plt):
    with open(path, "r", errors="replace") as f:
        lines = f.read().splitlines()

    nx, ny = args.nx, args.ny
    sx = args.splitx
    nxs, nys = nx * sx, ny * sx          # mailles radiales du calcul de flux
    chan = read_channel_map(lines)

    pow3d = read_dumped_block(lines, "POWER-DISTR")
    flux3d = read_dumped_block(lines, "FLUX-DISTR")

    # nombre de plans axiaux : option, sinon déduit de POWER-DISTR (valable avec SPLITZ > 1)
    if args.nz:
        nz = args.nz
    elif pow3d is not None and pow3d.size % (nxs * nys) == 0:
        nz = pow3d.size // (nxs * nys)
    else:
        nz = 19
    ntot = nxs * nys * nz

    def coarsen(a, how):
        """Resomme (puissance) ou moyenne (flux) les mailles SPLITX x SPLITX par assemblage."""
        if sx == 1:
            return a
        lead = a.shape[:-2]
        a = a.reshape(*lead, ny, sx, nx, sx)
        return a.sum(axis=(-3, -1)) if how == "sum" else a.mean(axis=(-3, -1))

    if pow3d is not None and pow3d.size == ntot:
        pow3d = coarsen(pow3d.reshape(nz, nys, nxs), "sum")  # x varie le plus vite, puis y, puis z
    else:
        if pow3d is not None:
            print(f"[{path}] POWER-DISTR : {pow3d.size} valeurs, attendu {ntot} -> ignoré "
                  f"(vérifier --nz / --splitx)")
        pow3d = None

    if flux3d is not None and flux3d.size % ntot == 0:
        flux3d = coarsen(flux3d.reshape(flux3d.size // ntot, nz, nys, nxs), "mean")  # (groupe, z, y, x)
    else:
        if flux3d is not None:
            print(f"[{path}] FLUX-DISTR : {flux3d.size} valeurs, incompatible avec {ntot} -> ignoré")
        flux3d = None

    ptot_w = read_scalar(lines, r"COMPUTED TOTAL POWER\s*:\s*([-+0-9.Ee]+)")

    if chan is None and pow3d is None:
        print(f"[{path}] ni carte radiale (FLPOW: EDIT 2) ni POWER-DISTR -> ignoré")
        return

    ncore = nx - 2  # coeur 15x15 entouré d'un anneau de réflecteur (17x17)
    letters = [chr(ord("A") + i) for i in range(ncore)]
    core_rows, core_cols = letters, list(range(1, ncore + 1))

    # masque des assemblages actifs (grille 15x15) -> ordre des canaux = ligne par ligne
    if chan is not None:
        mask = chan[2] > 0
    else:
        mask = pow3d.sum(axis=0)[1:-1, 1:-1] > 0
    n_assy = int(mask.sum())
    chan_index = -np.ones(mask.shape, dtype=int)
    chan_index[mask] = np.arange(n_assy)

    sel = parse_assembly(args)
    if sel is not None and not mask[sel[0], sel[1]]:
        sys.exit(f"{sel[2]} n'est pas un assemblage du coeur (zone réflecteur / hors coeur)")

    # ----------------- coordonnée axiale -----------------
    if args.meshz:
        zb = np.array(args.meshz)
        if zb.size != nz + 1:
            sys.exit(f"--meshz : {nz + 1} valeurs attendues, {zb.size} reçues")
        zc = 0.5 * (zb[1:] + zb[:-1])
        xlabel = "z (cm)"
    else:
        zc = np.arange(1, nz + 1, dtype=float)
        xlabel = "n° de plan axial K"

    # ----------------- mise en page -----------------
    vars_sel = []
    if sel is not None:
        vars_sel = [v for v in args.vars if v in VAR_INFO]
    n_right = 1 + len(vars_sel)
    fig = plt.figure(figsize=(14.5, max(6.2, 2.7 * n_right + 1.2)))
    gs = fig.add_gridspec(n_right, 2, width_ratios=[1.1, 1])
    ax1 = fig.add_subplot(gs[:, 0])

    # ----------------- carte 2D -----------------
    ring = ["R"]
    percent = args.norm == "percent"

    def scale(raw):
        """% de la puissance totale (somme = 100) ou facteur P/P_moyenne (moyenne = 1)."""
        pos = raw > 0
        return 100.0 * raw / raw.sum() if percent else raw / raw[pos].mean()

    if args.midplane and pow3d is not None:
        k = nz // 2
        if args.quantity == "power":
            plane = pow3d[k]
            data = 100.0 * plane / pow3d.sum() if percent else plane / plane[plane > 0].mean()
            title2d = (f"Plan médian (K={k + 1}) : "
                       + ("% de la puissance du coeur par maille" if percent
                          else "P / P_moy par maille du plan"))
        elif flux3d is not None:
            data = 100.0 * flux3d[0][k] / flux3d[0][k].max()
            title2d = f"Plan médian (K={k + 1}) : flux groupe 1 (% du max du plan)"
        else:
            sys.exit("--midplane --quantity flux : FLUX-DISTR absent du listing")
        rows, cols = ring + core_rows + ring, ring + core_cols + ring
        off = 1
    else:
        if chan is not None:
            raw = chan[2]
        else:
            raw = pow3d.sum(axis=0)[1:-1, 1:-1]   # puissance de chaque assemblage = somme sur TOUS les plans
        data = scale(raw)
        rows, cols, off = core_rows, core_cols, 0
        title2d = ("% de la puissance du coeur par assemblage" if percent
                   else "Facteur de puissance radial P / P_moy par assemblage")

    flux_map = args.midplane and args.quantity == "flux"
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
    if flux_map:
        cb.set_label("% du max du plan")
    elif percent:
        cb.set_label("% de la puissance totale")
    else:
        cb.set_label("P / P_moyenne")
    if not flux_map:
        pos = data > 0
        n_pos = int(pos.sum())
        if percent:
            ax1.set_xlabel(f"{n_pos} mailles/assemblages  |  somme = {data[pos].sum():.1f} %  |  "
                           f"moyenne = {data[pos].mean():.3f} %  |  max/moy = {vmax / data[pos].mean():.3f}")
        else:
            ax1.set_xlabel(f"{n_pos} mailles/assemblages  |  moyenne = {data[pos].mean():.3f}  |  "
                           f"max (facteur de pointe) = {vmax:.3f}")
    if sel is not None:
        from matplotlib.patches import Rectangle
        ax1.add_patch(Rectangle((sel[1] + off - 0.5, sel[0] + off - 0.5), 1, 1,
                                fill=False, ec="magenta", lw=3))

    # ----------------- courbe 1D : tout le coeur -----------------
    axc = fig.add_subplot(gs[0, 1])
    if args.quantity == "power" and pow3d is not None:
        prof = pow3d.sum(axis=(1, 2))
        y = 100.0 * prof / prof.sum()
        ylabel, ttl = "% de la puissance du coeur", "Puissance axiale du coeur (somme par plan)"
    elif args.quantity == "flux" and flux3d is not None:
        prof = flux3d[0].sum(axis=(1, 2))
        y = prof / prof.max()
        ylabel, ttl = "flux g1 / max", "Flux axial du coeur (groupe 1, somme par plan)"
    else:
        prof = None
    if prof is not None:
        axc.plot(zc, y, "o-", color="tab:red", lw=2)
        axc.set_ylabel(ylabel)
        axc.set_title(ttl)
        axc.grid(alpha=0.3)
        act = prof > 0
        axc.set_xlabel(f"{xlabel}\nmax/moy (plans actifs) = {prof.max() / prof[act].mean():.3f}"
                       if n_right == 1 else "")
    else:
        axc.axis("off")
        axc.text(0.5, 0.5,
                 f"Profil axial indisponible : {'POWER-DISTR' if args.quantity == 'power' else 'FLUX-DISTR'}"
                 " absent du listing.\nAjouter après le dernier FLPOW: :\n    Power := UTL: Power :: DUMP ;",
                 ha="center", va="center", fontsize=10,
                 bbox=dict(boxstyle="round", fc="#fff3cd", ec="#e0b000"))

    # ----------------- courbes 1D : assemblage choisi -----------------
    csv_cols = {}
    if sel is not None:
        r, c, lab = sel
        ir, ic = r + 1, c + 1  # indices dans la grille 17x17 (anneau de réflecteur)
        for n, v in enumerate(vars_sel, start=1):
            ax = fig.add_subplot(gs[n, 1], sharex=axc if prof is not None else None)
            ok = True
            if v == "power":
                if pow3d is None:
                    ok = False
                else:
                    yy = pow3d[:, ir, ic] / 1e3
                    ax.plot(zc, yy, "o-", color="tab:red", lw=2)
                    ax.set_ylabel("kW par plan")
                    ax.set_title(f"Puissance de l'assemblage {lab} (total {yy.sum():.0f} kW)")
                    csv_cols["power_kW"] = (zc, yy)
            elif v == "flux":
                if flux3d is None:
                    ok = False
                else:
                    cols_g = plt.cm.tab10.colors
                    for g in range(flux3d.shape[0]):
                        yy = flux3d[g][:, ir, ic]
                        ax.plot(zc, yy, "o-", color=cols_g[g % 10], lw=2, label=f"groupe {g + 1}")
                        csv_cols[f"flux_g{g + 1}"] = (zc, yy)
                    ax.set_ylabel("flux (unités DONJON)")
                    ax.set_title(f"Flux de l'assemblage {lab}")
                    ax.legend(fontsize=8)
            else:  # tfuel / dcool
                name, unit = ("T-FUEL", "K") if v == "tfuel" else ("D-COOL", "g/cm³")
                arr = read_param(lines, name)
                if arr is None:
                    ok = False
                else:
                    nb = arr.size // n_assy
                    if nb * n_assy != arr.size:
                        print(f"[{path}] {name} : {arr.size} valeurs non multiple de {n_assy} assemblages")
                        ok = False
                    else:
                        prof_a = arr.reshape(nb, n_assy)[:, chan_index[r, c]]  # plan par plan
                        nref2 = nz - nb                # plans de réflecteur (bas + haut), absents du Fmap
                        if nb == 1:
                            kk = np.array([nz // 2])       # un seul bloc combustible : point unique
                        elif nref2 >= 0 and nref2 % 2 == 0:
                            kk = np.arange(nb) + nref2 // 2   # réflecteur inférieur = nref2/2 plans
                        else:
                            kk = None
                        if kk is None:
                            print(f"[{path}] {name} : {nb} plans axiaux dans le Fmap, "
                                  f"incompatible avec nz={nz} -> axe = indice de plan Fmap")
                            xx = np.arange(1, nb + 1, dtype=float)
                        else:
                            xx = zc[kk]
                        ax.plot(xx, prof_a, "o-", color="tab:blue" if v == "dcool" else "tab:orange", lw=2)
                        ax.set_ylabel(f"{name} ({unit})")
                        ax.set_title(f"{name} de l'assemblage {lab}"
                                     + (f"  —  Fmap à {nb} plan(s) axial(aux)" if nb == 1 else ""))
                        csv_cols[name] = (xx, prof_a)
            if not ok:
                ax.axis("off")
                ax.text(0.5, 0.5, f"{VAR_INFO[v]} : donnée absente du listing", ha="center",
                        va="center", fontsize=10, bbox=dict(boxstyle="round", fc="#fff3cd", ec="#e0b000"))
            else:
                ax.grid(alpha=0.3)
            if n == n_right - 1:
                ax.set_xlabel(xlabel)

    sub = os.path.basename(path)
    if ptot_w:
        sub += f"  —  P = {ptot_w / 1e6:.0f} MW"
    if sel is not None:
        sub += f"  —  assemblage {sel[2]}"
    fig.suptitle(sub, fontsize=13, fontweight="bold")
    fig.tight_layout()

    outdir = args.outdir or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0].rstrip("_")
    suffix = "_power" + (f"_{sel[2]}" if sel else "")
    out = os.path.join(outdir, stem + suffix + ".png")
    fig.savefig(out, dpi=150)
    print(f"[{path}] -> {out}")

    if args.csv and csv_cols:
        outc = os.path.join(outdir, f"{stem}_{sel[2]}_zprofile.csv")
        with open(outc, "w", newline="") as fc:
            w = csv.writer(fc, delimiter=";")
            for k_, (xx, yy) in csv_cols.items():
                w.writerow([k_ + " : " + xlabel] + [f"{v:.6g}" for v in xx])
                w.writerow([k_] + [f"{v:.6g}" for v in yy])
        print(f"[{path}] -> {outc}")

    if args.show:
        plt.show()
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--quantity", choices=["power", "flux"], default="power")
    ap.add_argument("--assembly", default=None, help="ex. H8 (lettre = ligne, nombre = colonne)")
    ap.add_argument("--xy", default=None, help="ex. 8,8 (x = colonne, y = ligne, de 1 à 15)")
    ap.add_argument("--vars", type=lambda s: [v.strip().lower() for v in s.split(",")],
                    default=["power", "flux", "tfuel", "dcool"])
    ap.add_argument("--midplane", action="store_true")
    ap.add_argument("--meshz", type=lambda s: [float(v) for v in s.split(",")], default=None)
    ap.add_argument("--nx", type=int, default=17)
    ap.add_argument("--ny", type=int, default=17)
    ap.add_argument("--nz", type=int, default=None)
    ap.add_argument("--splitx", type=int, default=1)
    ap.add_argument("--norm", choices=["percent", "mean"], default="percent")
    ap.add_argument("--csv", action="store_true")
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    bad = [v for v in args.vars if v not in VAR_INFO]
    if bad:
        sys.exit(f"--vars : valeurs inconnues {bad} (choix : {', '.join(VAR_INFO)})")

    if not args.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for p in args.files:
        plot_file(p, args, plt)


if __name__ == "__main__":
    main()
