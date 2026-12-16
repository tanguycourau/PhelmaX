#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
plot_equilibre.py
=================
Exploite les deux fichiers écrits en fin de calcul par l'input d'équilibre DONJON
(EquilibreCoreUOX.x2m) :

    <prefixe>stored.txt   objet STORE : TIMESTEP et K-EFFECTIVE de tous les pas, tous les cycles
    <prefixe>BU.txt       objet Fmap   : pour chaque cycle (C0, C1, ...), l'état de chaque pas
                          (BURN-INST par assemblage, TIME du pas, NAME) + la carte de rechargement

et produit UNE figure par calcul :

  - à gauche : keff(t) de chaque cycle, de t = 0 à Tirr (propre à chaque cycle) ;
  - à droite : BU(t) d'UN assemblage suivi sur toute sa vie dans le coeur (par ex. un
               assemblage neuf), en suivant ses déplacements d'un cycle à l'autre grâce aux
               cartes de rechargement (CYCLE Cn FROM Cn-1) stockées dans le Fmap.


Usage
-----
    python plot_equilibre.py EquilibreCoreUOX_x2m_                 # préfixe commun des 2 fichiers
    python plot_equilibre.py EquilibreCoreUOX_x2m_BU.txt           # ou l'un des deux fichiers
    python plot_equilibre.py calc1_ calc2_ --outdir figs           # plusieurs calculs
    python plot_equilibre.py EquilibreCoreUOX_x2m_ --at C1:E02     # assemblage placé en E02 pendant C1
    python plot_equilibre.py EquilibreCoreUOX_x2m_ --at C3:H08 --all --avg --csv

Options
-------
  --at Cn:POS     assemblage situé en POS (colonne lettre + ligne 2 chiffres, ex. H08) pendant
                  le cycle Cn. Il est suivi vers l'arrière (jusqu'à son chargement) et vers
                  l'avant (jusqu'à sa décharge). Défaut : 1er assemblage neuf du cycle C1.
  --all           ajoute en gris les autres assemblages chargés neufs le même cycle
  --avg           ajoute le BU moyen du coeur (BURNAVG)
  --cycles C1,C3  limite les cycles tracés pour le keff
  --csv           exporte keff et BU dans un CSV
  --outdir DIR    dossier de sortie (défaut : à côté des fichiers)
  --show          affiche aussi les figures
"""

import argparse
import csv
import math
import os
import re
import sys

import numpy as np
import matplotlib

HDR = re.compile(r"^->\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+<-")


# --------------------------------------------------------------------------
# Lecture de stored.txt (keff, temps)
# --------------------------------------------------------------------------
def read_stored(path):
    L = open(path, errors="replace").read().splitlines()

    def block(name):
        i = next((k for k, l in enumerate(L) if l.strip() == name), None)
        if i is None:
            sys.exit(f"{path} : bloc {name} introuvable")
        i += 1
        v = []
        while i < len(L) and not HDR.match(L[i]):
            v += [float(x) for x in L[i].split()]
            i += 1
        return np.array(v)

    t, k = block("TIMESTEP"), block("K-EFFECTIVE")
    if t.size != k.size:
        sys.exit(f"{path} : TIMESTEP ({t.size}) et K-EFFECTIVE ({k.size}) de tailles différentes")
    starts = np.flatnonzero(t == 0.0)   # le temps repart de 0 à chaque (re)chargement
    ends = list(starts[1:]) + [t.size]
    return {f"C{n}": (t[a:b], k[a:b]) for n, (a, b) in enumerate(zip(starts, ends))}


# --------------------------------------------------------------------------
# Lecture de BU.txt (Fmap)
# --------------------------------------------------------------------------
def _chars(data, n):
    """Bloc CHARACTER : n mots de 4 car. ; 8 entiers par ligne puis texte en lignes de 80 car."""
    nint = math.ceil(n / 8)
    return "".join(l.ljust(80)[:80] for l in data[nint:])[: n * 4]


def read_fmap(path):
    L = open(path, errors="replace").read().splitlines()
    out = {"szone": None, "cycles": {}, "maps": {}}
    cyc, e, i = None, -1, 0
    while i < len(L):
        m = HDR.match(L[i])
        if not m:
            i += 1
            continue
        a, b, dt, n = map(int, m.groups())
        if dt == 0:                                   # séparateur : élément suivant de la liste
            if a == 2 and n == -1 and cyc is not None:
                e += 1
                out["cycles"][cyc].append({})
            i += 1
            continue
        name = L[i + 1].strip()
        j, data = i + 2, []
        while j < len(L) and not HDR.match(L[j]):
            data.append(L[j])
            j += 1
        i = j
        if dt == 10:
            if a == 1 and re.fullmatch(r"C\d+", name):
                cyc, e = name, -1
                out["cycles"][cyc] = []
            continue
        if a == 1:
            if name == "S-ZONE":
                txt = _chars(data, n)
                out["szone"] = [txt[k:k + 4].strip() for k in range(0, n * 4, 4)]
            continue
        if a == 3 and cyc is not None and e >= 0:
            el = out["cycles"][cyc][e]
            if dt == 2:
                el[name] = np.array([float(x) for l in data for x in l.split()])
            elif dt == 1:
                el[name] = np.array([int(x) for l in data for x in l.split()])
            elif dt == 3:
                txt = _chars(data, n)
                if name == "CYCLE" and e == 0:        # carte de rechargement 15x15 (mots de 4 car.)
                    out["maps"][cyc] = [txt[k:k + 4].strip() for k in range(0, n * 4, 4)]
                else:
                    el[name] = [txt[k:k + 12].strip() for k in range(0, n * 4, 12)]
    if not out["cycles"] or out["szone"] is None:
        sys.exit(f"{path} : ne ressemble pas à un Fmap DONJON (cycles ou S-ZONE absents)")
    return out


def pos_name(row, col, n=15):
    return f"{chr(ord('A') + col)}{row + 1:02d}"


class Core:
    """Suivi des assemblages à partir des cartes de rechargement."""

    def __init__(self, fm):
        self.fm = fm
        self.cycles = sorted(fm["cycles"], key=lambda c: int(c[1:]))
        self.ch = {p: k for k, p in enumerate(fm["szone"])}                # position -> canal
        self.origin = {}                                                   # cycle -> {pos: origine}
        for c, v in fm["maps"].items():
            g = np.array(v).reshape(15, 15)
            self.origin[c] = {pos_name(r, k): g[r, k] for r in range(15) for k in range(15)
                              if g[r, k] not in ("|", "")}
        # durée de chaque pas : élément e >= 1, TIME = incrément
        self.dur = {c: [s["TIME"][0] for s in fm["cycles"][c][1:]] for c in self.cycles}

    def tirr(self, c):
        return float(sum(self.dur[c]))

    def next_pos(self, c, pos):
        """Position en cycle suivant de l'assemblage qui était en 'pos' pendant c (ou None)."""
        i = self.cycles.index(c)
        if i + 1 >= len(self.cycles):
            return None
        for q, o in self.origin[self.cycles[i + 1]].items():
            if o == pos:
                return q
        return None

    def prev_pos(self, c, pos):
        """Position pendant le cycle précédent (None si neuf ou inconnu)."""
        i = self.cycles.index(c)
        o = self.origin.get(c, {}).get(pos)
        if i == 0 or o is None or o in ("NEW", "SPC"):
            return None
        return o

    def chain(self, c, pos):
        """Liste [(cycle, position)] de toute la vie de l'assemblage vu en (c, pos)."""
        life = [(c, pos)]
        while True:
            p = self.prev_pos(*life[0])
            if p is None:
                break
            life.insert(0, (self.cycles[self.cycles.index(life[0][0]) - 1], p))
        while True:
            q = self.next_pos(*life[-1])
            if q is None:
                break
            life.append((self.cycles[self.cycles.index(life[-1][0]) + 1], q))
        return life

    def is_new(self, c, pos):
        return self.origin.get(c, {}).get(pos) == "NEW"

    def series(self, life, key="BURN-INST"):
        """(temps cumulé [j], BU [MWj/t]) le long de la vie ; l'état initial n'est gardé que
        pour le 1er cycle (aux frontières, fin de cycle n = début de cycle n+1)."""
        t_all, y_all, bounds, off = [], [], [], 0.0
        for n, (c, pos) in enumerate(life):
            ch = self.ch[pos]
            els = self.fm["cycles"][c]
            t = np.concatenate(([0.0], np.cumsum(self.dur[c])))
            y = np.array([e[key][ch] if e[key].size > 1 else e[key][0] for e in els])
            if n > 0:
                t, y = t[1:], y[1:]
            t_all += list(t + off)
            y_all += list(y)
            bounds.append((c, off, off + self.tirr(c), pos))
            off += self.tirr(c)
        return np.array(t_all), np.array(y_all), bounds


# --------------------------------------------------------------------------
# Figure
# --------------------------------------------------------------------------
def plot_calc(prefix, args, plt):
    f_st, f_bu = prefix + "stored.txt", prefix + "BU.txt"
    for f in (f_st, f_bu):
        if not os.path.exists(f):
            print(f"[{prefix}] fichier introuvable : {f}")
            return
    st, fm = read_stored(f_st), read_fmap(f_bu)
    core = Core(fm)

    # ---- cohérence stored / Fmap ----
    for c in core.cycles:
        if c in st and abs(st[c][0][-1] - core.tirr(c)) > 1e-2 * max(1.0, core.tirr(c)) * 1e-2 + 1e-3:
            print(f"   Attention {c} : Tirr(stored)={st[c][0][-1]:.3f} j ≠ somme TIME(Fmap)={core.tirr(c):.3f} j")

    cyc_plot = [c for c in core.cycles if c in st]
    if args.cycles:
        w = [x.strip() for x in args.cycles.split(",")]
        cyc_plot = [c for c in cyc_plot if c in w]
        if not cyc_plot:
            sys.exit(f"--cycles : aucun cycle parmi {list(st)}")

    print(f"[{prefix}]")
    print(f"   {'cycle':<6}{'nb pas':>7}{'Tirr (j)':>11}{'keff(0)':>10}{'keff(fin)':>11}")
    for c in cyc_plot:
        t, k = st[c]
        print(f"   {c:<6}{t.size:>7}{t[-1]:>11.2f}{k[0]:>10.5f}{k[-1]:>11.5f}")

    # ---- assemblage suivi ----
    if args.at:
        m = re.fullmatch(r"(C\d+):([A-Oa-o]\d{1,2})", args.at.strip())
        if not m:
            sys.exit("--at : format attendu 'C3:H08' (cycle:position)")
        c0, p0 = m.group(1), m.group(2)[0].upper() + f"{int(m.group(2)[1:]):02d}"
        if c0 not in core.origin or p0 not in core.origin[c0]:
            sys.exit(f"--at : position {p0} absente (hors coeur) du cycle {c0}")
    else:
        c0 = "C1" if "C1" in core.origin else core.cycles[-1]
        p0 = next((p for p in fm["szone"] if core.is_new(c0, p)), fm["szone"][0])
    life = core.chain(c0, p0)
    t_bu, y_bu, bounds = core.series(life)
    desc = " → ".join(f"{c}:{p}" for c, p in life)
    first_new = core.is_new(*life[0])
    print(f"   assemblage suivi : {desc}   ({'neuf au cycle ' + life[0][0] if first_new else 'chargé avant ' + life[0][0]})")
    print(f"   BU : début {y_bu[0]:.0f}  ->  fin {y_bu[-1]:.0f} MWj/t sur {t_bu[-1]:.1f} j d'irradiation")

    fig, (ax, axb) = plt.subplots(1, 2, figsize=(15, 6))
    cmap = matplotlib.colormaps["viridis"]
    for n, c in enumerate(cyc_plot):
        t, k = st[c]
        col = cmap(n / max(1, len(cyc_plot) - 1))
        ax.plot(t, k, "-o", ms=3.5, lw=1.6, color=col, label=f"{c}  (Tirr = {t[-1]:.1f} j)")
        ax.plot(t[-1], k[-1], "s", ms=8, color=col, mec="k")
    ax.axhline(1.0, color="gray", ls="--", lw=0.8)
    ax.set_xlabel("Temps d'irradiation dans le cycle (jours)")
    ax.set_ylabel("keff")
    ax.set_title("keff de chaque cycle, de 0 à Tirr")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, title="cycle")

    if args.all and first_new:
        others = [p for p in fm["szone"] if core.is_new(life[0][0], p) and p != life[0][1]]
        for p in others:
            lf = core.chain(life[0][0], p)
            if len(lf) != len(life):
                lf = lf[: len(life)] if len(lf) > len(life) else lf
            ta, ya, _ = core.series(lf)
            axb.plot(ta, ya, color="0.78", lw=0.8, zorder=1)
        axb.plot([], [], color="0.78", label=f"autres assemblages neufs de {life[0][0]}")
    if args.avg:
        ts, ys = [], []
        off = 0.0
        for n, (c, _) in enumerate(life):
            t = np.concatenate(([0.0], np.cumsum(core.dur[c])))
            y = np.array([e["BURNAVG"][0] for e in fm["cycles"][c]])
            if n > 0:
                t, y = t[1:], y[1:]
            ts += list(t + off)
            ys += list(y)
            off += core.tirr(c)
        axb.plot(ts, ys, "--", color="tab:blue", lw=1.2, label="BU moyen du coeur", zorder=2)
    axb.plot(t_bu, y_bu, "-o", color="tab:red", lw=2, ms=4, label=f"assemblage suivi", zorder=3)
    for n, (c, a, b, p) in enumerate(bounds):
        axb.axvline(a, color="k", ls=":", lw=0.8)
        axb.text(0.5 * (a + b), 1.01, f"{c}\n{p}", ha="center", va="bottom", fontsize=8,
                 transform=axb.get_xaxis_transform())
    axb.axvline(bounds[-1][2], color="k", ls=":", lw=0.8)
    axb.set_xlabel("Temps d'irradiation cumulé (jours, hors arrêts de rechargement)")
    axb.set_ylabel("BU (MWj/t)")
    axb.set_title("BU d'un assemblage suivi sur sa vie dans le coeur", pad=32)
    axb.grid(alpha=0.3)
    axb.legend(fontsize=8, loc="upper left")

    fig.suptitle(os.path.basename(prefix.rstrip("_")) or prefix, fontsize=13, fontweight="bold")
    fig.tight_layout()

    outdir = args.outdir or os.path.dirname(os.path.abspath(prefix))
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.basename(prefix).rstrip("_.")
    out = os.path.join(outdir, f"{stem}_equilibre_{life[0][0]}-{life[0][1]}.png" if args.at
                       else f"{stem}_equilibre.png")
    fig.savefig(out, dpi=150)
    print(f"   -> {out}")

    if args.csv:
        oc = out[:-4] + ".csv"
        with open(oc, "w", newline="") as fc:
            w = csv.writer(fc, delimiter=";")
            w.writerow(["# keff", "cycle", "temps_j", "keff"])
            for c in cyc_plot:
                for a, b in zip(*st[c]):
                    w.writerow(["", c, f"{a:.6g}", f"{b:.8f}"])
            w.writerow([])
            w.writerow(["# BU assemblage suivi", desc])
            w.writerow(["", "temps_cumule_j", "BU_MWj_t"])
            for a, b in zip(t_bu, y_bu):
                w.writerow(["", f"{a:.6g}", f"{b:.6g}"])
        print(f"   -> {oc}")
    if args.show:
        plt.show()
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="préfixe commun (ex. EquilibreCoreUOX_x2m_) ou fichier *_BU.txt / *_stored.txt")
    ap.add_argument("--at", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--avg", action="store_true")
    ap.add_argument("--cycles", default=None)
    ap.add_argument("--csv", action="store_true")
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--show", action="store_true", default="store_true")
    args = ap.parse_args()

    if not args.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    prefixes = []
    for a in args.inputs:
        p = a[:-6] if a.endswith("BU.txt") else a[:-10] if a.endswith("stored.txt") else a
        if p not in prefixes:
            prefixes.append(p)
    for p in prefixes:
        plot_calc(p, args, plt)


if __name__ == "__main__":
    main()
